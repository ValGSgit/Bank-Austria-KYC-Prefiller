import pytest

from app.main import _seed, store


@pytest.fixture(autouse=True)
def fresh_store():
    """Every test starts with only the sample case, untouched."""
    store._cases.clear()
    store._next = 143
    _seed()
