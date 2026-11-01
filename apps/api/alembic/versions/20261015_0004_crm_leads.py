"""CRM leads: lead numbers, site city, notes, requirement status, activity timestamps,
conversion tracking (lead → order) and assignment notifications.

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-15 12:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

from app.core.sql_script import split_sql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = r"""
ALTER TABLE document_sequences DROP CONSTRAINT ck_document_sequences_doc_type;
ALTER TABLE document_sequences ADD CONSTRAINT ck_document_sequences_doc_type
  CHECK (doc_type IN ('quotation', 'order', 'payment', 'ticket', 'lead'));

ALTER TABLE leads
  ADD COLUMN lead_number text,
  ADD COLUMN city text,
  ADD COLUMN notes text,
  ADD COLUMN requirements_complete boolean NOT NULL DEFAULT false,
  ADD COLUMN last_activity_at timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN last_contact_at timestamptz,
  ADD COLUMN converted_order_id uuid;

-- Leads created before this migration get a stable placeholder number.
UPDATE leads SET lead_number = 'LD-OLD-' || upper(substr(replace(id::text, '-', ''), 1, 10))
  WHERE lead_number IS NULL;

ALTER TABLE leads
  ALTER COLUMN lead_number SET NOT NULL,
  ADD CONSTRAINT uq_leads_organization_id_lead_number UNIQUE (organization_id, lead_number),
  ADD CONSTRAINT fk_leads_converted_order_id_orders FOREIGN KEY (converted_order_id)
    REFERENCES orders (id) ON DELETE RESTRICT,
  -- One order converts at most one lead, and a lead is "won" only through an order.
  ADD CONSTRAINT uq_leads_converted_order_id UNIQUE (converted_order_id),
  ADD CONSTRAINT ck_leads_won_has_order CHECK (status <> 'won' OR converted_order_id IS NOT NULL),
  ADD CONSTRAINT ck_leads_closed_at_matches_status
    CHECK ((status IN ('won', 'lost')) = (closed_at IS NOT NULL)),
  ADD CONSTRAINT ck_leads_city_length CHECK (city IS NULL OR length(city) BETWEEN 2 AND 80),
  ADD CONSTRAINT ck_leads_notes_length CHECK (notes IS NULL OR length(notes) <= 2000);

CREATE INDEX ix_leads_organization_id_status_created_at ON leads (organization_id, status, created_at);

ALTER TABLE lead_activities DROP CONSTRAINT ck_lead_activities_type;
ALTER TABLE lead_activities ADD CONSTRAINT ck_lead_activities_type CHECK (
  type IN ('call', 'visit', 'whatsapp', 'email', 'note', 'status_change', 'assignment', 'created',
           'quotation', 'conversion'));
ALTER TABLE lead_activities
  ADD CONSTRAINT ck_lead_activities_summary_length CHECK (length(btrim(summary)) BETWEEN 1 AND 500);

-- Activity history is a record of what happened: never edited or removed.
CREATE TRIGGER trg_lead_activities_append_only BEFORE UPDATE ON lead_activities
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind;
ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind
  CHECK (kind IN ('low_stock', 'lead_assigned'));
"""

DOWNGRADE_SQL = r"""
DELETE FROM notifications WHERE kind = 'lead_assigned';
ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind;
ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind CHECK (kind IN ('low_stock'));
DROP TRIGGER IF EXISTS trg_lead_activities_append_only ON lead_activities;
ALTER TABLE lead_activities DROP CONSTRAINT IF EXISTS ck_lead_activities_summary_length;
DELETE FROM lead_activities WHERE type IN ('quotation', 'conversion');
ALTER TABLE lead_activities DROP CONSTRAINT ck_lead_activities_type;
ALTER TABLE lead_activities ADD CONSTRAINT ck_lead_activities_type CHECK (
  type IN ('call', 'visit', 'whatsapp', 'email', 'note', 'status_change', 'assignment', 'created'));
DROP INDEX IF EXISTS ix_leads_organization_id_status_created_at;
ALTER TABLE leads
  DROP CONSTRAINT IF EXISTS ck_leads_notes_length,
  DROP CONSTRAINT IF EXISTS ck_leads_city_length,
  DROP CONSTRAINT IF EXISTS ck_leads_closed_at_matches_status,
  DROP CONSTRAINT IF EXISTS ck_leads_won_has_order,
  DROP CONSTRAINT IF EXISTS uq_leads_converted_order_id,
  DROP CONSTRAINT IF EXISTS fk_leads_converted_order_id_orders,
  DROP CONSTRAINT IF EXISTS uq_leads_organization_id_lead_number,
  DROP COLUMN IF EXISTS converted_order_id,
  DROP COLUMN IF EXISTS last_contact_at,
  DROP COLUMN IF EXISTS last_activity_at,
  DROP COLUMN IF EXISTS requirements_complete,
  DROP COLUMN IF EXISTS notes,
  DROP COLUMN IF EXISTS city,
  DROP COLUMN IF EXISTS lead_number;
DELETE FROM document_sequences WHERE doc_type = 'lead';
ALTER TABLE document_sequences DROP CONSTRAINT ck_document_sequences_doc_type;
ALTER TABLE document_sequences ADD CONSTRAINT ck_document_sequences_doc_type
  CHECK (doc_type IN ('quotation', 'order', 'payment', 'ticket'));
"""


def upgrade() -> None:
    for statement in split_sql(UPGRADE_SQL):
        op.execute(statement)


def downgrade() -> None:
    for statement in split_sql(DOWNGRADE_SQL):
        op.execute(statement)
