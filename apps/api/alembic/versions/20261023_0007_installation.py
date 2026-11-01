"""Installation: technician visits (appointments) with a crew that can never be double-booked,
installed products (assets) with serial numbers, warranties and maintenance schedules.

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-23 09:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

from app.core.sql_script import split_sql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = r"""
-- ---------------------------------------------------------------- catalogue: maintenance
ALTER TABLE products
  ADD COLUMN maintenance_interval_months integer,
  ADD COLUMN maintenance_task text,
  ADD CONSTRAINT ck_products_maintenance_interval_range
    CHECK (maintenance_interval_months IS NULL OR maintenance_interval_months BETWEEN 1 AND 120),
  ADD CONSTRAINT ck_products_maintenance_task_with_interval
    CHECK ((maintenance_interval_months IS NULL) = (maintenance_task IS NULL)),
  ADD CONSTRAINT ck_products_maintenance_task_length
    CHECK (maintenance_task IS NULL OR char_length(maintenance_task) BETWEEN 3 AND 120);

ALTER TABLE document_sequences DROP CONSTRAINT ck_document_sequences_doc_type;
ALTER TABLE document_sequences ADD CONSTRAINT ck_document_sequences_doc_type
  CHECK (doc_type IN ('quotation', 'order', 'payment', 'ticket', 'lead', 'job'));

-- ---------------------------------------------------------------- appointments
CREATE TABLE appointments (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  appointment_number text NOT NULL,
  type text NOT NULL,
  order_id uuid,
  customer_id uuid NOT NULL,
  status text NOT NULL DEFAULT 'scheduled',
  scheduled_start timestamptz NOT NULL,
  scheduled_end timestamptz NOT NULL,
  site_address text NOT NULL,
  contact_phone text,
  instructions text,
  checklist jsonb NOT NULL DEFAULT '[]'::jsonb,
  completion_notes text,
  revisit_reason text,
  started_at timestamptz,
  completed_at timestamptz,
  cancel_reason text,
  cancelled_at timestamptz,
  cancelled_by uuid,
  created_by uuid,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_appointments PRIMARY KEY (id),
  CONSTRAINT fk_appointments_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_appointments_order_id_orders FOREIGN KEY (order_id)
    REFERENCES orders (id) ON DELETE RESTRICT,
  CONSTRAINT fk_appointments_customer_id_customers FOREIGN KEY (customer_id)
    REFERENCES customers (id) ON DELETE RESTRICT,
  CONSTRAINT fk_appointments_cancelled_by_users FOREIGN KEY (cancelled_by)
    REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT fk_appointments_created_by_users FOREIGN KEY (created_by)
    REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT uq_appointments_organization_id_appointment_number
    UNIQUE (organization_id, appointment_number),
  CONSTRAINT ck_appointments_type
    CHECK (type IN ('installation', 'maintenance', 'service', 'site_survey')),
  CONSTRAINT ck_appointments_status CHECK (status IN (
    'scheduled', 'en_route', 'in_progress', 'completed', 'needs_revisit', 'cancelled')),
  CONSTRAINT ck_appointments_installation_has_order
    CHECK (type <> 'installation' OR order_id IS NOT NULL),
  CONSTRAINT ck_appointments_window_order CHECK (scheduled_end > scheduled_start),
  CONSTRAINT ck_appointments_window_length
    CHECK (scheduled_end - scheduled_start <= interval '12 hours'),
  CONSTRAINT ck_appointments_checklist_array CHECK (jsonb_typeof(checklist) = 'array'),
  CONSTRAINT ck_appointments_started_at_matches_status CHECK (
    (status IN ('in_progress', 'completed', 'needs_revisit')) = (started_at IS NOT NULL)),
  CONSTRAINT ck_appointments_completed_at_matches_status
    CHECK ((status = 'completed') = (completed_at IS NOT NULL)),
  CONSTRAINT ck_appointments_revisit_needs_reason
    CHECK ((status = 'needs_revisit') = (revisit_reason IS NOT NULL)),
  CONSTRAINT ck_appointments_cancel_consistent CHECK (
    (status = 'cancelled') = (cancelled_at IS NOT NULL)
    AND (status = 'cancelled') = (cancel_reason IS NOT NULL)),
  CONSTRAINT ck_appointments_contact_phone_format
    CHECK (contact_phone IS NULL OR contact_phone ~ '^\+[1-9][0-9]{7,14}$'),
  CONSTRAINT ck_appointments_text_lengths CHECK (
    char_length(site_address) BETWEEN 5 AND 300
    AND (instructions IS NULL OR char_length(instructions) <= 1000)
    AND (completion_notes IS NULL OR char_length(completion_notes) <= 2000)
    AND (revisit_reason IS NULL OR char_length(revisit_reason) <= 500)
    AND (cancel_reason IS NULL OR char_length(cancel_reason) <= 500))
);
CREATE INDEX ix_appointments_organization_id_scheduled_start
  ON appointments (organization_id, scheduled_start);
