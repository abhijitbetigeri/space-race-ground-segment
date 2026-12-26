"""ast_s_0034: its idle metal drills become parts for repairs. Nothing else goes, and the store never fills up."""
import copy
import json
from pathlib import Path

from company import mine as P
from tools import recycle_0034 as R

SPECS = {e["name"]: e["mine"] for e in json.loads((Path(P.__file__).parent / "config.json").read_text())["expeditions"] if e.get("mine")}


def first_look(groups, stock=None, health=0.96):
    asm = [{"assembly_id": f"{j}-{i}", "label": f"mn-{j}-f-{i}", "unit_count": n, "health": health, "blueprint": P.blueprint_for(j, "f"), "site_autonomy_program_id": P.program_for(j),
            "policy": {"enabled": True}, "last_output_note": "nominal"} for j, sizes in R.UNITS.items() for i, n in enumerate(sizes, 1)]
    site = dict(copy.deepcopy(SPECS["ast-mine-5"]), node="site", grades={"metals": 2.0, "pgms": 1.0, "regolith": 1.0})
    site["refit"]["groups"] = groups
    have = dict(R.STOCK, **(stock or {}))
    out, _ = P.plan(site, {"tick": 159_801, "in_contact": True, "light": {"flux": 0.9, "change": None}, "inventory": dict(have), "assemblies": asm, "kits": [], "programs": {}, "refusals": [],
                           "until": 171_360, "loss_ahead": 0.23}, {"spent": True, "gone": R.GONE, "alloy": False})
    gone = {a["assembly_id"] for b, _ in out for a in b if a["kind"] == "scrap_assembly"}
    rows = [{"bp": a["blueprint"], "units": a["unit_count"], "health": a["health"]} for a in asm]
    room = 32.0 + sum(P.BLUEPRINTS[r["bp"]]["store"] * r["units"] for r in rows)
    room, used = P._store_after([r for r, a in zip(rows, asm) if a["assembly_id"] in gone], (room, sum(have.values())))
    return gone, used / room, out


def test_only_metal_drills_go_and_no_new_factories_are_bought():
    refit = SPECS["ast-mine-5"]["refit"]
    assert refit["groups"] == {"metal": 13} and refit["shops"] == {} and refit["last"]["from"] == 173_500          # the other idle machines go much later, with silos: test_recast.py
    gone, full, out = first_look({"metal": 13})
    assert gone and all(i.startswith("metal-") for i in gone) and full <= P.SCRAP_MOST
    assert not [a for b, _ in out for a in b if a["kind"] in ("build_assembly", "expand_facility")]


def test_jobs_scrapped_in_one_look_share_the_room_of_the_store():
    gone, full, _ = first_look({"metal": 13, "sili": 2, "rare": 2, "refine": 7})
    assert gone and full <= P.SCRAP_MOST                    # it was 1.1 when each job was checked against the store as it stood at first


def test_nothing_goes_when_the_store_is_nearly_full():
    assert not first_look({"metal": 13}, {"pgms": R.STOCK["pgms"] + 125_000.0})[0]
