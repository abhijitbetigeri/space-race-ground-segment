import pytest


@pytest.fixture(autouse=True)
def evidence_for_test_missions(monkeypatch):
    """Test missions name the set "test": every risk accepted. The real sets stay as they are."""
    from company import evidence
    book = dict(evidence.BOOK, missions=dict(evidence.BOOK["missions"], test={"stand-in world": {"accepted_by": "the test"}}))
    monkeypatch.setattr(evidence, "BOOK", book)
