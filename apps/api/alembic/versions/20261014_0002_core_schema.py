"""Core schema: tenancy, identity, audit, catalogue, inventory, CRM and sales.

Written as explicit SQL so every constraint, index and trigger is visible in
review (docs/DATABASE_DESIGN.md). Constraint names match the SQLAlchemy models
exactly so `alembic check` stays clean. Field service, support, notifications
and AI tables arrive with their phases.

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-14 00:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = r"""
-- ---------------------------------------------------------------- helpers
CREATE FUNCTION forbid_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% rows are append-only', TG_TABLE_NAME USING ERRCODE = 'restrict_violation';
END;
$$;

-- ---------------------------------------------------------------- tenancy
CREATE TABLE organizations (
  id uuid NOT NULL,
  name text NOT NULL,
  slug text NOT NULL,
  timezone text NOT NULL DEFAULT 'Asia/Kolkata',
  currency char(3) NOT NULL DEFAULT 'INR',
  settings jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_organizations PRIMARY KEY (id),
  CONSTRAINT uq_organizations_slug UNIQUE (slug),
  CONSTRAINT ck_organizations_slug_format CHECK (slug ~ '^[a-z0-9-]{2,50}$')
);

-- ---------------------------------------------------------------- identity
CREATE TABLE users (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  email citext NOT NULL,
  full_name text NOT NULL,
  phone text,
  password_hash text NOT NULL,
  is_active boolean NOT NULL DEFAULT true,
  email_verified_at timestamptz,
  last_login_at timestamptz,
  password_changed_at timestamptz NOT NULL DEFAULT now(),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_users PRIMARY KEY (id),
  CONSTRAINT fk_users_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT uq_users_organization_id_email UNIQUE (organization_id, email),
  CONSTRAINT ck_users_full_name_length CHECK (char_length(full_name) BETWEEN 2 AND 120)
);

CREATE TABLE permissions (
  code text NOT NULL,
  description text NOT NULL,
  CONSTRAINT pk_permissions PRIMARY KEY (code),
  CONSTRAINT ck_permissions_code_format CHECK (code ~ '^[a-z_]+:[a-z_]+$')
);

CREATE TABLE roles (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  name text NOT NULL,
  description text NOT NULL DEFAULT '',
  is_system boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_roles PRIMARY KEY (id),
  CONSTRAINT fk_roles_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT uq_roles_organization_id_name UNIQUE (organization_id, name)
);

CREATE TABLE role_permissions (
  role_id uuid NOT NULL,
  permission_code text NOT NULL,
  CONSTRAINT pk_role_permissions PRIMARY KEY (role_id, permission_code),
  CONSTRAINT fk_role_permissions_role_id_roles FOREIGN KEY (role_id)
    REFERENCES roles (id) ON DELETE CASCADE,
  CONSTRAINT fk_role_permissions_permission_code_permissions FOREIGN KEY (permission_code)
    REFERENCES permissions (code) ON DELETE RESTRICT
);

-- MVP: exactly one role per user (uq on user_id). The table shape allows many later.
CREATE TABLE user_roles (
  user_id uuid NOT NULL,
  role_id uuid NOT NULL,
  CONSTRAINT pk_user_roles PRIMARY KEY (user_id, role_id),
  CONSTRAINT fk_user_roles_user_id_users FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
  CONSTRAINT fk_user_roles_role_id_roles FOREIGN KEY (role_id) REFERENCES roles (id) ON DELETE RESTRICT,
  CONSTRAINT uq_user_roles_user_id UNIQUE (user_id)
);

