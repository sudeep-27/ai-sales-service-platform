"""Service: tickets with an append-only timeline and parts used, service and maintenance
visits, and closing maintenance tasks (done or skipped).

Revision ID: 0008
Revises: 0007
Create Date: 2026-10-24 09:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

from app.core.sql_script import split_sql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = r"""
-- ---------------------------------------------------------------- tickets
CREATE TABLE service_tickets (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  ticket_number text NOT NULL,
  customer_id uuid NOT NULL,
  asset_id uuid,
  channel text NOT NULL,
  category text NOT NULL,
  subject text NOT NULL,
  description text NOT NULL,
  priority text NOT NULL,
  status text NOT NULL DEFAULT 'open',
  assigned_to uuid,
  warranty_status text NOT NULL,
  is_chargeable boolean NOT NULL DEFAULT false,
  charge_amount numeric(12,2),
  sla_due_at timestamptz NOT NULL,
  first_response_at timestamptz,
  resolved_at timestamptz,
  closed_at timestamptz,
  resolution_notes text,
  created_by uuid,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_service_tickets PRIMARY KEY (id),
  CONSTRAINT fk_service_tickets_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_service_tickets_customer_id_customers FOREIGN KEY (customer_id)
    REFERENCES customers (id) ON DELETE RESTRICT,
  CONSTRAINT fk_service_tickets_asset_id_installed_assets FOREIGN KEY (asset_id)
    REFERENCES installed_assets (id) ON DELETE RESTRICT,
  CONSTRAINT fk_service_tickets_assigned_to_users FOREIGN KEY (assigned_to)
    REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT fk_service_tickets_created_by_users FOREIGN KEY (created_by)
    REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT uq_service_tickets_organization_id_ticket_number
    UNIQUE (organization_id, ticket_number),
  CONSTRAINT ck_service_tickets_channel CHECK (channel IN ('portal', 'phone', 'staff', 'email')),
  CONSTRAINT ck_service_tickets_category CHECK (category IN (
    'not_working', 'safety', 'leak', 'performance', 'noise', 'damage', 'installation_issue',
    'maintenance_request', 'other')),
  CONSTRAINT ck_service_tickets_priority CHECK (priority IN ('p1', 'p2', 'p3', 'p4')),
  CONSTRAINT ck_service_tickets_status CHECK (status IN (
    'open', 'assigned', 'in_progress', 'on_hold', 'resolved', 'closed')),
  CONSTRAINT ck_service_tickets_warranty_status
    CHECK (warranty_status IN ('in_warranty', 'amc', 'out_of_warranty', 'unknown')),
  -- someone owns every ticket that is being worked on
  CONSTRAINT ck_service_tickets_assigned_when_working CHECK (
    status NOT IN ('assigned', 'in_progress', 'on_hold', 'resolved') OR assigned_to IS NOT NULL),
  CONSTRAINT ck_service_tickets_resolved_evidence CHECK (
    status <> 'resolved' OR (resolved_at IS NOT NULL AND resolution_notes IS NOT NULL)),
  CONSTRAINT ck_service_tickets_closed_evidence CHECK (
    (status = 'closed') = (closed_at IS NOT NULL)
    AND (status <> 'closed' OR resolution_notes IS NOT NULL)),
  CONSTRAINT ck_service_tickets_charge CHECK (
    charge_amount IS NULL OR (charge_amount >= 0 AND is_chargeable)),
  CONSTRAINT ck_service_tickets_text_lengths CHECK (
    char_length(subject) BETWEEN 5 AND 150
    AND char_length(description) BETWEEN 10 AND 4000
    AND (resolution_notes IS NULL OR char_length(resolution_notes) BETWEEN 3 AND 2000)),
  CONSTRAINT ck_service_tickets_sla_after_creation CHECK (sla_due_at > created_at)
);
CREATE INDEX ix_service_tickets_organization_id_status_sla_due_at
  ON service_tickets (organization_id, status, sla_due_at);
CREATE INDEX ix_service_tickets_organization_id_customer_id
  ON service_tickets (organization_id, customer_id);
CREATE INDEX ix_service_tickets_assigned_to_status ON service_tickets (assigned_to, status);
CREATE INDEX ix_service_tickets_asset_id ON service_tickets (asset_id);

