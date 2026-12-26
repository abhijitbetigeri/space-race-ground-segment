"""The parts kept for repairs must cover the wear up to the end of the campaign, not only up to the end of the epoch."""
import pytest

from company import longevity as L


def test_the_forecast_runs_to_the_end_of_the_campaign():
    assert L.keep_until(159_698) == L.keep_until(161_279) == L.keep_until(161_280) == L.keep_until(171_359) == 171_360
    assert L.keep_until(171_360) == 181_440 and L.keep_until(171_361) == 181_440


def test_a_cool_mine_is_expected_to_wear_as_measured():
    for kelvin in (270, 300, 311):
        assert 1.6e-5 <= L.wear(kelvin) <= 2.4e-5
    assert L.wear(335) > L.wear(323) and L.wear(349) == pytest.approx(1.6e-4)          # the hot end stays as it was read


def test_more_parts_stay_back_and_fewer_machines_are_built():
    rows = [(8000, 1.0, 13.3)]
    before, now = (L.reserve(rows, w * (end - 160_200)) for w, end in ((8e-6, 161_280), (L.wear(300), L.keep_until(160_200))))
    assert now > 20 * before
    assert L.affordable(20_000, now, 13.3, 0.22) < L.affordable(20_000, before, 13.3, 0.01)