CREATE INDEX ix_appointments_order_id ON appointments (order_id);
CREATE INDEX ix_appointments_customer_id ON appointments (customer_id);
-- At most one installation visit planned or under way per order at any time.
CREATE UNIQUE INDEX uq_appointments_one_open_installation ON appointments (order_id)
  WHERE type = 'installation' AND status IN ('scheduled', 'en_route', 'in_progress');

-- A finished visit (completed, needs revisit, cancelled) is a fixed record, and visits are
-- never deleted.
CREATE FUNCTION protect_appointments() RETURNS trigger LANGUAGE plpgsql AS $$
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
CREATE TRIGGER trg_appointments_protect BEFORE UPDATE OR DELETE ON appointments
  FOR EACH ROW EXECUTE FUNCTION protect_appointments();

-- ---------------------------------------------------------------- crew
-- Each crew row carries a copy of its visit's time window so the exclusion constraint can
-- guarantee that no technician is ever booked on two overlapping visits. The copy is always
-- taken from the visit by triggers; whatever a client writes there is ignored.
CREATE TABLE appointment_technicians (
  appointment_id uuid NOT NULL,
  technician_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  scheduled_window tstzrange NOT NULL DEFAULT 'empty',
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_appointment_technicians PRIMARY KEY (appointment_id, technician_id),
  CONSTRAINT fk_appointment_technicians_appointment_id_appointments FOREIGN KEY (appointment_id)
    REFERENCES appointments (id) ON DELETE CASCADE,
  CONSTRAINT fk_appointment_technicians_technician_id_users FOREIGN KEY (technician_id)
    REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT fk_appointment_technicians_organization_id_organizations
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT ex_appointment_technicians_no_overlap EXCLUDE USING gist (
    technician_id WITH =, scheduled_window WITH &&) WHERE (is_active)
);
CREATE INDEX ix_appointment_technicians_technician_id
  ON appointment_technicians (technician_id);

CREATE FUNCTION sync_crew_window() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  visit appointments%ROWTYPE;
BEGIN
  SELECT * INTO visit FROM appointments WHERE id = NEW.appointment_id;
  IF visit.organization_id IS DISTINCT FROM NEW.organization_id THEN
    RAISE EXCEPTION 'crew and visit belong to different organisations'
      USING ERRCODE = 'check_violation';
  END IF;
  IF TG_OP = 'INSERT' AND visit.status IN ('completed', 'needs_revisit', 'cancelled') THEN
    RAISE EXCEPTION 'cannot add technicians to a finished visit'
      USING ERRCODE = 'restrict_violation';
  END IF;
  NEW.scheduled_window := tstzrange(visit.scheduled_start, visit.scheduled_end, '[)');
  NEW.is_active := visit.status <> 'cancelled';
  RETURN NEW;
END;
$$;
CREATE TRIGGER trg_appointment_technicians_sync BEFORE INSERT OR UPDATE
  ON appointment_technicians FOR EACH ROW EXECUTE FUNCTION sync_crew_window();

CREATE FUNCTION propagate_appointment_window() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  UPDATE appointment_technicians
     SET scheduled_window = tstzrange(NEW.scheduled_start, NEW.scheduled_end, '[)'),
         is_active = NEW.status <> 'cancelled'
   WHERE appointment_id = NEW.id;
  RETURN NULL;
END;
$$;
CREATE TRIGGER trg_appointments_propagate_window
  AFTER UPDATE OF scheduled_start, scheduled_end, status ON appointments
  FOR EACH ROW EXECUTE FUNCTION propagate_appointment_window();

