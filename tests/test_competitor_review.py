import json
import sqlite3
import pytest

from tools import competitor_review as review


def saved():
    return json.loads((review.ROOT/"plan/competitor-input.json").read_text())


def test_replay():
    output = review.review(saved())
    assert output == json.loads((review.ROOT/"plan/competitor-results.json").read_text())
    recent = output["windows"]["recent"]
    assert output["windows"]["prior"]["end"] == recent["start"]
    assert recent["required"] == pytest.approx(recent["rival"]["nev_rate"]+output["gap"]/output["remaining"])
    assert recent["rival"]["physical_rate"] + recent["rival"]["other_nev_rate"] == pytest.approx(recent["rival"]["nev_rate"])


def test_reset_and_missing():
    data = saved()
    data["samples"][-1][2][3] = 0
    data["samples"][-1][1][1] = None
    recent = review.review(data)["windows"]["recent"]
    assert recent["rival"]["belt_rate"] is None
    assert recent["ours"]["physical_share"] is None
    assert recent["ours"]["physical_rate"] is None
    assert recent["ours"]["nev_rate"] > 0


def test_expired_and_unordered():
    data = saved()
    data["end"] = data["samples"][-1][0]
    with pytest.raises(ValueError, match="expired"):
        review.review(data)
    data["samples"].reverse()
    with pytest.raises(ValueError, match="unordered"):
        review.review(data)


def test_identity_and_epoch(tmp_path):
    us = json.loads((review.ROOT/"company/config.json").read_text())["company_id"]
    scores = {us:dict(rank=3,nev=5), "a":dict(rank=2,nev=6,name="A"), "b":dict(rank=1,nev=7,name="B")}
    (tmp_path/"ranks.json").write_text(json.dumps(dict(epoch_start_tick=100,tick=150,epoch_length_ticks=100)))
    db = sqlite3.connect(tmp_path/"decisions.db")
    db.execute("create table standings(tick integer,epoch_start integer,scores text)")
    db.execute("insert into standings values(150,100,?)",(json.dumps(scores),))
    scores["a"].update(rank=1,nev=4)
    scores["b"].update(rank=2,nev=3)
    db.execute("insert into standings values(115,100,?)",(json.dumps(scores),))
    db.execute("insert into standings values(90,0,?)",(json.dumps(scores),))
    db.commit()
    db.close()
    result = review.review(review.capture(tmp_path))
    recent = result["windows"]["recent"]
    assert recent["span"] == 35 and result["target"]=="A"
    assert recent["coverage"] == "sparse"
    assert recent["rival"]["nev_rate"] == pytest.approx(2/35)
    assert "prior" not in result["windows"]
