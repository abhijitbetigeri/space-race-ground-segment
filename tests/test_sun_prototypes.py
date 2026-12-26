"""The mine designs for constant sunlight are registered ahead of time, each once and by itself."""
from company import designs as D, mine
from tests.test_company import grown, w  # noqa: F401 (the fixture)

SUN = ["mn_miner_sun_v1", "mn_refinery_sun_v1", "mn_factory_sun_v1", "mn_miner_sun_s_v1", "mn_refinery_sun_s_v1", "mn_factory_sun_s_v1"]


def sent(w, tmp_path, refuse=()):
    orders, real = [], w._apply

    def apply(a):
        if a.get("name") in SUN:
            orders.append(a)
        return w._r(False, "refused") if a.get("name") in refuse else real(a)
    w._apply = apply
    c, led = grown(w, tmp_path)
    return orders, led


def test_the_six_designs_are_registered_once_each(w, tmp_path):
    orders, led = sent(w, tmp_path)
    assert sorted(a["name"] for a in orders) == sorted(SUN)
    assert all(a["kind"] == "register_blueprint" and a["frame"] == "frame_static" for a in orders)
    assert set(SUN) <= set(led.get("prototypes"))


def test_one_refusal_leaves_the_other_five_and_is_not_tried_again(w, tmp_path):
    orders, led = sent(w, tmp_path, refuse=SUN[:1])
    assert sorted(a["name"] for a in orders) == sorted(SUN)


def test_they_use_only_modules_of_the_registered_mine_designs():
    known = {m for b in mine.BLUEPRINTS.values() for m in b["modules"]}
    for p in D.PROTOTYPES:
        if p["name"] in SUN:
            assert set(p["modules"]) <= known and p["modules"].count("battery_bank") == 1 and p["modules"].count("radiator") >= 1
