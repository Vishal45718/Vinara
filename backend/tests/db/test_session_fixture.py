"""Verify the transactional test session isolates tests from each other.

The two `test_probe_*` tests are order-dependent on purpose (pytest keeps definition order):
the first writes and even commits; the second proves nothing leaked.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

PROBE = "harness_probe"


def test_probe_a_writes_and_commits_inside_the_test(db_session: Session) -> None:
    db_session.execute(text("CREATE TABLE harness_probe (id int primary key)"))
    db_session.execute(text("INSERT INTO harness_probe VALUES (1)"))
    db_session.commit()  # only releases a SAVEPOINT; the outer transaction still rolls back
    count = db_session.execute(text("SELECT count(*) FROM harness_probe")).scalar_one()
    assert count == 1


def test_probe_b_sees_nothing_from_previous_test(db_session: Session) -> None:
    exists = db_session.execute(text("SELECT to_regclass(:name)"), {"name": PROBE}).scalar_one()
    assert exists is None


def test_session_is_usable_for_plain_queries(db_session: Session) -> None:
    assert db_session.execute(text("SELECT 1")).scalar_one() == 1