-- ---------------------------------------------------------------- installed products
CREATE TABLE installed_assets (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  customer_id uuid NOT NULL,
  product_id uuid NOT NULL,
  order_id uuid,
  order_item_id uuid,
  appointment_id uuid,
  quantity integer NOT NULL,
  site_address text NOT NULL,
  installed_on date NOT NULL,
  status text NOT NULL DEFAULT 'active',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_installed_assets PRIMARY KEY (id),
  CONSTRAINT fk_installed_assets_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_installed_assets_customer_id_customers FOREIGN KEY (customer_id)
    REFERENCES customers (id) ON DELETE RESTRICT,
  CONSTRAINT fk_installed_assets_product_id_products FOREIGN KEY (product_id)
    REFERENCES products (id) ON DELETE RESTRICT,
  CONSTRAINT fk_installed_assets_order_id_orders FOREIGN KEY (order_id)
    REFERENCES orders (id) ON DELETE RESTRICT,
  CONSTRAINT fk_installed_assets_order_item_id_order_items FOREIGN KEY (order_item_id)
    REFERENCES order_items (id) ON DELETE RESTRICT,
  CONSTRAINT fk_installed_assets_appointment_id_appointments FOREIGN KEY (appointment_id)
    REFERENCES appointments (id) ON DELETE RESTRICT,
  -- an order line is registered once
  CONSTRAINT uq_installed_assets_order_item_id UNIQUE (order_item_id),
  CONSTRAINT ck_installed_assets_quantity_positive CHECK (quantity > 0),
  CONSTRAINT ck_installed_assets_status CHECK (status IN ('active', 'replaced', 'removed')),
  CONSTRAINT ck_installed_assets_site_address_length
    CHECK (char_length(site_address) BETWEEN 5 AND 300)
);
CREATE INDEX ix_installed_assets_organization_id_customer_id
  ON installed_assets (organization_id, customer_id);
CREATE INDEX ix_installed_assets_order_id ON installed_assets (order_id);

CREATE TABLE asset_serials (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  asset_id uuid NOT NULL,
  product_id uuid NOT NULL,
  serial_number text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_asset_serials PRIMARY KEY (id),
  CONSTRAINT fk_asset_serials_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_asset_serials_asset_id_installed_assets FOREIGN KEY (asset_id)
    REFERENCES installed_assets (id) ON DELETE RESTRICT,
  CONSTRAINT fk_asset_serials_product_id_products FOREIGN KEY (product_id)
    REFERENCES products (id) ON DELETE RESTRICT,
  -- a serial number identifies one physical unit of a product
  CONSTRAINT uq_asset_serials_organization_id_product_id_serial_number
    UNIQUE (organization_id, product_id, serial_number),
  CONSTRAINT ck_asset_serials_serial_format
    CHECK (serial_number ~ '^[A-Z0-9][A-Z0-9/._-]{2,59}$')
);
CREATE INDEX ix_asset_serials_asset_id ON asset_serials (asset_id);

-- No more serial numbers than units on an asset.
CREATE FUNCTION check_asset_serial_count() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF (SELECT count(*) FROM asset_serials WHERE asset_id = NEW.asset_id) >
     (SELECT quantity FROM installed_assets WHERE id = NEW.asset_id) THEN
    RAISE EXCEPTION 'more serial numbers than units on asset %', NEW.asset_id
      USING ERRCODE = 'check_violation';
  END IF;
  IF (SELECT product_id FROM installed_assets WHERE id = NEW.asset_id) <> NEW.product_id THEN
    RAISE EXCEPTION 'serial number product does not match the asset'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER trg_asset_serials_count AFTER INSERT OR UPDATE ON asset_serials
  FOR EACH ROW EXECUTE FUNCTION check_asset_serial_count();

CREATE TABLE warranties (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  asset_id uuid NOT NULL,
  type text NOT NULL,
  starts_on date NOT NULL,
  ends_on date NOT NULL,
  terms text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_warranties PRIMARY KEY (id),
  CONSTRAINT fk_warranties_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_warranties_asset_id_installed_assets FOREIGN KEY (asset_id)
    REFERENCES installed_assets (id) ON DELETE RESTRICT,
  CONSTRAINT ck_warranties_type CHECK (type IN ('manufacturer', 'installer', 'amc')),
  CONSTRAINT ck_warranties_dates CHECK (ends_on >= starts_on),
  CONSTRAINT ck_warranties_terms_length CHECK (terms IS NULL OR char_length(terms) <= 1000)
);
CREATE INDEX ix_warranties_asset_id_ends_on ON warranties (asset_id, ends_on);
CREATE UNIQUE INDEX uq_warranties_one_manufacturer_per_asset ON warranties (asset_id)
  WHERE type = 'manufacturer';
CREATE TRIGGER trg_warranties_append_only BEFORE UPDATE OR DELETE ON warranties
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

