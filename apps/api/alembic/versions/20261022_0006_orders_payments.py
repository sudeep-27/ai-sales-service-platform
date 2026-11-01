"""Orders and payments: payments are a fixed record (void, never edit or delete), the order's
paid amount always equals its recorded payments, cancellations record when and by whom, and
payment / cancellation notifications.

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-22 12:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

from app.core.sql_script import split_sql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = r"""
-- ---------------------------------------------------------------- payments
ALTER TABLE payments
  ADD COLUMN voided_at timestamptz,
  ADD COLUMN voided_by uuid,
  ADD CONSTRAINT fk_payments_voided_by_users FOREIGN KEY (voided_by)
    REFERENCES users (id) ON DELETE SET NULL;
UPDATE payments SET voided_at = created_at WHERE status = 'voided' AND voided_at IS NULL;
ALTER TABLE payments
  DROP CONSTRAINT ck_payments_void_needs_reason,
  ADD CONSTRAINT ck_payments_void_consistent CHECK (
    (status = 'voided') = (void_reason IS NOT NULL)
    AND (status = 'voided') = (voided_at IS NOT NULL)),
  ADD CONSTRAINT ck_payments_reference_length
    CHECK (reference IS NULL OR char_length(reference) <= 120),
  ADD CONSTRAINT ck_payments_void_reason_length
    CHECK (void_reason IS NULL OR char_length(void_reason) <= 500);

-- A payment is a record of money received: it is never deleted, and once recorded only the
-- move to 'voided' is allowed (a mistake is voided and recorded again, leaving a trail).
CREATE FUNCTION protect_payments() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'payments are never deleted; void them instead'
      USING ERRCODE = 'restrict_violation';
  END IF;
  IF OLD.status = 'voided' AND NEW.status IS DISTINCT FROM OLD.status THEN
    RAISE EXCEPTION 'a voided payment cannot be restored' USING ERRCODE = 'restrict_violation';
  END IF;
  IF NEW.amount IS DISTINCT FROM OLD.amount OR
     NEW.order_id IS DISTINCT FROM OLD.order_id OR
     NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
     NEW.method IS DISTINCT FROM OLD.method OR
     NEW.reference IS DISTINCT FROM OLD.reference OR
     NEW.received_at IS DISTINCT FROM OLD.received_at OR
     NEW.payment_number IS DISTINCT FROM OLD.payment_number OR
     NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key OR
     NEW.created_at IS DISTINCT FROM OLD.created_at THEN
    RAISE EXCEPTION 'payment details are fixed once recorded; void it and record a new one'
      USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER trg_payments_protect BEFORE UPDATE OR DELETE ON payments
  FOR EACH ROW EXECUTE FUNCTION protect_payments();

-- The paid amount on an order always equals the sum of its recorded (not voided) payments.
-- Checked when the transaction commits, so a payment and its order can change together.
CREATE FUNCTION check_order_amount_paid() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  target uuid;
  paid numeric(12,2);
  recorded numeric(12,2);
BEGIN
  IF TG_TABLE_NAME = 'payments' THEN
    target := NEW.order_id;
  ELSE
    target := NEW.id;
  END IF;
  SELECT amount_paid INTO paid FROM orders WHERE id = target;
  SELECT COALESCE(sum(amount), 0) INTO recorded FROM payments
   WHERE order_id = target AND status = 'recorded';
  IF paid IS DISTINCT FROM recorded THEN
    RAISE EXCEPTION 'order % amount_paid % does not match its recorded payments %',
      target, paid, recorded USING ERRCODE = 'check_violation';
  END IF;
  RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER trg_payments_amount_paid_consistent
  AFTER INSERT OR UPDATE ON payments DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION check_order_amount_paid();
CREATE CONSTRAINT TRIGGER trg_orders_amount_paid_consistent
  AFTER UPDATE OF amount_paid ON orders DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION check_order_amount_paid();

-- ---------------------------------------------------------------- orders
ALTER TABLE orders
  ADD COLUMN cancelled_at timestamptz,
  ADD COLUMN cancelled_by uuid,
  ADD CONSTRAINT fk_orders_cancelled_by_users FOREIGN KEY (cancelled_by)
    REFERENCES users (id) ON DELETE SET NULL;
UPDATE orders SET cancelled_at = updated_at WHERE status = 'cancelled' AND cancelled_at IS NULL;
ALTER TABLE orders
  ADD CONSTRAINT ck_orders_cancelled_at_matches_status
    CHECK ((status = 'cancelled') = (cancelled_at IS NOT NULL)),
  ADD CONSTRAINT ck_orders_cancel_reason_length
    CHECK (cancel_reason IS NULL OR char_length(cancel_reason) <= 500),
  ADD CONSTRAINT ck_orders_cancelled_unpaid
    CHECK (status <> 'cancelled' OR amount_paid = 0);
CREATE INDEX ix_payments_organization_id_received_at ON payments (organization_id, received_at);

ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind;
ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind
  CHECK (kind IN ('low_stock', 'lead_assigned', 'quotation_approval', 'quotation_approved',
                  'quotation_sent', 'quotation_decided', 'payment_recorded', 'order_cancelled',
                  'order_stock_reserved'));
"""

DOWNGRADE_SQL = r"""
DELETE FROM notifications
  WHERE kind IN ('payment_recorded', 'order_cancelled', 'order_stock_reserved');
ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind;
ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind
  CHECK (kind IN ('low_stock', 'lead_assigned', 'quotation_approval', 'quotation_approved',
                  'quotation_sent', 'quotation_decided'));

DROP INDEX IF EXISTS ix_payments_organization_id_received_at;
ALTER TABLE orders
  DROP CONSTRAINT IF EXISTS ck_orders_cancelled_unpaid,
  DROP CONSTRAINT IF EXISTS ck_orders_cancel_reason_length,
  DROP CONSTRAINT IF EXISTS ck_orders_cancelled_at_matches_status,
  DROP CONSTRAINT IF EXISTS fk_orders_cancelled_by_users,
  DROP COLUMN IF EXISTS cancelled_by,
  DROP COLUMN IF EXISTS cancelled_at;

DROP TRIGGER IF EXISTS trg_orders_amount_paid_consistent ON orders;
DROP TRIGGER IF EXISTS trg_payments_amount_paid_consistent ON payments;
DROP FUNCTION IF EXISTS check_order_amount_paid();
DROP TRIGGER IF EXISTS trg_payments_protect ON payments;
DROP FUNCTION IF EXISTS protect_payments();

ALTER TABLE payments
  DROP CONSTRAINT IF EXISTS ck_payments_void_reason_length,
  DROP CONSTRAINT IF EXISTS ck_payments_reference_length,
  DROP CONSTRAINT IF EXISTS ck_payments_void_consistent,
  ADD CONSTRAINT ck_payments_void_needs_reason
    CHECK (status <> 'voided' OR void_reason IS NOT NULL),
  DROP CONSTRAINT IF EXISTS fk_payments_voided_by_users,
  DROP COLUMN IF EXISTS voided_by,
  DROP COLUMN IF EXISTS voided_at;
"""


def upgrade() -> None:
    for statement in split_sql(UPGRADE_SQL):
        op.execute(statement)


def downgrade() -> None:
    for statement in split_sql(DOWNGRADE_SQL):
        op.execute(statement)