-- Tickets are never deleted and keep who raised them, for whom and about what.
CREATE FUNCTION protect_service_tickets() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'service tickets are never deleted; close them instead'
      USING ERRCODE = 'restrict_violation';
  END IF;
  IF OLD.status = 'closed' THEN
    RAISE EXCEPTION 'ticket % is closed and cannot change', OLD.ticket_number
      USING ERRCODE = 'restrict_violation';
  END IF;
  IF NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
     NEW.ticket_number IS DISTINCT FROM OLD.ticket_number OR
     NEW.customer_id IS DISTINCT FROM OLD.customer_id OR
     NEW.asset_id IS DISTINCT FROM OLD.asset_id OR
     NEW.channel IS DISTINCT FROM OLD.channel OR
     NEW.description IS DISTINCT FROM OLD.description OR
     NEW.warranty_status IS DISTINCT FROM OLD.warranty_status OR
     NEW.created_by IS DISTINCT FROM OLD.created_by OR
     NEW.created_at IS DISTINCT FROM OLD.created_at THEN
    RAISE EXCEPTION 'a ticket keeps its number, customer, product, description and warranty check'
      USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER trg_service_tickets_protect BEFORE UPDATE OR DELETE ON service_tickets
  FOR EACH ROW EXECUTE FUNCTION protect_service_tickets();

-- The timeline: what happened, who did it, and whether the customer may see it.
CREATE TABLE ticket_events (
  id uuid NOT NULL,
  ticket_id uuid NOT NULL,
  event_type text NOT NULL,
  from_value text,
  to_value text,
  body text,
  is_internal boolean NOT NULL DEFAULT false,
  actor_id uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_ticket_events PRIMARY KEY (id),
  CONSTRAINT fk_ticket_events_ticket_id_service_tickets FOREIGN KEY (ticket_id)
    REFERENCES service_tickets (id) ON DELETE RESTRICT,
  CONSTRAINT fk_ticket_events_actor_id_users FOREIGN KEY (actor_id)
    REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT ck_ticket_events_event_type CHECK (event_type IN (
    'created', 'status_change', 'assignment', 'comment', 'internal_note', 'part_used',
    'priority_change', 'charge_change', 'visit_booked')),
  CONSTRAINT ck_ticket_events_notes_are_internal
    CHECK (event_type <> 'internal_note' OR is_internal),
  CONSTRAINT ck_ticket_events_comment_has_body
    CHECK (event_type NOT IN ('comment', 'internal_note') OR char_length(btrim(body)) > 0),
  CONSTRAINT ck_ticket_events_body_length CHECK (body IS NULL OR char_length(body) <= 4000)
);
CREATE INDEX ix_ticket_events_ticket_id_created_at ON ticket_events (ticket_id, created_at);
CREATE TRIGGER trg_ticket_events_append_only BEFORE UPDATE OR DELETE ON ticket_events
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

CREATE TABLE ticket_parts (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  ticket_id uuid NOT NULL,
  product_id uuid NOT NULL,
  sku_snapshot text NOT NULL,
  description_snapshot text NOT NULL,
  quantity integer NOT NULL,
  unit_price numeric(12,2) NOT NULL,
  chargeable boolean NOT NULL,
  stock_movement_id uuid NOT NULL,
  recorded_by uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_ticket_parts PRIMARY KEY (id),
  CONSTRAINT fk_ticket_parts_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_ticket_parts_ticket_id_service_tickets FOREIGN KEY (ticket_id)
    REFERENCES service_tickets (id) ON DELETE RESTRICT,
  CONSTRAINT fk_ticket_parts_product_id_products FOREIGN KEY (product_id)
    REFERENCES products (id) ON DELETE RESTRICT,
  CONSTRAINT fk_ticket_parts_stock_movement_id_stock_movements FOREIGN KEY (stock_movement_id)
    REFERENCES stock_movements (id) ON DELETE RESTRICT,
  CONSTRAINT fk_ticket_parts_recorded_by_users FOREIGN KEY (recorded_by)
    REFERENCES users (id) ON DELETE SET NULL,
  -- every part used came out of stock through exactly one movement
  CONSTRAINT uq_ticket_parts_stock_movement_id UNIQUE (stock_movement_id),
  CONSTRAINT ck_ticket_parts_quantity_positive CHECK (quantity > 0),
  CONSTRAINT ck_ticket_parts_unit_price_non_negative CHECK (unit_price >= 0)
);
CREATE INDEX ix_ticket_parts_ticket_id ON ticket_parts (ticket_id);
CREATE TRIGGER trg_ticket_parts_append_only BEFORE UPDATE OR DELETE ON ticket_parts
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

