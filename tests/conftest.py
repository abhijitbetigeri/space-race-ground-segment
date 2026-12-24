import pytest


@pytest.fixture(autouse=True)
def evidence_for_test_missions(monkeypatch):
    """Test missions name the set "test": one measured fact, nothing open. The real sets stay as they are."""
    from company import evidence
    book = dict(evidence.BOOK, missions=dict(evidence.BOOK["missions"], test={"stand-in world": {"model": 1, "seen": 1, "cautious": "low"}}))
    monkeypatch.setattr(evidence, "BOOK", book)