CREATE TABLE user_sessions (
  id uuid NOT NULL,
  user_id uuid NOT NULL,
  token_hash char(64) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  ip inet,
  user_agent text,
  CONSTRAINT pk_user_sessions PRIMARY KEY (id),
  CONSTRAINT fk_user_sessions_user_id_users FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
  CONSTRAINT uq_user_sessions_token_hash UNIQUE (token_hash),
  CONSTRAINT ck_user_sessions_expiry_after_creation CHECK (expires_at > created_at)
);
CREATE INDEX ix_user_sessions_user_id ON user_sessions (user_id);
CREATE INDEX ix_user_sessions_expires_at ON user_sessions (expires_at);

CREATE TABLE password_reset_tokens (
  id uuid NOT NULL,
  user_id uuid NOT NULL,
  token_hash char(64) NOT NULL,
  expires_at timestamptz NOT NULL,
  used_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_password_reset_tokens PRIMARY KEY (id),
  CONSTRAINT fk_password_reset_tokens_user_id_users FOREIGN KEY (user_id)
    REFERENCES users (id) ON DELETE CASCADE,
  CONSTRAINT uq_password_reset_tokens_token_hash UNIQUE (token_hash)
);
CREATE INDEX ix_password_reset_tokens_user_id ON password_reset_tokens (user_id);

-- ---------------------------------------------------------------- audit & outbox
CREATE TABLE audit_logs (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  actor_id uuid,
  actor_type text NOT NULL,
  action text NOT NULL,
  entity_type text NOT NULL,
  entity_id uuid,
  before jsonb,
  after jsonb,
  ip inet,
  request_id text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_audit_logs PRIMARY KEY (id),
  CONSTRAINT fk_audit_logs_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_audit_logs_actor_id_users FOREIGN KEY (actor_id) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT ck_audit_logs_actor_type CHECK (actor_type IN ('user', 'system', 'anonymous'))
);
CREATE INDEX ix_audit_logs_organization_id_entity ON audit_logs (organization_id, entity_type, entity_id);
CREATE INDEX ix_audit_logs_organization_id_created_at ON audit_logs (organization_id, created_at);
CREATE TRIGGER trg_audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

CREATE TABLE outbox_messages (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  channel text NOT NULL,
  recipient text NOT NULL,
  template text NOT NULL,
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  status text NOT NULL DEFAULT 'pending',
  attempts integer NOT NULL DEFAULT 0,
  next_attempt_at timestamptz NOT NULL DEFAULT now(),
  last_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_outbox_messages PRIMARY KEY (id),
  CONSTRAINT fk_outbox_messages_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT ck_outbox_messages_channel CHECK (channel IN ('email')),
  CONSTRAINT ck_outbox_messages_status CHECK (status IN ('pending', 'sent', 'failed'))
);
CREATE INDEX ix_outbox_messages_status_next_attempt_at ON outbox_messages (status, next_attempt_at);

CREATE TABLE document_sequences (
  organization_id uuid NOT NULL,
  doc_type text NOT NULL,
  year integer NOT NULL,
  last_value integer NOT NULL,
  CONSTRAINT pk_document_sequences PRIMARY KEY (organization_id, doc_type, year),
  CONSTRAINT fk_document_sequences_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT ck_document_sequences_doc_type CHECK (doc_type IN ('quotation', 'order', 'payment', 'ticket')),
  CONSTRAINT ck_document_sequences_last_value_positive CHECK (last_value > 0)
);

-- ---------------------------------------------------------------- catalogue
CREATE TABLE categories (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  parent_id uuid,
  name text NOT NULL,
  slug text NOT NULL,
  is_active boolean NOT NULL DEFAULT true,
  sort_order integer NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_categories PRIMARY KEY (id),
  CONSTRAINT fk_categories_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_categories_parent_id_categories FOREIGN KEY (parent_id) REFERENCES categories (id) ON DELETE RESTRICT,
  CONSTRAINT uq_categories_organization_id_slug UNIQUE (organization_id, slug)
);

