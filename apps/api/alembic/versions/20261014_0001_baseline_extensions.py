"""Baseline: enable PostgreSQL extensions required by the schema design.

- citext:     case-insensitive emails (users, customers)
- pg_trgm:    fuzzy name search on customers
- btree_gist: exclusion constraint preventing technician double-booking

All three are available on Neon, Supabase and Render managed PostgreSQL.

Revision ID: 0001
Revises:
Create Date: 2026-10-14 00:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EXTENSIONS = ("citext", "pg_trgm", "btree_gist")


def upgrade() -> None:
    for name in EXTENSIONS:
        op.execute(f'CREATE EXTENSION IF NOT EXISTS "{name}"')


def downgrade() -> None:
    for name in reversed(EXTENSIONS):
        op.execute(f'DROP EXTENSION IF EXISTS "{name}"')
