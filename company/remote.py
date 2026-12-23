"""Off-machine copy of the ledger, a public status file, and a hold switch.

With OPS_REPO (private dataset) and HF_TOKEN set, the ledger is backed up every few
minutes and restored on a fresh machine. `control.json` in the same repo can hold new
investment: {"hold": true}. Open flights and maintenance continue. Without those
variables everything here does nothing.
"""
from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import time
from pathlib import Path


class Store:
    def __init__(self, repo, token, public, log):
        self.repo, self.token, self.public, self.log = repo, token, public, log
        self._hold, self._hold_at = False, -1e9
        self.api = None
        self._busy = threading.Lock()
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
            finally:
                p.unlink(missing_ok=True)
                Path(d).rmdir()
        if wait:
            self._try("save", go)
            return True
        started = self._background("save", go)
        if not started:
            p.unlink(missing_ok=True)
            Path(d).rmdir()
        return started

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
        if self.api and time.monotonic() - self._hold_at > 120:
            self._hold_at = time.monotonic()
            def go():
                self._hold = check()
            def check():
                from huggingface_hub import hf_hub_download
                if "control.json" not in self.api.list_repo_files(self.repo, repo_type="dataset"):
                    return False
                return bool(json.loads(Path(hf_hub_download(self.repo, "control.json", repo_type="dataset", token=self.token,
                                                            force_download=True)).read_text()).get("hold"))
            if not self._background("hold", go):
                self._hold_at = time.monotonic() - 100      # uploads were busy: look again soon
        return self._hold