CREATE TABLE products (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  category_id uuid NOT NULL,
  sku text NOT NULL,
  name text NOT NULL,
  slug text NOT NULL,
  brand text,
  model text,
  description text,
  specifications jsonb NOT NULL DEFAULT '{}'::jsonb,
  unit_of_measure text NOT NULL DEFAULT 'unit',
  is_stocked boolean NOT NULL DEFAULT true,
  is_published boolean NOT NULL DEFAULT false,
  current_price numeric(12,2) NOT NULL,
  tax_rate numeric(5,2) NOT NULL,
  warranty_months integer NOT NULL DEFAULT 0,
  archived_at timestamptz,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_products PRIMARY KEY (id),
  CONSTRAINT fk_products_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_products_category_id_categories FOREIGN KEY (category_id) REFERENCES categories (id) ON DELETE RESTRICT,
  CONSTRAINT uq_products_organization_id_sku UNIQUE (organization_id, sku),
  CONSTRAINT uq_products_organization_id_slug UNIQUE (organization_id, slug),
  CONSTRAINT ck_products_current_price_non_negative CHECK (current_price >= 0),
  CONSTRAINT ck_products_tax_rate_range CHECK (tax_rate >= 0 AND tax_rate <= 100),
  CONSTRAINT ck_products_warranty_months_non_negative CHECK (warranty_months >= 0),
  CONSTRAINT ck_products_unit_of_measure CHECK (unit_of_measure IN ('unit', 'set', 'metre'))
);
CREATE INDEX ix_products_organization_id_category_id ON products (organization_id, category_id, is_published);

