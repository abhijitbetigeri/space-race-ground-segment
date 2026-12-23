"""An order our own client refuses is a certain no: it must fail at once instead of being resent for ever."""
import pytest

from company.api import LiveApi
from ground_segment.client import MAX_ACTIONS_PER_BATCH


class Http:
    def __init__(self, error=None):
        self.sent, self.error = [], error

    def submit_actions(self, actions, key):
        self.sent.append(len(actions))
        if self.error:
            raise self.error
        return {}


def api(http):
    a = LiveApi.__new__(LiveApi)
    a.http = http
    return a


def test_a_whole_orbit_of_stations_fits_in_one_order():
    http = Http()
    api(http).submit([{"kind": "repack_assembly"}] * 100, "k")
    assert http.sent == [100] and MAX_ACTIONS_PER_BATCH == 256


@pytest.mark.parametrize("n", [0, MAX_ACTIONS_PER_BATCH + 1])
def test_an_impossible_batch_is_rejected_before_it_is_sent(n):
    http = Http()
    a = api(http)
    with pytest.raises(a.Rejected):
        a.submit([{}] * n, "k")
    assert http.sent == []


def test_a_garbled_answer_stays_unknown():
    a = api(Http(ValueError("bad json")))
    with pytest.raises(ValueError) as e:
        a.submit([{}], "k")
    assert not isinstance(e.value, a.Rejected)
