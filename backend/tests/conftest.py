import pytest

from app import auth
from app.main import add_sample_case
from app.state import store


@pytest.fixture(autouse=True)
def fresh_store():
    """Every test starts with only the sample case, untouched, and nobody signed in."""
    with store._db:
        for table in ("cases", "pages", "users", "answers"):
            store._db.execute(f"DELETE FROM {table}")
    auth.sessions.__init__()
    add_sample_case()