-- ---------------------------------------------------------------- visits for tickets and maintenance
ALTER TABLE appointments
  ADD COLUMN ticket_id uuid,
  ADD COLUMN maintenance_schedule_id uuid,
  ADD CONSTRAINT fk_appointments_ticket_id_service_tickets FOREIGN KEY (ticket_id)
    REFERENCES service_tickets (id) ON DELETE RESTRICT,
  ADD CONSTRAINT fk_appointments_maintenance_schedule_id_maintenance_schedules
    FOREIGN KEY (maintenance_schedule_id) REFERENCES maintenance_schedules (id) ON DELETE RESTRICT,
  DROP CONSTRAINT ck_appointments_installation_has_order,
  -- each kind of visit points at exactly the record it serves
  ADD CONSTRAINT ck_appointments_target CHECK (
    (type = 'installation' AND order_id IS NOT NULL
       AND ticket_id IS NULL AND maintenance_schedule_id IS NULL)
    OR (type = 'service' AND ticket_id IS NOT NULL
       AND order_id IS NULL AND maintenance_schedule_id IS NULL)
    OR (type = 'maintenance' AND maintenance_schedule_id IS NOT NULL
       AND order_id IS NULL AND ticket_id IS NULL)
    OR (type = 'site_survey' AND ticket_id IS NULL AND maintenance_schedule_id IS NULL));
CREATE INDEX ix_appointments_ticket_id ON appointments (ticket_id);
CREATE UNIQUE INDEX uq_appointments_one_open_service ON appointments (ticket_id)
  WHERE type = 'service' AND status IN ('scheduled', 'en_route', 'in_progress');
CREATE UNIQUE INDEX uq_appointments_one_open_maintenance ON appointments (maintenance_schedule_id)
  WHERE type = 'maintenance' AND status IN ('scheduled', 'en_route', 'in_progress');

CREATE OR REPLACE FUNCTION protect_appointments() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'appointments are never deleted; cancel them instead'
      USING ERRCODE = 'restrict_violation';
  END IF;
  IF OLD.status IN ('completed', 'needs_revisit', 'cancelled') THEN
    RAISE EXCEPTION 'appointment % is finished (%) and cannot change', OLD.appointment_number,
      OLD.status USING ERRCODE = 'restrict_violation';
  END IF;
  IF NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
     NEW.appointment_number IS DISTINCT FROM OLD.appointment_number OR
     NEW.type IS DISTINCT FROM OLD.type OR
     NEW.order_id IS DISTINCT FROM OLD.order_id OR
     NEW.ticket_id IS DISTINCT FROM OLD.ticket_id OR
     NEW.maintenance_schedule_id IS DISTINCT FROM OLD.maintenance_schedule_id OR
     NEW.customer_id IS DISTINCT FROM OLD.customer_id OR
     NEW.created_at IS DISTINCT FROM OLD.created_at THEN
    RAISE EXCEPTION 'an appointment keeps its number, type, target and customer'
      USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END;
$$;

-- ---------------------------------------------------------------- maintenance tasks
ALTER TABLE maintenance_schedules
  ADD COLUMN closed_on date,
  ADD COLUMN skip_reason text,
  ADD CONSTRAINT ck_maintenance_schedules_closed_on_matches_status
    CHECK ((status IN ('done', 'skipped')) = (closed_on IS NOT NULL)),
  ADD CONSTRAINT ck_maintenance_schedules_skip_needs_reason
    CHECK ((status = 'skipped') = (skip_reason IS NOT NULL)),
  ADD CONSTRAINT ck_maintenance_schedules_skip_reason_length
    CHECK (skip_reason IS NULL OR char_length(skip_reason) BETWEEN 3 AND 500);

-- ---------------------------------------------------------------- permissions
INSERT INTO permissions (code, description) VALUES
  ('ticket:read', 'View service tickets (scoped by role)'),
  ('ticket:create', 'Raise service tickets'),
  ('ticket:assign', 'Assign tickets, change priority and charges, close tickets'),
  ('ticket:work', 'Work on tickets assigned to you: progress, resolution, parts used');
INSERT INTO role_permissions (role_id, permission_code)
SELECT r.id, p.code
  FROM roles r
  JOIN (VALUES
    ('admin', 'ticket:read'), ('admin', 'ticket:create'), ('admin', 'ticket:assign'),
    ('admin', 'ticket:work'),
    ('sales_executive', 'ticket:read'), ('sales_executive', 'ticket:create'),
    ('technician', 'ticket:read'), ('technician', 'ticket:work'),
    ('customer', 'ticket:read'), ('customer', 'ticket:create')
  ) AS p (role_name, code) ON p.role_name = r.name
 WHERE r.is_system
