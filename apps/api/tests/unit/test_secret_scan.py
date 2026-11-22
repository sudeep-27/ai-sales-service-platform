"""The pre-push secret scan finds real-looking secrets and leaves placeholders alone.
Samples are assembled at run time so this file never contains a secret-shaped string."""

from __future__ import annotations

import pytest

from app.scripts.secret_scan import database_url_problem, scan_files, scan_text

KEY_BODY = "Ab3" * 12


@pytest.mark.parametrize(
    ("line", "rule"),
    [
        (f"ANTHROPIC_API_KEY={'sk-' + 'ant-'}{KEY_BODY}", "anthropic-api-key"),
        (f"key = '{'AK' + 'IA'}{'ABCDEFGHIJKLMNOP'}'", "aws-access-key"),
        (f"token: {'gh' + 'p_'}{KEY_BODY}", "github-token"),
        (f"{'-----BEGIN ' + 'RSA PRIVATE KEY-----'}", "private-key"),
    ],
)
def test_finds_provider_secrets(line: str, rule: str) -> None:
    assert [f.rule for f in scan_text(line, "x.py")] == [rule]


def test_reports_where_but_not_the_value() -> None:
    finding = next(scan_text(f"a\nb = {'sk-' + 'ant-'}{KEY_BODY}", "conf.py"))
    assert str(finding) == "conf.py:2: anthropic-api-key"
    assert KEY_BODY not in str(finding)


@pytest.mark.parametrize(
    ("url", "secret"),
    [
        ("postgresql://neondb_owner:" + "Xq9" * 5 + "@ep-cool-1.aws.neon.tech/neondb", True),
        ("postgresql+asyncpg://postgres:postgres@localhost:5433/voltline_test", False),
        ("postgres://user:password@db.example.com/prod", False),
        ("postgresql://u:<password>@host.example.com/db", False),
        ("postgresql://app@db.example.com/prod", False),
    ],
)
def test_database_urls(url: str, secret: bool) -> None:
    assert database_url_problem(url) is secret


def test_env_files_must_not_be_committed() -> None:
    findings = [f.rule for f in scan_files(["apps/api/.env", "apps/web/.env.local"])]
    assert findings == ["env-file-would-be-committed"] * 2
    assert all(f.rule != "env-file-would-be-committed" for f in scan_files([".env.example"]))
