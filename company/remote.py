"""Off-machine copy of the ledger, a public status file, and a hold switch.

With OPS_REPO (private dataset) and HF_TOKEN set, the ledger is backed up every few
minutes and restored on a fresh machine. `control.json` in the same repo can hold new
investment: {"hold": true}. Open flights and maintenance continue. Without those
variables everything here does nothing.

{"handover": "<any new word>"} asks for a clean moment to replace the service: after the round in progress the ledger is saved and nothing is
ordered for HANDOVER_S seconds. Then work goes on by itself, so a replacement that never comes costs three minutes, not the company.
"""
from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import time
from pathlib import Path

HANDOVER_S = 180.0          # how long a saved ledger stays the last word
UPLOAD_S = 90.0             # an upload takes up to a minute; one that hangs must not hold the loop
PRUNE_EVERY = 60            # saves between two clean-ups
NEWEST = 20                 # versions of the ledger always kept; of the older ones, the last of each hour


def superseded(files, current):
    """Old versions of the ledger that may go. A version is a full copy of ~70 MB, one a minute: on 2026-12-25 3,053 of them had filled the
    account's private storage, every save failed for ten minutes, and a restart would have forgotten a ship. Nothing goes if the current one is not found."""
    ours = sorted((f for f in files if f.filename == "company.db"), key=lambda f: f.pushed_at)
    if not any(f.file_oid == current for f in ours):
        return []
    keep = {f.file_oid for f in {f.pushed_at.strftime("%Y%m%d%H"): f for f in ours}.values()} | {f.file_oid for f in ours[-NEWEST:]} | {current}
    return [f for f in ours if f.file_oid not in keep]


class Store:
    _asked = _answered = None       # handovers: the word in control.json, and the last one dealt with
    _read = False                   # control.json has been looked at

    def __init__(self, repo, token, public, log):
        self.repo, self.token, self.public, self.log = repo, token, public, log
        self._hold, self._hold_at = False, -1e9
        self.dump = []
        self.api = None
        self._busy = threading.Lock()
        self._saves = 0
        if repo and token:
            from huggingface_hub import HfApi
            self.api = HfApi(token=token)

    @classmethod
    def from_env(cls, log):
        return cls(os.environ.get("OPS_REPO"), os.environ.get("HF_TOKEN"), os.environ.get("LIVE_REPO"), log)

    def _try(self, what, fn, default=None):
        if not self.api:
            return default
        try:
            return fn()
        except Exception as exc:
            self.log("store_error", what=what, error=f"{type(exc).__name__}: {exc}"[:160])
            return default

    def restore(self, path) -> bool:
        def go():
            from huggingface_hub import hf_hub_download
            if "company.db" not in self.api.list_repo_files(self.repo, repo_type="dataset"):
                return False
            src = hf_hub_download(self.repo, "company.db", repo_type="dataset", token=self.token)
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_bytes(Path(src).read_bytes())
            return True
        return bool(self._try("restore", go, False))

    def _background(self, what, fn):
        """Uploads take up to a minute and must never stall the control loop. One at a time; a skipped one is retried later."""
        if not self.api or not self._busy.acquire(blocking=False):
            return False
        def run():
            try:
                self._try(what, fn)
            finally:
                self._busy.release()
        threading.Thread(target=run, daemon=True).start()
        return True

    def save(self, ledger, wait=False) -> bool:
        if not self.api:
            return True
        d = tempfile.mkdtemp()
        p = Path(d) / "company.db"
        ledger.backup(p)                    # the copy is taken here, in the loop's own thread; only the upload is deferred
        def go():
            try:
                self.api.upload_file(path_or_fileobj=str(p), path_in_repo="company.db", repo_id=self.repo,
                                     repo_type="dataset", commit_message="ledger")
                self._saves += 1
            finally:
                p.unlink(missing_ok=True)
                Path(d).rmdir()
            if not wait and self._saves % PRUNE_EVERY == 0:      # still inside the one background slot, so no save runs beside it
                self._try("prune", self.prune)
            return True
        if wait:
            free = self._busy.acquire(timeout=UPLOAD_S)     # after an upload in progress: an older copy must not land on top of this one
            try:
                return bool(self._try("save", go))
            finally:
                if free:
                    self._busy.release()
        started = self._background("save", go)
        if not started:
            p.unlink(missing_ok=True)
            Path(d).rmdir()
        return started

    def prune(self):
        now = next(s.lfs.sha256 for s in self.api.dataset_info(self.repo, files_metadata=True).siblings if s.rfilename == "company.db")
        old = superseded(self.api.list_lfs_files(self.repo, repo_type="dataset"), now)
        if old:
            self.api.permanently_delete_lfs_files(self.repo, old, repo_type="dataset")
            self.log("pruned", versions=len(old), gb=round(sum(f.size for f in old) / 1e9, 2))

    def ready(self) -> bool:
        """True when an upload would start now rather than be skipped."""
        return bool(self.api and self.public) and not self._busy.locked()

    def publish(self, status):
        if self.public:
            body = json.dumps(dict(status, at=time.time())).encode()
            self._background("publish", lambda: self.api.upload_file(
                path_or_fileobj=io.BytesIO(body), path_in_repo="status.json", repo_id=self.public, repo_type="dataset",
                commit_message="status"))

    def hold(self) -> bool:
        if self.api and time.monotonic() - self._hold_at > 30:
            self._hold_at = time.monotonic()
            def go():
                self._hold = check()
            def check():
                from huggingface_hub import hf_hub_download
                if "control.json" not in self.api.list_repo_files(self.repo, repo_type="dataset"):
                    self._read = True
                    return False
                said = json.loads(Path(hf_hub_download(self.repo, "control.json", repo_type="dataset", token=self.token,
                                                            force_download=True)).read_text())
                self.dump = [x for x in said.get("dump") or () if isinstance(x, str)]      # missions whose mine may throw out platinum metals
                self._asked = said.get("handover")
                if not self._read:                  # a word that was there before this service is the one that brought it here
                    self._read, self._answered = True, self._asked
                return bool(said.get("hold"))
            if not self._background("hold", go):
                self._hold_at = time.monotonic() - 25       # uploads were busy: look again soon
        return self._hold

    def handover(self, ledger, tick, sleep=time.sleep, clock=time.monotonic) -> bool:
        """Between two rounds: if a handover was asked for, save the ledger and stand still. Each word counts once, also when the save fails."""
        word = self._asked
        if not self.api or not word or word == self._answered:
            return False
        self._answered = word
        if not self.save(ledger, wait=True):
            self.log("handover_failed", id=word)
            return False
        self.log("handover_saved", id=word, tick=tick, open=[o["key"] for o in ledger.unresolved()], seconds=HANDOVER_S)
        end = clock() + HANDOVER_S
        while clock() < end:
            sleep(1.0)
        self.log("handover_over", id=word)
        return True
