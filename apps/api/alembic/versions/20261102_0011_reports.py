"""Business reports: the `report:read` permission (admins only) and indexes for the
period queries the reports run.

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-02 09:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

from app.core.sql_script import split_sql

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = r"""
INSERT INTO permissions (code, description) VALUES
  ('report:read', 'See business reports (sales, leads, service, technicians)');
INSERT INTO role_permissions (role_id, permission_code)
SELECT r.id, 'report:read'
  FROM roles r
 WHERE r.is_system AND r.name = 'admin'
ON CONFLICT DO NOTHING;

CREATE INDEX ix_orders_organization_id_created_at
  ON orders (organization_id, created_at);
CREATE INDEX ix_service_tickets_organization_id_created_at
  ON service_tickets (organization_id, created_at);
CREATE INDEX ix_leads_organization_id_created_at
  ON leads (organization_id, created_at);
"""

DOWNGRADE_SQL = r"""
DROP INDEX IF EXISTS ix_leads_organization_id_created_at;
DROP INDEX IF EXISTS ix_service_tickets_organization_id_created_at;
DROP INDEX IF EXISTS ix_orders_organization_id_created_at;

DELETE FROM role_permissions WHERE permission_code = 'report:read';
DELETE FROM permissions WHERE code = 'report:read';
"""


def upgrade() -> None:
    for statement in split_sql(UPGRADE_SQL):
        op.execute(statement)


def downgrade() -> None:
    for statement in split_sql(DOWNGRADE_SQL):
        op.execute(statement)