CREATE TABLE maintenance_schedules (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  asset_id uuid NOT NULL,
  task text NOT NULL,
  due_on date NOT NULL,
  status text NOT NULL DEFAULT 'upcoming',
  appointment_id uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_maintenance_schedules PRIMARY KEY (id),
  CONSTRAINT fk_maintenance_schedules_organization_id_organizations
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_maintenance_schedules_asset_id_installed_assets FOREIGN KEY (asset_id)
    REFERENCES installed_assets (id) ON DELETE RESTRICT,
  CONSTRAINT fk_maintenance_schedules_appointment_id_appointments FOREIGN KEY (appointment_id)
    REFERENCES appointments (id) ON DELETE RESTRICT,
  CONSTRAINT ck_maintenance_schedules_status
    CHECK (status IN ('upcoming', 'scheduled', 'done', 'skipped')),
  CONSTRAINT ck_maintenance_schedules_scheduled_has_visit
    CHECK (status <> 'scheduled' OR appointment_id IS NOT NULL),
  CONSTRAINT ck_maintenance_schedules_task_length CHECK (char_length(task) BETWEEN 3 AND 120)
);
CREATE INDEX ix_maintenance_schedules_organization_id_status_due_on
  ON maintenance_schedules (organization_id, status, due_on);
CREATE UNIQUE INDEX uq_maintenance_schedules_one_open_per_asset ON maintenance_schedules (asset_id)
  WHERE status IN ('upcoming', 'scheduled');

-- ---------------------------------------------------------------- permissions
INSERT INTO permissions (code, description) VALUES
  ('appointment:read', 'View installation and service visits (scoped by role)'),
  ('appointment:write', 'Book, reschedule and cancel visits'),
  ('appointment:work', 'Update progress and complete visits you are assigned to'),
  ('asset:read', 'View installed products, warranties and maintenance (scoped by role)');
-- Grant them to the system roles of existing organisations (the same matrix as
-- app/identity/permissions.py; the bootstrap keeps them in sync afterwards).
INSERT INTO role_permissions (role_id, permission_code)
SELECT r.id, p.code
  FROM roles r
  JOIN (VALUES
    ('admin', 'appointment:read'), ('admin', 'appointment:write'),
    ('admin', 'appointment:work'), ('admin', 'asset:read'),
    ('sales_executive', 'appointment:read'), ('sales_executive', 'appointment:write'),
    ('sales_executive', 'asset:read'),
    ('technician', 'appointment:read'), ('technician', 'appointment:work'),
    ('customer', 'appointment:read'), ('customer', 'asset:read')
  ) AS p (role_name, code) ON p.role_name = r.name
 WHERE r.is_system
ON CONFLICT DO NOTHING;

ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind;
ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind
  CHECK (kind IN ('low_stock', 'lead_assigned', 'quotation_approval', 'quotation_approved',
                  'quotation_sent', 'quotation_decided', 'payment_recorded', 'order_cancelled',
                  'order_stock_reserved', 'visit_scheduled', 'visit_changed', 'visit_cancelled',
                  'job_assigned', 'installation_completed', 'installation_revisit'));
"""

DOWNGRADE_SQL = r"""
DELETE FROM notifications WHERE kind IN ('visit_scheduled', 'visit_changed', 'visit_cancelled',
  'job_assigned', 'installation_completed', 'installation_revisit');
ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind;
ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind
  CHECK (kind IN ('low_stock', 'lead_assigned', 'quotation_approval', 'quotation_approved',
                  'quotation_sent', 'quotation_decided', 'payment_recorded', 'order_cancelled',
                  'order_stock_reserved'));

DELETE FROM role_permissions WHERE permission_code IN
  ('appointment:read', 'appointment:write', 'appointment:work', 'asset:read');
DELETE FROM permissions WHERE code IN
  ('appointment:read', 'appointment:write', 'appointment:work', 'asset:read');

DROP TABLE IF EXISTS maintenance_schedules, warranties, asset_serials, installed_assets,
  appointment_technicians, appointments CASCADE;
DROP FUNCTION IF EXISTS check_asset_serial_count();
DROP FUNCTION IF EXISTS propagate_appointment_window();
DROP FUNCTION IF EXISTS sync_crew_window();
DROP FUNCTION IF EXISTS protect_appointments();

DELETE FROM document_sequences WHERE doc_type = 'job';
ALTER TABLE document_sequences DROP CONSTRAINT ck_document_sequences_doc_type;
ALTER TABLE document_sequences ADD CONSTRAINT ck_document_sequences_doc_type
  CHECK (doc_type IN ('quotation', 'order', 'payment', 'ticket', 'lead'));

ALTER TABLE products
  DROP CONSTRAINT IF EXISTS ck_products_maintenance_task_length,
  DROP CONSTRAINT IF EXISTS ck_products_maintenance_task_with_interval,
  DROP CONSTRAINT IF EXISTS ck_products_maintenance_interval_range,
  DROP COLUMN IF EXISTS maintenance_task,
  DROP COLUMN IF EXISTS maintenance_interval_months;
"""


def upgrade() -> None:
    for statement in split_sql(UPGRADE_SQL):
        op.execute(statement)


def downgrade() -> None:
    for statement in split_sql(DOWNGRADE_SQL):
        op.execute(statement)
