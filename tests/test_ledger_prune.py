"""Old ledger versions are thinned out before they fill the storage, and never the current one."""
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as N

from company import remote

T0 = datetime(2026, 12, 25, tzinfo=timezone.utc)
FILES = [N(file_oid=f"v{i}", filename="company.db", pushed_at=T0 + timedelta(minutes=i), size=70e6) for i in range(300)] + [
    N(file_oid="app", filename="app.tgz", pushed_at=T0, size=1)]


def test_the_newest_one_an_hour_and_the_current_stay():
    out = {f.file_oid for f in remote.superseded(FILES, "v299")}
    left = [f.file_oid for f in FILES if f.file_oid not in out]
    assert left == ["v59", "v119", "v179", "v239"] + [f"v{i}" for i in range(280, 300)] + ["app"]


def test_an_old_file_that_is_still_the_current_one_stays():
    assert "v7" not in {f.file_oid for f in remote.superseded(FILES, "v7")}


def test_nothing_goes_when_the_current_one_is_not_found():
    assert remote.superseded(FILES, "elsewhere") == []


class Api:
    def __init__(self, broken=False):
        self.saved, self.gone, self.broken = 0, [], broken

    def upload_file(self, **k):
        self.saved += 1

    def dataset_info(self, repo, files_metadata):
        if self.broken:
            raise OSError("no answer")
        return N(siblings=[N(rfilename="company.db", lfs=N(sha256="v299"))])

    def list_lfs_files(self, repo, repo_type):
        return FILES

    def permanently_delete_lfs_files(self, repo, files, repo_type):
        self.gone.append(len(files))


def saves(api, n):
    said = []
    s = remote.Store("ops", None, None, lambda e, **k: said.append((e, k)))
    s.api = api
    for _ in range(n):
        assert s.save(N(backup=lambda p: p.write_bytes(b"x")))
        end = time.monotonic() + 5
        while s._busy.locked() and time.monotonic() < end:
            time.sleep(0.001)
    return said


def test_one_clean_up_in_sixty_saves():
    api = Api()
    said = saves(api, 125)
    assert api.saved == 125 and api.gone == [276, 276] and [e for e, _ in said] == ["pruned", "pruned"]


def test_a_clean_up_that_fails_does_not_stop_the_saves():
    api = Api(broken=True)
    said = saves(api, 61)
    assert api.saved == 61 and [k["what"] for e, k in said] == ["prune"]