CREATE TABLE product_prices (
  id uuid NOT NULL,
  product_id uuid NOT NULL,
  price numeric(12,2) NOT NULL,
  tax_rate numeric(5,2) NOT NULL,
  effective_from timestamptz NOT NULL DEFAULT now(),
  changed_by uuid,
  CONSTRAINT pk_product_prices PRIMARY KEY (id),
  CONSTRAINT fk_product_prices_product_id_products FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE RESTRICT,
  CONSTRAINT fk_product_prices_changed_by_users FOREIGN KEY (changed_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT ck_product_prices_price_non_negative CHECK (price >= 0)
);
CREATE INDEX ix_product_prices_product_id_effective_from ON product_prices (product_id, effective_from);
CREATE TRIGGER trg_product_prices_append_only BEFORE UPDATE OR DELETE ON product_prices
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

-- ---------------------------------------------------------------- inventory
CREATE TABLE stock_locations (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  name text NOT NULL,
  type text NOT NULL DEFAULT 'warehouse',
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_stock_locations PRIMARY KEY (id),
  CONSTRAINT fk_stock_locations_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT uq_stock_locations_organization_id_name UNIQUE (organization_id, name),
  CONSTRAINT ck_stock_locations_type CHECK (type IN ('warehouse', 'van'))
);

CREATE TABLE stock_levels (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  product_id uuid NOT NULL,
  location_id uuid NOT NULL,
  on_hand integer NOT NULL DEFAULT 0,
  reserved integer NOT NULL DEFAULT 0,
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_stock_levels PRIMARY KEY (id),
  CONSTRAINT fk_stock_levels_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_stock_levels_product_id_products FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE RESTRICT,
  CONSTRAINT fk_stock_levels_location_id_stock_locations FOREIGN KEY (location_id)
    REFERENCES stock_locations (id) ON DELETE RESTRICT,
  CONSTRAINT uq_stock_levels_product_id_location_id UNIQUE (product_id, location_id),
  CONSTRAINT ck_stock_levels_on_hand_non_negative CHECK (on_hand >= 0),
  CONSTRAINT ck_stock_levels_reserved_within_on_hand CHECK (reserved >= 0 AND reserved <= on_hand)
);

CREATE TABLE stock_movements (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  product_id uuid NOT NULL,
  location_id uuid NOT NULL,
  movement_type text NOT NULL,
  quantity integer NOT NULL,
  on_hand_after integer NOT NULL,
  reserved_after integer NOT NULL,
  reference_type text,
  reference_id uuid,
  reason text,
  created_by uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_stock_movements PRIMARY KEY (id),
  CONSTRAINT fk_stock_movements_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_stock_movements_product_id_products FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE RESTRICT,
  CONSTRAINT fk_stock_movements_location_id_stock_locations FOREIGN KEY (location_id)
    REFERENCES stock_locations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_stock_movements_created_by_users FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT ck_stock_movements_movement_type CHECK (
    movement_type IN ('receipt', 'adjustment', 'reservation', 'release', 'issue')),
  CONSTRAINT ck_stock_movements_quantity_non_zero CHECK (quantity <> 0)
);
CREATE INDEX ix_stock_movements_organization_id_product_id ON stock_movements (organization_id, product_id, created_at);
CREATE INDEX ix_stock_movements_reference ON stock_movements (reference_type, reference_id);
CREATE TRIGGER trg_stock_movements_append_only BEFORE UPDATE OR DELETE ON stock_movements
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

-- ---------------------------------------------------------------- CRM
CREATE TABLE customers (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  user_id uuid,
  type text NOT NULL DEFAULT 'individual',
  full_name text NOT NULL,
  company_name text,
  email citext,
  phone text,
  gstin text,
  marketing_consent boolean NOT NULL DEFAULT false,
  marketing_consent_at timestamptz,
  notes text,
  anonymized_at timestamptz,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_customers PRIMARY KEY (id),
  CONSTRAINT fk_customers_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_customers_user_id_users FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT uq_customers_user_id UNIQUE (user_id),
  CONSTRAINT ck_customers_type CHECK (type IN ('individual', 'business')),
  CONSTRAINT ck_customers_contact_present CHECK (phone IS NOT NULL OR email IS NOT NULL),
  CONSTRAINT ck_customers_phone_format CHECK (phone IS NULL OR phone ~ '^\+[1-9][0-9]{7,14}$')
);
CREATE UNIQUE INDEX uq_customers_organization_id_phone ON customers (organization_id, phone)
  WHERE phone IS NOT NULL AND anonymized_at IS NULL;
CREATE UNIQUE INDEX uq_customers_organization_id_email ON customers (organization_id, email)
  WHERE email IS NOT NULL AND anonymized_at IS NULL;
CREATE INDEX ix_customers_full_name_trgm ON customers USING gin (full_name gin_trgm_ops);

CREATE TABLE leads (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  customer_id uuid NOT NULL,
  category_id uuid,
  source text NOT NULL,
  status text NOT NULL DEFAULT 'new',
  lost_reason text,
  assigned_to uuid,
  estimated_value numeric(12,2),
  next_follow_up_at timestamptz,
  requirements jsonb NOT NULL DEFAULT '{}'::jsonb,
  closed_at timestamptz,
  created_by uuid,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_leads PRIMARY KEY (id),
  CONSTRAINT fk_leads_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_leads_customer_id_customers FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE RESTRICT,
  CONSTRAINT fk_leads_category_id_categories FOREIGN KEY (category_id) REFERENCES categories (id) ON DELETE RESTRICT,
  CONSTRAINT fk_leads_assigned_to_users FOREIGN KEY (assigned_to) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT fk_leads_created_by_users FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT ck_leads_source CHECK (source IN ('website', 'recommendation', 'phone', 'walk_in', 'referral', 'other')),
  CONSTRAINT ck_leads_status CHECK (status IN ('new', 'contacted', 'qualified', 'site_survey', 'quoted', 'won', 'lost')),
  CONSTRAINT ck_leads_lost_needs_reason CHECK (status <> 'lost' OR lost_reason IS NOT NULL),
  CONSTRAINT ck_leads_open_needs_follow_up CHECK (status IN ('won', 'lost') OR next_follow_up_at IS NOT NULL),
  CONSTRAINT ck_leads_estimated_value_non_negative CHECK (estimated_value IS NULL OR estimated_value >= 0)
);
CREATE INDEX ix_leads_organization_id_assigned_to_status ON leads (organization_id, assigned_to, status);
CREATE INDEX ix_leads_organization_id_next_follow_up_at ON leads (organization_id, next_follow_up_at)
  WHERE status NOT IN ('won', 'lost');
CREATE INDEX ix_leads_customer_id ON leads (customer_id);

CREATE TABLE lead_activities (
  id uuid NOT NULL,
  lead_id uuid NOT NULL,
  type text NOT NULL,
  summary text NOT NULL,
  outcome text,
  occurred_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid,
  CONSTRAINT pk_lead_activities PRIMARY KEY (id),
  CONSTRAINT fk_lead_activities_lead_id_leads FOREIGN KEY (lead_id) REFERENCES leads (id) ON DELETE CASCADE,
  CONSTRAINT fk_lead_activities_created_by_users FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT ck_lead_activities_type CHECK (
    type IN ('call', 'visit', 'whatsapp', 'email', 'note', 'status_change', 'assignment', 'created'))
);
CREATE INDEX ix_lead_activities_lead_id_occurred_at ON lead_activities (lead_id, occurred_at);

-- ---------------------------------------------------------------- sales
CREATE TABLE quotations (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  quotation_number text NOT NULL,
  revision integer NOT NULL DEFAULT 1,
  parent_quotation_id uuid,
  customer_id uuid NOT NULL,
  lead_id uuid,
  status text NOT NULL DEFAULT 'draft',
  valid_until date NOT NULL,
  currency char(3) NOT NULL DEFAULT 'INR',
  subtotal numeric(12,2) NOT NULL DEFAULT 0,
  discount_total numeric(12,2) NOT NULL DEFAULT 0,
  tax_total numeric(12,2) NOT NULL DEFAULT 0,
  grand_total numeric(12,2) NOT NULL DEFAULT 0,
  discount_requires_approval boolean NOT NULL DEFAULT false,
  approved_by uuid,
  approved_at timestamptz,
  sent_at timestamptz,
  decided_at timestamptz,
  rejected_reason text,
  notes text,
  created_by uuid,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_quotations PRIMARY KEY (id),
  CONSTRAINT fk_quotations_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_quotations_parent_quotation_id_quotations FOREIGN KEY (parent_quotation_id)
    REFERENCES quotations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_quotations_customer_id_customers FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE RESTRICT,
  CONSTRAINT fk_quotations_lead_id_leads FOREIGN KEY (lead_id) REFERENCES leads (id) ON DELETE RESTRICT,
  CONSTRAINT fk_quotations_approved_by_users FOREIGN KEY (approved_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT fk_quotations_created_by_users FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT uq_quotations_organization_id_quotation_number_revision
    UNIQUE (organization_id, quotation_number, revision),
  CONSTRAINT ck_quotations_status CHECK (status IN (
    'draft', 'pending_approval', 'approved', 'sent', 'accepted', 'rejected', 'expired', 'superseded', 'converted')),
  CONSTRAINT ck_quotations_totals_consistent CHECK (grand_total = subtotal - discount_total + tax_total),
  CONSTRAINT ck_quotations_amounts_non_negative CHECK (
    subtotal >= 0 AND discount_total >= 0 AND tax_total >= 0 AND grand_total >= 0),
  CONSTRAINT ck_quotations_revision_positive CHECK (revision >= 1)
);
CREATE INDEX ix_quotations_organization_id_customer_id ON quotations (organization_id, customer_id);
CREATE INDEX ix_quotations_organization_id_status ON quotations (organization_id, status, created_at);

CREATE TABLE quotation_items (
  id uuid NOT NULL,
  quotation_id uuid NOT NULL,
  line_no integer NOT NULL,
  product_id uuid NOT NULL,
  sku_snapshot text NOT NULL,
  description_snapshot text NOT NULL,
  quantity numeric(12,3) NOT NULL,
  unit_price numeric(12,2) NOT NULL,
  discount_percent numeric(5,2) NOT NULL DEFAULT 0,
  discount_amount numeric(12,2) NOT NULL DEFAULT 0,
  tax_rate numeric(5,2) NOT NULL,
  tax_amount numeric(12,2) NOT NULL,
  line_total numeric(12,2) NOT NULL,
  CONSTRAINT pk_quotation_items PRIMARY KEY (id),
  CONSTRAINT fk_quotation_items_quotation_id_quotations FOREIGN KEY (quotation_id)
    REFERENCES quotations (id) ON DELETE CASCADE,
  CONSTRAINT fk_quotation_items_product_id_products FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE RESTRICT,
  CONSTRAINT uq_quotation_items_quotation_id_line_no UNIQUE (quotation_id, line_no),
  CONSTRAINT ck_quotation_items_quantity_positive CHECK (quantity > 0),
  CONSTRAINT ck_quotation_items_unit_price_non_negative CHECK (unit_price >= 0),
  CONSTRAINT ck_quotation_items_discount_percent_range CHECK (discount_percent >= 0 AND discount_percent <= 100),
  CONSTRAINT ck_quotation_items_tax_rate_range CHECK (tax_rate >= 0 AND tax_rate <= 100)
);

-- Once a quotation leaves draft, its prices and lines are frozen (revisions create a new row).
CREATE FUNCTION protect_quotation_pricing() RETURNS trigger LANGUAGE plpgsql AS $$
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
CREATE TRIGGER trg_quotations_protect_pricing BEFORE UPDATE ON quotations
  FOR EACH ROW EXECUTE FUNCTION protect_quotation_pricing();

-- Only drafts may be deleted; anything a customer has seen is kept for the record.
CREATE FUNCTION protect_quotation_delete() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'draft' THEN
    RAISE EXCEPTION 'only draft quotations can be deleted' USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN OLD;
END;
$$;
CREATE TRIGGER trg_quotations_protect_delete BEFORE DELETE ON quotations
  FOR EACH ROW EXECUTE FUNCTION protect_quotation_delete();

CREATE FUNCTION protect_quotation_items() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  parent_status text;
BEGIN
  SELECT status INTO parent_status FROM quotations
   WHERE id = COALESCE(NEW.quotation_id, OLD.quotation_id);
  -- parent_status is NULL when the parent itself is being deleted (cascade): allow.
  IF parent_status IS NOT NULL AND parent_status <> 'draft' THEN
    RAISE EXCEPTION 'quotation lines are frozen once the quotation leaves draft'
      USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN COALESCE(NEW, OLD);
END;
$$;
CREATE TRIGGER trg_quotation_items_protect BEFORE INSERT OR UPDATE OR DELETE ON quotation_items
  FOR EACH ROW EXECUTE FUNCTION protect_quotation_items();

CREATE TABLE orders (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  order_number text NOT NULL,
  quotation_id uuid,
  customer_id uuid NOT NULL,
  status text NOT NULL DEFAULT 'confirmed',
  cancel_reason text,
  currency char(3) NOT NULL DEFAULT 'INR',
  subtotal numeric(12,2) NOT NULL,
  discount_total numeric(12,2) NOT NULL,
  tax_total numeric(12,2) NOT NULL,
  grand_total numeric(12,2) NOT NULL,
  amount_paid numeric(12,2) NOT NULL DEFAULT 0,
  balance_due numeric(12,2) GENERATED ALWAYS AS (grand_total - amount_paid) STORED,
  created_by uuid,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_orders PRIMARY KEY (id),
  CONSTRAINT fk_orders_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_orders_quotation_id_quotations FOREIGN KEY (quotation_id) REFERENCES quotations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_orders_customer_id_customers FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE RESTRICT,
  CONSTRAINT fk_orders_created_by_users FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT uq_orders_organization_id_order_number UNIQUE (organization_id, order_number),
  -- One order per quotation: the database guarantees no duplicate conversion.
  CONSTRAINT uq_orders_quotation_id UNIQUE (quotation_id),
  CONSTRAINT ck_orders_status CHECK (status IN (
    'confirmed', 'awaiting_stock', 'scheduled', 'installing', 'installed', 'closed', 'cancelled')),
  CONSTRAINT ck_orders_cancel_needs_reason CHECK (status <> 'cancelled' OR cancel_reason IS NOT NULL),
  CONSTRAINT ck_orders_totals_consistent CHECK (grand_total = subtotal - discount_total + tax_total),
  CONSTRAINT ck_orders_amount_paid_range CHECK (amount_paid >= 0 AND amount_paid <= grand_total)
);
CREATE INDEX ix_orders_organization_id_customer_id ON orders (organization_id, customer_id);
CREATE INDEX ix_orders_organization_id_status ON orders (organization_id, status, created_at);

CREATE TABLE order_items (
  id uuid NOT NULL,
  order_id uuid NOT NULL,
  quotation_item_id uuid,
  line_no integer NOT NULL,
  product_id uuid NOT NULL,
  sku_snapshot text NOT NULL,
  description_snapshot text NOT NULL,
  quantity numeric(12,3) NOT NULL,
  unit_price numeric(12,2) NOT NULL,
  discount_percent numeric(5,2) NOT NULL,
  discount_amount numeric(12,2) NOT NULL,
  tax_rate numeric(5,2) NOT NULL,
  tax_amount numeric(12,2) NOT NULL,
  line_total numeric(12,2) NOT NULL,
  CONSTRAINT pk_order_items PRIMARY KEY (id),
  CONSTRAINT fk_order_items_order_id_orders FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE RESTRICT,
  CONSTRAINT fk_order_items_quotation_item_id_quotation_items FOREIGN KEY (quotation_item_id)
    REFERENCES quotation_items (id) ON DELETE RESTRICT,
  CONSTRAINT fk_order_items_product_id_products FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE RESTRICT,
  CONSTRAINT uq_order_items_order_id_line_no UNIQUE (order_id, line_no),
  CONSTRAINT ck_order_items_quantity_positive CHECK (quantity > 0)
);

CREATE TABLE stock_reservations (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  order_item_id uuid NOT NULL,
  product_id uuid NOT NULL,
  location_id uuid NOT NULL,
  quantity integer NOT NULL,
  status text NOT NULL DEFAULT 'active',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_stock_reservations PRIMARY KEY (id),
  CONSTRAINT fk_stock_reservations_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_stock_reservations_order_item_id_order_items FOREIGN KEY (order_item_id)
    REFERENCES order_items (id) ON DELETE RESTRICT,
  CONSTRAINT fk_stock_reservations_product_id_products FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE RESTRICT,
  CONSTRAINT fk_stock_reservations_location_id_stock_locations FOREIGN KEY (location_id)
    REFERENCES stock_locations (id) ON DELETE RESTRICT,
  CONSTRAINT ck_stock_reservations_quantity_positive CHECK (quantity > 0),
  CONSTRAINT ck_stock_reservations_status CHECK (status IN ('active', 'released', 'issued'))
);
CREATE INDEX ix_stock_reservations_order_item_id ON stock_reservations (order_item_id);

CREATE TABLE payments (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  payment_number text NOT NULL,
  order_id uuid NOT NULL,
  amount numeric(12,2) NOT NULL,
  method text NOT NULL,
  reference text,
  received_at timestamptz NOT NULL,
  recorded_by uuid,
  status text NOT NULL DEFAULT 'recorded',
  void_reason text,
  idempotency_key text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_payments PRIMARY KEY (id),
  CONSTRAINT fk_payments_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_payments_order_id_orders FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE RESTRICT,
  CONSTRAINT fk_payments_recorded_by_users FOREIGN KEY (recorded_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT uq_payments_organization_id_payment_number UNIQUE (organization_id, payment_number),
  CONSTRAINT uq_payments_organization_id_idempotency_key UNIQUE (organization_id, idempotency_key),
  CONSTRAINT ck_payments_amount_positive CHECK (amount > 0),
  CONSTRAINT ck_payments_method CHECK (method IN ('cash', 'upi', 'bank_transfer', 'cheque', 'card', 'other')),
  CONSTRAINT ck_payments_status CHECK (status IN ('recorded', 'voided')),
  CONSTRAINT ck_payments_void_needs_reason CHECK (status <> 'voided' OR void_reason IS NOT NULL)
);
CREATE INDEX ix_payments_order_id ON payments (order_id);

-- ---------------------------------------------------------------- permission catalogue
INSERT INTO permissions (code, description) VALUES
  ('user:manage', 'Create users, change roles, deactivate accounts'),
  ('audit:read', 'Read the audit log'),
  ('catalog:manage', 'Create and edit products, categories and prices'),
  ('inventory:read', 'View stock levels and movements'),
  ('inventory:manage', 'Receive and adjust stock'),
  ('customer:read', 'View customer records'),
  ('customer:write', 'Create and edit customer records'),
  ('lead:read', 'View leads'),
  ('lead:write', 'Create and update leads'),
  ('lead:assign', 'Assign leads to any salesperson'),
  ('quotation:read', 'View quotations (scoped by role)'),
  ('quotation:write', 'Create and edit draft quotations, send them'),
  ('quotation:approve', 'Approve discounts above the limit'),
  ('quotation:decide', 'Accept or reject a quotation sent to you'),
  ('order:read', 'View orders (scoped by role)'),
  ('order:write', 'Convert accepted quotations into orders'),
  ('order:cancel', 'Cancel orders'),
  ('payment:write', 'Record payments'),
  ('payment:void', 'Void payments');
"""

DOWNGRADE_SQL = r"""
DROP TABLE IF EXISTS payments, stock_reservations, order_items, orders, quotation_items, quotations,
  lead_activities, leads, customers, stock_movements, stock_levels, stock_locations, product_prices,
  products, categories, document_sequences, outbox_messages, audit_logs, password_reset_tokens,
  user_sessions, user_roles, role_permissions, roles, permissions, users, organizations CASCADE;
DROP FUNCTION IF EXISTS protect_quotation_items();
DROP FUNCTION IF EXISTS protect_quotation_delete();
DROP FUNCTION IF EXISTS protect_quotation_pricing();
DROP FUNCTION IF EXISTS forbid_mutation();
"""


def split_sql(script: str) -> list[str]:
    """Split a SQL script into statements, respecting $$-quoted bodies, strings and comments.

    asyncpg runs each command as a prepared statement, which cannot hold several commands.
    """
    statements: list[str] = []
    current: list[str] = []
    i, n = 0, len(script)
    in_dollar = in_string = False
    while i < n:
        ch = script[i]
        if not in_dollar and not in_string and script.startswith("--", i):
            end = script.find("\n", i)
            i = n if end == -1 else end + 1
            continue
        if not in_string and script.startswith("$$", i):
            in_dollar = not in_dollar
            current.append("$$")
            i += 2
            continue
        if not in_dollar and ch == "'":
            in_string = not in_string
        if ch == ";" and not in_dollar and not in_string:
            statement = "".join(current).strip()
            if statement:
                statements.append(statement)
            current = []
        else:
            current.append(ch)
        i += 1
    tail = "".join(current).strip()
    if tail:
        statements.append(tail)
    return statements


def upgrade() -> None:
    for statement in split_sql(UPGRADE_SQL):
        op.execute(statement)


def downgrade() -> None:
    for statement in split_sql(DOWNGRADE_SQL):
        op.execute(statement)
