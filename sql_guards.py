"""Guards for SQL that the chat agent runs.

Read-only investigation is limited to Snowflake metadata (ACCOUNT_USAGE,
INFORMATION_SCHEMA, SHOW/DESCRIBE/EXPLAIN), so customer rows never reach the
model. Fixes must match a short allowlist of optimization statements and are
still shown to the user for approval before they run.
"""

import re
from typing import Any, Dict, List, Optional

# Statements the agent may run without approval.
READONLY_PREFIXES = ("select", "with", "show", "describe", "desc", "explain")

# Words that never belong in a read-only statement.
FORBIDDEN_WORDS = {
    "insert", "update", "delete", "merge", "drop", "undrop", "alter", "create",
    "truncate", "grant", "revoke", "call", "copy", "put", "get", "remove",
    "use", "execute", "begin", "commit", "rollback",
}

# SYSTEM$ functions that only read. Every other SYSTEM$ function is rejected,
# because many have side effects (SYSTEM$CANCEL_QUERY, SYSTEM$ABORT_SESSION, ...).
READONLY_SYSTEM_FUNCTIONS = {
    "system$clustering_information",
    "system$clustering_depth",
    "system$estimate_query_acceleration",
    "system$explain_plan_json",
}

# Table functions and keywords allowed after FROM/JOIN besides metadata views.
ALLOWED_FROM_KEYWORDS = {"lateral", "table"}

# Changes the agent may propose. Anything else is refused before approval.
ALLOWED_FIX_PATTERNS = [
    r"^alter\s+warehouse\s+\S+\s+(set|unset|suspend|resume)\b",
    r"^alter\s+table\s+\S+\s+(cluster\s+by|drop\s+clustering\s+key|suspend\s+recluster|resume\s+recluster)\b",
    r"^alter\s+table\s+\S+\s+add\s+search\s+optimization\b",
    r"^alter\s+table\s+\S+\s+set\s+(data_retention_time_in_days|max_data_extension_time_in_days)\b",
    r"^create\s+materialized\s+view\s+(if\s+not\s+exists\s+)?\S+",
    r"^create\s+resource\s+monitor\s+(if\s+not\s+exists\s+)?\S+",
    r"^alter\s+resource\s+monitor\s+\S+\s+set\b",
]

# Words that make a proposed fix destructive even if it starts like an allowed one.
FORBIDDEN_IN_FIX = {"truncate", "delete", "grant", "revoke", "replace", "undrop", "insert", "update", "merge"}


def _normalize(sql: str) -> str:
    """Lowercase, strip comments and collapse whitespace."""
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    sql = re.sub(r"\s+", " ", sql).strip().rstrip(";").strip()
    return sql.lower()


def _without_string_literals(sql: str) -> str:
    return re.sub(r"'(?:[^']|'')*'", "''", sql)


def _cte_names(sql: str) -> set:
    return set(re.findall(r"(?:\bwith|,)\s*([a-z_][\w$]*)\s+as\s*\(", sql))


def check_readonly(sql: str) -> Optional[str]:
    """Return None if the statement may run without approval, else the reason it can't."""
    cleaned = _normalize(sql)
    if not cleaned:
        return "Empty statement."
    code = _without_string_literals(cleaned)
    if ";" in code:
        return "Only a single statement is allowed."
    if not code.startswith(READONLY_PREFIXES):
        return "Only SELECT, WITH, SHOW, DESCRIBE or EXPLAIN statements are allowed here."
    words = set(re.findall(r"[a-z_][a-z0-9_]*", code))
    bad = words & FORBIDDEN_WORDS
    if bad:
        return f"Contains a non-read-only keyword: {sorted(bad)[0].upper()}."
    for fn in re.findall(r"system\$[a-z_]+", code):
        if fn not in READONLY_SYSTEM_FUNCTIONS:
            return f"{fn.upper()} is not allowed in investigation queries."
    if "result_scan" in words:
        return "RESULT_SCAN is not allowed in investigation queries."

    if code.startswith(("select", "with")):
        ctes = _cte_names(code)
        for name in re.findall(r"\b(?:from|join)\s+([^\s,()]+)", code):
            name = name.strip('"')
            if name in ctes or name in ALLOWED_FROM_KEYWORDS:
                continue
            if _is_metadata_object(name):
                continue
            return (f"{name.upper()} is not a metadata view. Investigation queries may only read "
                    "SNOWFLAKE.ACCOUNT_USAGE, INFORMATION_SCHEMA or SHOW/DESCRIBE/EXPLAIN output.")
        for name in re.findall(r"\btable\s*\(\s*([^\s(]+)", code):
            if not _is_metadata_object(name.strip('"')):
                return f"Table function {name.upper()} is not allowed."
    return None


def _is_metadata_object(name: str) -> bool:
    name = name.replace('"', "")
    return (name.startswith("snowflake.account_usage.")
            or name.startswith("information_schema.")
            or ".information_schema." in name)


def check_fix(sql: str) -> Optional[str]:
    """Return None if the change may be proposed for approval, else the reason it can't."""
    cleaned = _normalize(sql)
    code = _without_string_literals(cleaned)
    if not code:
        return "Empty statement."
    if ";" in code:
        return "Only a single statement is allowed."
    words = set(re.findall(r"[a-z_][a-z0-9_]*", code))
    bad = words & FORBIDDEN_IN_FIX
    if bad:
        return f"{sorted(bad)[0].upper()} statements are not allowed as fixes."
    if "system$" in code:
        return "SYSTEM$ functions are not allowed as fixes."
    if not any(re.match(p, code) for p in ALLOWED_FIX_PATTERNS):
        return ("Only warehouse settings, clustering, search optimization, retention settings, "
                "materialized views and resource monitors can be proposed as fixes.")
    return None


_LITERAL = re.compile(r"'(?:[^']|'')*'|\b\d+(?:\.\d+)?\b")


def redact_query_text(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Replace literals in any QUERY_TEXT column with ? before rows reach the model."""
    out = []
    for row in rows:
        new = {}
        for key, value in row.items():
            if isinstance(value, str) and key.lower() in ("query_text", "query", "sql_text"):
                value = _LITERAL.sub("?", value)
            new[key] = value
        out.append(new)
    return out
