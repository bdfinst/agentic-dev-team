import pytest
from shop.summary import OrderNotFound, summarize_order
from tests.fakes import FakeOrderRepo, line, order


@pytest.fixture
def repo():
    return FakeOrderRepo([order("O-1", [line(2, 450), line(1, 350)])])


def test_summary_counts_items_and_totals(repo):
    assert summarize_order(repo, "O-1") == {"item_count": 3, "total": 12.5}


def test_unknown_order_is_refused(repo):
    with pytest.raises(OrderNotFound):
        summarize_order(repo, "O-404")
