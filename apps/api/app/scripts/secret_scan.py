"""Look for secrets in what Git would publish, before anything is pushed.

    uv run python -m app.scripts.secret_scan            # files Git tracks or would add
    uv run python -m app.scripts.secret_scan --history  # also every committed change

CI runs gitleaks (.github/workflows/security.yml); this is the same idea with no Docker, so
it runs on the developer machine too. It checks the files `git ls-files --cached --others
--exclude-standard` lists (tracked, plus new files that .gitignore does not exclude), so a
local .env that Git ignores is not reported, but a tracked or unignored one is.

Findings are printed with the file, line and rule, never the matched value. Exit code 1 when
anything is found. Patterns are deliberately specific (provider key formats, private keys,
database URLs with a password for a non-local host) to keep false alarms rare.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parents[4]

RULES: dict[str, re.Pattern[str]] = {
    "anthropic-api-key": re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    "google-api-key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "openai-api-key": re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{32,}"),
    "aws-access-key": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "github-token": re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|github_pat_\w{40,}"),
    "slack-token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    "private-key": re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"),
    "sentry-dsn": re.compile(r"https://[0-9a-f]{32}@[a-z0-9.]*sentry\.io/\d+"),
}
DATABASE_URL = re.compile(r"postgres(?:ql)?(?:\+\w+)?://[^\s'\"<>`]+")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "db", "postgres", "host"}
#: Placeholder passwords in documentation and examples.
PLACEHOLDERS = {"postgres", "password", "pass", "pw", "p", "secret", "changeme", "xxx", "..."}
SENSITIVE_FILES = re.compile(r"(^|/)\.env(\.[\w.-]+)?$")
ALLOWED_ENV_FILES = re.compile(r"(^|/)\.env\.example$")
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".woff2"}


@dataclass(frozen=True, slots=True)
class Finding:
    where: str
    rule: str

    def __str__(self) -> str:
        return f"{self.where}: {self.rule}"


def database_url_problem(url: str) -> bool:
    """A database URL with a real-looking password for a host that is not local."""
    parts = urlsplit(url)
    password = parts.password
    host = (parts.hostname or "").lower()
    if not password or password.lower() in PLACEHOLDERS or password.startswith(("<", "$", "{")):
        return False
    return host not in LOCAL_HOSTS


def scan_text(text: str, where: str) -> Iterator[Finding]:
    for number, line in enumerate(text.splitlines(), start=1):
        for rule, pattern in RULES.items():
            if pattern.search(line):
                yield Finding(f"{where}:{number}", rule)
        for match in DATABASE_URL.finditer(line):
            if database_url_problem(match.group(0)):
                yield Finding(f"{where}:{number}", "database-url-with-password")


def git(*args: str) -> str:
    result = subprocess.run(  # noqa: S603 - fixed program, arguments built here
        ["git", *args],  # noqa: S607 - git from PATH, like any developer command
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        sys.exit(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def publishable_files() -> list[str]:
    output = git("ls-files", "--cached", "--others", "--exclude-standard", "-z")
    return [name for name in output.split("\0") if name]


def scan_files(names: Iterable[str]) -> Iterator[Finding]:
    for name in names:
        posix = name.replace("\\", "/")
        if SENSITIVE_FILES.search(posix) and not ALLOWED_ENV_FILES.search(posix):
            yield Finding(posix, "env-file-would-be-committed")
            continue
        path = REPO_ROOT / name
        if path.suffix.lower() in BINARY_SUFFIXES or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        yield from scan_text(text, posix)


def scan_history() -> Iterator[Finding]:
    """Every line ever added in any commit (the diff '+' lines of `git log -p`)."""
    log = git("log", "--all", "-p", "--no-color", "--format=commit %h")
    commit = "?"
    current = "?"
    for line in log.splitlines():
        if line.startswith("commit "):
            commit = line.removeprefix("commit ").strip()
        elif line.startswith("+++ b/"):
            current = line.removeprefix("+++ b/")
        elif line.startswith("+") and not line.startswith("+++"):
            for finding in scan_text(line[1:], f"{commit}:{current}"):
                yield Finding(finding.where.rsplit(":", 1)[0], finding.rule)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--history", action="store_true", help="also scan every commit")
    args = parser.parse_args(argv)

    names = publishable_files()
    findings = list(scan_files(names))
    if args.history:
        findings += list(dict.fromkeys(scan_history()))
    for finding in findings:
        print(f"FOUND {finding}")
    scope = "files and history" if args.history else "files"
    print(f"Scanned {len(names)} {scope}: {len(findings)} possible secret(s).")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
