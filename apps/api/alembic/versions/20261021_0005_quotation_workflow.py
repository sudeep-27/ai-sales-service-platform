"""Quotation workflow: revision integrity, status consistency, frozen validity and
quotation notifications.

* One quotation number has at most one revision being prepared (draft / pending approval /
  approved) and at most one revision in front of the customer (sent / accepted / converted).
* A revision > 1 always points at the revision it replaces, and revision 1 never does.
* Statuses carry the timestamps and reasons that explain them.
* Once a quotation leaves draft its validity date, number, revision and lead are frozen too.

Revision ID: 0005
Revises: 0004
Create Date: 2026-10-21 12:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

from app.core.sql_script import split_sql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = r"""
ALTER TABLE quotations
  ADD CONSTRAINT ck_quotations_revision_parent
    CHECK ((revision = 1) = (parent_quotation_id IS NULL)),
  ADD CONSTRAINT ck_quotations_sent_has_timestamp
    CHECK (status IN ('draft', 'pending_approval', 'approved') OR sent_at IS NOT NULL),
  ADD CONSTRAINT ck_quotations_approved_has_approver
    CHECK (status <> 'approved' OR approved_at IS NOT NULL),
  ADD CONSTRAINT ck_quotations_rejected_has_reason
    CHECK (status <> 'rejected' OR rejected_reason IS NOT NULL),
  ADD CONSTRAINT ck_quotations_decided_has_timestamp
    CHECK (status NOT IN ('accepted', 'rejected', 'converted') OR decided_at IS NOT NULL),
  ADD CONSTRAINT ck_quotations_notes_length
    CHECK (notes IS NULL OR char_length(notes) <= 2000),
  ADD CONSTRAINT ck_quotations_rejected_reason_length
    CHECK (rejected_reason IS NULL OR char_length(rejected_reason) <= 500);

-- At most one revision being prepared and one revision in front of the customer per number.
CREATE UNIQUE INDEX uq_quotations_one_open_revision
  ON quotations (organization_id, quotation_number)
  WHERE status IN ('draft', 'pending_approval', 'approved');
CREATE UNIQUE INDEX uq_quotations_one_live_revision
  ON quotations (organization_id, quotation_number)
  WHERE status IN ('sent', 'accepted', 'converted');
CREATE INDEX ix_quotations_lead_id ON quotations (lead_id) WHERE lead_id IS NOT NULL;

-- Freeze what the customer was offered: prices, customer and currency (0002) plus the
-- validity date, number, revision, parent and lead.
CREATE OR REPLACE FUNCTION protect_quotation_pricing() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'draft' AND (
       NEW.subtotal IS DISTINCT FROM OLD.subtotal OR
       NEW.discount_total IS DISTINCT FROM OLD.discount_total OR
       NEW.tax_total IS DISTINCT FROM OLD.tax_total OR
       NEW.grand_total IS DISTINCT FROM OLD.grand_total OR
       NEW.customer_id IS DISTINCT FROM OLD.customer_id OR
       NEW.currency IS DISTINCT FROM OLD.currency OR
       NEW.valid_until IS DISTINCT FROM OLD.valid_until OR
       NEW.quotation_number IS DISTINCT FROM OLD.quotation_number OR
       NEW.revision IS DISTINCT FROM OLD.revision OR
       NEW.parent_quotation_id IS DISTINCT FROM OLD.parent_quotation_id OR
       NEW.lead_id IS DISTINCT FROM OLD.lead_id) THEN
    RAISE EXCEPTION 'quotation % is no longer a draft; create a revision instead', OLD.id
      USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END;
$$;

ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind;
ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind
  CHECK (kind IN ('low_stock', 'lead_assigned', 'quotation_approval', 'quotation_approved',
                  'quotation_sent', 'quotation_decided'));
"""

DOWNGRADE_SQL = r"""
DELETE FROM notifications
  WHERE kind IN ('quotation_approval', 'quotation_approved', 'quotation_sent',
                 'quotation_decided');
ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind;
ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind
  CHECK (kind IN ('low_stock', 'lead_assigned'));

CREATE OR REPLACE FUNCTION protect_quotation_pricing() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'draft' AND (
       NEW.subtotal IS DISTINCT FROM OLD.subtotal OR
       NEW.discount_total IS DISTINCT FROM OLD.discount_total OR
       NEW.tax_total IS DISTINCT FROM OLD.tax_total OR
       NEW.grand_total IS DISTINCT FROM OLD.grand_total OR
       NEW.customer_id IS DISTINCT FROM OLD.customer_id OR
       NEW.currency IS DISTINCT FROM OLD.currency) THEN
    RAISE EXCEPTION 'quotation % is no longer a draft; create a revision instead', OLD.id
      USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END;
$$;

DROP INDEX IF EXISTS ix_quotations_lead_id;
DROP INDEX IF EXISTS uq_quotations_one_live_revision;
DROP INDEX IF EXISTS uq_quotations_one_open_revision;
ALTER TABLE quotations
  DROP CONSTRAINT IF EXISTS ck_quotations_rejected_reason_length,
  DROP CONSTRAINT IF EXISTS ck_quotations_notes_length,
  DROP CONSTRAINT IF EXISTS ck_quotations_decided_has_timestamp,
  DROP CONSTRAINT IF EXISTS ck_quotations_rejected_has_reason,
  DROP CONSTRAINT IF EXISTS ck_quotations_approved_has_approver,
  DROP CONSTRAINT IF EXISTS ck_quotations_sent_has_timestamp,
  DROP CONSTRAINT IF EXISTS ck_quotations_revision_parent;
"""


def upgrade() -> None:
    for statement in split_sql(UPGRADE_SQL):
        op.execute(statement)


def downgrade() -> None:
    for statement in split_sql(DOWNGRADE_SQL):
        op.execute(statement)
