"""Split a SQL script into single statements (used by raw-SQL migrations).

asyncpg runs each command as a prepared statement, which cannot hold several commands,
so migrations written as one script are executed statement by statement.
"""

from __future__ import annotations


def split_sql(script: str) -> list[str]:
    """Split on `;`, respecting $$-quoted bodies, single-quoted strings and `--` comments."""
    statements: list[str] = []
    current: list[str] = []
    i, n = 0, len(script)
    in_dollar = in_string = False
    while i < n:
        ch = script[i]
        if not in_dollar and not in_string and script.startswith("--", i):
            end = script.find("\n", i)
            i = n if end == -1 else end + 1
            continue
        if not in_string and script.startswith("$$", i):
            in_dollar = not in_dollar
            current.append("$$")
            i += 2
            continue
        if not in_dollar and ch == "'":
            in_string = not in_string
        if ch == ";" and not in_dollar and not in_string:
            statement = "".join(current).strip()
            if statement:
                statements.append(statement)
            current = []
        else:
            current.append(ch)
        i += 1
    tail = "".join(current).strip()
    if tail:
        statements.append(tail)
    return statements
