"""Customer feedback on finished jobs (an installation or a service ticket): one rating
1-5 with an optional comment per job, never edited; low ratings alert admins. Adds the
`feedback:submit` (customers; admins hold every permission, the service still accepts
customers only) and `feedback:read` (admins, sales executives) permissions
and the `feedback_low` notification.

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-06 09:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

from app.core.sql_script import split_sql

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = (
    "'low_stock', 'lead_assigned', 'quotation_approval', 'quotation_approved', "
    "'quotation_sent', 'quotation_decided', 'payment_recorded', 'order_cancelled', "
    "'order_stock_reserved', 'visit_scheduled', 'visit_changed', 'visit_cancelled', "
    "'job_assigned', 'installation_completed', 'installation_revisit', "
    "'ticket_created', 'ticket_assigned', 'ticket_updated', 'ticket_comment', "
    "'ticket_resolved', 'quote_requested'"
)

UPGRADE_SQL = rf"""
INSERT INTO permissions (code, description) VALUES
  ('feedback:submit', 'Rate a finished installation or service ticket (own)'),
  ('feedback:read', 'See customer feedback');
INSERT INTO role_permissions (role_id, permission_code)
SELECT r.id, 'feedback:submit' FROM roles r WHERE r.is_system AND r.name IN ('customer', 'admin')
ON CONFLICT DO NOTHING;
INSERT INTO role_permissions (role_id, permission_code)
SELECT r.id, 'feedback:read' FROM roles r
 WHERE r.is_system AND r.name IN ('admin', 'sales_executive')
ON CONFLICT DO NOTHING;

ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind;
ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind
  CHECK (kind IN ({KINDS}, 'feedback_low'));

CREATE TABLE feedback (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  customer_id uuid NOT NULL,
  submitted_by uuid,
  subject_type text NOT NULL,
  subject_id uuid NOT NULL,
  reference text NOT NULL,
  technician_id uuid,
  rating smallint NOT NULL,
  comment text,
  follow_up_required boolean NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_feedback PRIMARY KEY (id),
  CONSTRAINT fk_feedback_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_feedback_customer_id_customers FOREIGN KEY (customer_id)
    REFERENCES customers (id) ON DELETE RESTRICT,
  CONSTRAINT fk_feedback_submitted_by_users FOREIGN KEY (submitted_by)
    REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT fk_feedback_technician_id_users FOREIGN KEY (technician_id)
    REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT uq_feedback_subject_type_subject_id UNIQUE (subject_type, subject_id),
  CONSTRAINT ck_feedback_subject_type CHECK (subject_type IN ('installation', 'ticket')),
  CONSTRAINT ck_feedback_rating CHECK (rating BETWEEN 1 AND 5),
  CONSTRAINT ck_feedback_comment CHECK (comment IS NULL OR char_length(comment) BETWEEN 1 AND 1000),
  CONSTRAINT ck_feedback_follow_up CHECK (follow_up_required = (rating <= 2))
);
CREATE INDEX ix_feedback_organization_id_created_at ON feedback (organization_id, created_at);
-- what a customer said is a record: never changed
CREATE TRIGGER trg_feedback_no_update BEFORE UPDATE OF organization_id, customer_id,
    subject_type, subject_id, reference, rating, comment, follow_up_required, created_at
  ON feedback FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
"""

DOWNGRADE_SQL = rf"""
DROP TABLE IF EXISTS feedback;
DELETE FROM notifications WHERE kind = 'feedback_low';
ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind;
ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind CHECK (kind IN ({KINDS}));
DELETE FROM role_permissions WHERE permission_code IN ('feedback:submit', 'feedback:read');
DELETE FROM permissions WHERE code IN ('feedback:submit', 'feedback:read');
"""


def upgrade() -> None:
    for statement in split_sql(UPGRADE_SQL):
        op.execute(statement)


def downgrade() -> None:
    for statement in split_sql(DOWNGRADE_SQL):
        op.execute(statement)