ON CONFLICT DO NOTHING;

ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind;
ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind
  CHECK (kind IN ('low_stock', 'lead_assigned', 'quotation_approval', 'quotation_approved',
                  'quotation_sent', 'quotation_decided', 'payment_recorded', 'order_cancelled',
                  'order_stock_reserved', 'visit_scheduled', 'visit_changed', 'visit_cancelled',
                  'job_assigned', 'installation_completed', 'installation_revisit',
                  'ticket_created', 'ticket_assigned', 'ticket_updated', 'ticket_comment',
                  'ticket_resolved'));
"""

DOWNGRADE_SQL = r"""
DELETE FROM notifications WHERE kind IN ('ticket_created', 'ticket_assigned', 'ticket_updated',
  'ticket_comment', 'ticket_resolved');
ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind;
ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind
  CHECK (kind IN ('low_stock', 'lead_assigned', 'quotation_approval', 'quotation_approved',
                  'quotation_sent', 'quotation_decided', 'payment_recorded', 'order_cancelled',
                  'order_stock_reserved', 'visit_scheduled', 'visit_changed', 'visit_cancelled',
                  'job_assigned', 'installation_completed', 'installation_revisit'));

DELETE FROM role_permissions WHERE permission_code IN
  ('ticket:read', 'ticket:create', 'ticket:assign', 'ticket:work');
DELETE FROM permissions WHERE code IN
  ('ticket:read', 'ticket:create', 'ticket:assign', 'ticket:work');

ALTER TABLE maintenance_schedules
  DROP CONSTRAINT IF EXISTS ck_maintenance_schedules_skip_reason_length,
  DROP CONSTRAINT IF EXISTS ck_maintenance_schedules_skip_needs_reason,
  DROP CONSTRAINT IF EXISTS ck_maintenance_schedules_closed_on_matches_status,
  DROP COLUMN IF EXISTS skip_reason,
  DROP COLUMN IF EXISTS closed_on;

CREATE OR REPLACE FUNCTION protect_appointments() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'appointments are never deleted; cancel them instead'
      USING ERRCODE = 'restrict_violation';
  END IF;
  IF OLD.status IN ('completed', 'needs_revisit', 'cancelled') THEN
    RAISE EXCEPTION 'appointment % is finished (%) and cannot change', OLD.appointment_number,
      OLD.status USING ERRCODE = 'restrict_violation';
  END IF;
  IF NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
     NEW.appointment_number IS DISTINCT FROM OLD.appointment_number OR
     NEW.type IS DISTINCT FROM OLD.type OR
     NEW.order_id IS DISTINCT FROM OLD.order_id OR
     NEW.customer_id IS DISTINCT FROM OLD.customer_id OR
     NEW.created_at IS DISTINCT FROM OLD.created_at THEN
    RAISE EXCEPTION 'an appointment keeps its number, type, order and customer'
      USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END;
$$;

DROP INDEX IF EXISTS uq_appointments_one_open_maintenance;
DROP INDEX IF EXISTS uq_appointments_one_open_service;
DROP INDEX IF EXISTS ix_appointments_ticket_id;
-- Service and maintenance visits cannot exist without their columns.
DELETE FROM appointment_technicians WHERE appointment_id IN
  (SELECT id FROM appointments WHERE type IN ('service', 'maintenance'));
UPDATE maintenance_schedules
   SET appointment_id = NULL,
       status = CASE WHEN status = 'scheduled' THEN 'upcoming' ELSE status END
 WHERE appointment_id IN (SELECT id FROM appointments WHERE type IN ('service', 'maintenance'));
ALTER TABLE appointments DISABLE TRIGGER trg_appointments_protect;
DELETE FROM appointments WHERE type IN ('service', 'maintenance');
ALTER TABLE appointments ENABLE TRIGGER trg_appointments_protect;
ALTER TABLE appointments
  DROP CONSTRAINT IF EXISTS ck_appointments_target,
  ADD CONSTRAINT ck_appointments_installation_has_order
    CHECK (type <> 'installation' OR order_id IS NOT NULL),
  DROP CONSTRAINT IF EXISTS fk_appointments_maintenance_schedule_id_maintenance_schedules,
  DROP CONSTRAINT IF EXISTS fk_appointments_ticket_id_service_tickets,
  DROP COLUMN IF EXISTS maintenance_schedule_id,
  DROP COLUMN IF EXISTS ticket_id;

DROP TABLE IF EXISTS ticket_parts, ticket_events, service_tickets CASCADE;
DROP FUNCTION IF EXISTS protect_service_tickets();
"""


def upgrade() -> None:
    for statement in split_sql(UPGRADE_SQL):
        op.execute(statement)


def downgrade() -> None:
    for statement in split_sql(DOWNGRADE_SQL):
        op.execute(statement)
