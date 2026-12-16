"""Tests for the chat agent's SQL guards.

Run from the repo root with:  python tests/sql_guards_checks.py
(pytest also works if your setup can import the `agents` package.)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    import pytest
except ImportError:  # the plain runner at the bottom doesn't need pytest
    pytest = None

from agents.sql_guards import check_fix, check_readonly, redact_query_text

READONLY_ALLOWED = [
    "SELECT query_id, total_elapsed_time FROM snowflake.account_usage.query_history ORDER BY 2 DESC LIMIT 10",
    "select * from table(information_schema.query_history(result_limit => 100))",
    "SELECT * FROM mydb.information_schema.tables WHERE row_count > 0",
    "WITH slow AS (SELECT * FROM snowflake.account_usage.query_history WHERE total_elapsed_time > 5000) SELECT COUNT(*) FROM slow",
    "SHOW WAREHOUSES",
    "DESCRIBE TABLE sales.public.orders",
    "EXPLAIN SELECT * FROM sales.public.orders WHERE id = 1",
    "SELECT SYSTEM$CLUSTERING_INFORMATION('sales.public.orders')",
    "SELECT 'drop table x' AS note FROM snowflake.account_usage.query_history LIMIT 1",
]

READONLY_REJECTED = [
    "SELECT SYSTEM$CANCEL_QUERY('01b2')",
    "select system$abort_session(123)",
    "SELECT * FROM sales.public.customers",
    "SELECT c.* FROM snowflake.account_usage.query_history q JOIN sales.public.customers c ON 1=1",
    "SELECT * FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()))",
    "SELECT 1; DROP TABLE x",
    "DELETE FROM snowflake.account_usage.query_history",
    "CALL my_proc()",
    "USE ROLE ACCOUNTADMIN",
]

FIX_ALLOWED = [
    "ALTER WAREHOUSE analytics_wh SET WAREHOUSE_SIZE = 'MEDIUM'",
    "alter warehouse analytics_wh set auto_suspend = 60",
    "ALTER TABLE events CLUSTER BY (event_date, user_id)",
    "ALTER TABLE events ADD SEARCH OPTIMIZATION ON EQUALITY(user_id)",
    "CREATE MATERIALIZED VIEW mv_daily AS SELECT event_date, COUNT(*) FROM events GROUP BY 1",
    "CREATE RESOURCE MONITOR daily_cap WITH CREDIT_QUOTA = 100",
]

FIX_REJECTED = [
    "DROP  TABLE events",
    "drop\ndatabase prod",
    "CREATE OR REPLACE TABLE events AS SELECT 1 AS x",
    "ALTER TABLE events DROP COLUMN user_id",
    "TRUNCATE TABLE events",
    "DELETE FROM events",
    "GRANT ROLE accountadmin TO USER bob",
    "ALTER USER bob SET PASSWORD = 'x'",
    "ALTER WAREHOUSE wh SET WAREHOUSE_SIZE = 'SMALL'; DROP TABLE events",
    "SELECT SYSTEM$ABORT_SESSION(1)",
]



def check_readonly_allowed(sql):
    assert check_readonly(sql) is None


def check_readonly_rejected(sql):
    assert check_readonly(sql) is not None


def check_fix_allowed(sql):
    assert check_fix(sql) is None


def check_fix_rejected(sql):
    assert check_fix(sql) is not None


def test_redacts_literals_in_query_text():
    rows = [{"QUERY_ID": "01b2", "QUERY_TEXT": "SELECT * FROM users WHERE email = 'jane@x.com' AND age > 30"}]
    out = redact_query_text(rows)
    assert out[0]["QUERY_TEXT"] == "SELECT * FROM users WHERE email = ? AND age > ?"
    assert out[0]["QUERY_ID"] == "01b2"


CASES = [
    (check_readonly_allowed, READONLY_ALLOWED),
    (check_readonly_rejected, READONLY_REJECTED),
    (check_fix_allowed, FIX_ALLOWED),
    (check_fix_rejected, FIX_REJECTED),
]

if pytest is not None:
    @pytest.mark.parametrize("fn,sql", [(fn, sql) for fn, cases in CASES for sql in cases])
    def test_guard(fn, sql):
        fn(sql)


if __name__ == "__main__":
    failures = 0
    total = 0
    for fn, cases in CASES:
        for sql in cases:
            total += 1
            try:
                fn(sql)
            except AssertionError:
                failures += 1
                print(f"FAIL {fn.__name__}: {sql}")
    total += 1
    try:
        test_redacts_literals_in_query_text()
    except AssertionError:
        failures += 1
        print("FAIL test_redacts_literals_in_query_text")
    print(f"{total - failures}/{total} passed")
    sys.exit(1 if failures else 0)
