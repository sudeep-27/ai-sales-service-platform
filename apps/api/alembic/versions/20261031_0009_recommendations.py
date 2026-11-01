"""Recommendations: stored runs (answers, derived needs, rule versions) and their ranked or
excluded products; customers can turn a run into a quote request (a lead).

Revision ID: 0009
Revises: 0008
Create Date: 2026-10-31 09:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

from app.core.sql_script import split_sql

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = r"""
CREATE TABLE recommendation_runs (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  category_id uuid NOT NULL,
  category_slug text NOT NULL,
  customer_id uuid,
  lead_id uuid,
  inputs jsonb NOT NULL,
  derived jsonb NOT NULL,
  assumptions jsonb NOT NULL DEFAULT '[]',
  engine_version text NOT NULL,
  ruleset_version text NOT NULL,
  eligible_count integer NOT NULL,
  top_product_id uuid,
  quote_requested_at timestamptz,
  created_by uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_recommendation_runs PRIMARY KEY (id),
  CONSTRAINT fk_recommendation_runs_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_recommendation_runs_category_id_categories FOREIGN KEY (category_id)
    REFERENCES categories (id) ON DELETE RESTRICT,
  CONSTRAINT fk_recommendation_runs_customer_id_customers FOREIGN KEY (customer_id)
    REFERENCES customers (id) ON DELETE RESTRICT,
  CONSTRAINT fk_recommendation_runs_lead_id_leads FOREIGN KEY (lead_id)
    REFERENCES leads (id) ON DELETE RESTRICT,
  CONSTRAINT fk_recommendation_runs_top_product_id_products FOREIGN KEY (top_product_id)
    REFERENCES products (id) ON DELETE RESTRICT,
  CONSTRAINT fk_recommendation_runs_created_by_users FOREIGN KEY (created_by)
    REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT ck_recommendation_runs_category_slug
    CHECK (category_slug IN ('solar', 'cctv', 'purifier')),
  CONSTRAINT ck_recommendation_runs_inputs_is_object CHECK (jsonb_typeof(inputs) = 'object'),
  CONSTRAINT ck_recommendation_runs_derived_is_array CHECK (jsonb_typeof(derived) = 'array'),
  CONSTRAINT ck_recommendation_runs_assumptions_is_array
    CHECK (jsonb_typeof(assumptions) = 'array'),
  CONSTRAINT ck_recommendation_runs_eligible_count_non_negative CHECK (eligible_count >= 0),
  -- a run attached to a lead belongs to that lead's customer
  CONSTRAINT ck_recommendation_runs_lead_has_customer
    CHECK (lead_id IS NULL OR customer_id IS NOT NULL),
  -- a quote request always produced (or reused) a lead
  CONSTRAINT ck_recommendation_runs_quote_request_has_lead
    CHECK (quote_requested_at IS NULL OR lead_id IS NOT NULL)
);
CREATE INDEX ix_recommendation_runs_organization_id_created_at
  ON recommendation_runs (organization_id, created_at);
CREATE INDEX ix_recommendation_runs_customer_id ON recommendation_runs (customer_id);
CREATE INDEX ix_recommendation_runs_lead_id ON recommendation_runs (lead_id);

-- A run is a record of what was recommended and why: never deleted, and only ever linked
-- to a lead (once) and marked as a quote request (once).
CREATE FUNCTION protect_recommendation_runs() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'recommendation runs are never deleted' USING ERRCODE = 'restrict_violation';
  END IF;
  IF (OLD.lead_id IS NOT NULL AND NEW.lead_id IS DISTINCT FROM OLD.lead_id) OR
     (OLD.quote_requested_at IS NOT NULL
        AND NEW.quote_requested_at IS DISTINCT FROM OLD.quote_requested_at) OR
     NEW.customer_id IS DISTINCT FROM OLD.customer_id OR
     NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
     NEW.category_id IS DISTINCT FROM OLD.category_id OR
     NEW.category_slug IS DISTINCT FROM OLD.category_slug OR
     NEW.inputs IS DISTINCT FROM OLD.inputs OR
     NEW.derived IS DISTINCT FROM OLD.derived OR
     NEW.assumptions IS DISTINCT FROM OLD.assumptions OR
     NEW.engine_version IS DISTINCT FROM OLD.engine_version OR
     NEW.ruleset_version IS DISTINCT FROM OLD.ruleset_version OR
     NEW.eligible_count IS DISTINCT FROM OLD.eligible_count OR
     NEW.top_product_id IS DISTINCT FROM OLD.top_product_id OR
     NEW.created_by IS DISTINCT FROM OLD.created_by OR
     NEW.created_at IS DISTINCT FROM OLD.created_at THEN
    RAISE EXCEPTION 'a recommendation run keeps its answers and results'
      USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER trg_recommendation_runs_protect BEFORE UPDATE OR DELETE ON recommendation_runs
  FOR EACH ROW EXECUTE FUNCTION protect_recommendation_runs();

CREATE TABLE recommendation_items (
  id uuid NOT NULL,
  run_id uuid NOT NULL,
  product_id uuid NOT NULL,
  sku_snapshot text NOT NULL,
  name_snapshot text NOT NULL,
  price_at_run numeric(12,2) NOT NULL,
  is_excluded boolean NOT NULL,
  rank integer,
  total_score numeric(6,3),
  headline text,
  score_breakdown jsonb NOT NULL DEFAULT '[]',
  warnings jsonb NOT NULL DEFAULT '[]',
  exclusion_reasons jsonb NOT NULL DEFAULT '[]',
  CONSTRAINT pk_recommendation_items PRIMARY KEY (id),
  CONSTRAINT fk_recommendation_items_run_id_recommendation_runs FOREIGN KEY (run_id)
    REFERENCES recommendation_runs (id) ON DELETE RESTRICT,
  CONSTRAINT fk_recommendation_items_product_id_products FOREIGN KEY (product_id)
    REFERENCES products (id) ON DELETE RESTRICT,
  CONSTRAINT uq_recommendation_items_run_id_product_id UNIQUE (run_id, product_id),
  CONSTRAINT ck_recommendation_items_price_non_negative CHECK (price_at_run >= 0),
  CONSTRAINT ck_recommendation_items_json_arrays CHECK (
    jsonb_typeof(score_breakdown) = 'array' AND jsonb_typeof(warnings) = 'array'
    AND jsonb_typeof(exclusion_reasons) = 'array'),
  -- a product is either ranked with a score and its explanation, or excluded with reasons
  CONSTRAINT ck_recommendation_items_ranked_or_excluded CHECK (
    (is_excluded AND rank IS NULL AND total_score IS NULL AND headline IS NULL
       AND jsonb_array_length(exclusion_reasons) > 0)
    OR (NOT is_excluded AND rank >= 1 AND total_score BETWEEN 0 AND 1 AND headline IS NOT NULL
       AND jsonb_array_length(score_breakdown) > 0 AND jsonb_array_length(exclusion_reasons) = 0))
);
CREATE UNIQUE INDEX uq_recommendation_items_run_id_rank ON recommendation_items (run_id, rank)
  WHERE NOT is_excluded;
CREATE TRIGGER trg_recommendation_items_append_only BEFORE UPDATE OR DELETE
  ON recommendation_items FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

INSERT INTO permissions (code, description) VALUES
  ('recommendation:run', 'Get product recommendations (customers: for themselves)');
INSERT INTO role_permissions (role_id, permission_code)
SELECT r.id, p.code
  FROM roles r
  JOIN (VALUES
    ('admin', 'recommendation:run'),
    ('sales_executive', 'recommendation:run'),
    ('customer', 'recommendation:run')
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
                  'ticket_resolved', 'quote_requested'));
"""

DOWNGRADE_SQL = r"""
DELETE FROM notifications WHERE kind = 'quote_requested';
ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind;
ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind
  CHECK (kind IN ('low_stock', 'lead_assigned', 'quotation_approval', 'quotation_approved',
                  'quotation_sent', 'quotation_decided', 'payment_recorded', 'order_cancelled',
                  'order_stock_reserved', 'visit_scheduled', 'visit_changed', 'visit_cancelled',
                  'job_assigned', 'installation_completed', 'installation_revisit',
                  'ticket_created', 'ticket_assigned', 'ticket_updated', 'ticket_comment',
                  'ticket_resolved'));

DELETE FROM role_permissions WHERE permission_code = 'recommendation:run';
DELETE FROM permissions WHERE code = 'recommendation:run';

DROP TABLE IF EXISTS recommendation_items, recommendation_runs CASCADE;
DROP FUNCTION IF EXISTS protect_recommendation_runs();
"""


def upgrade() -> None:
    for statement in split_sql(UPGRADE_SQL):
        op.execute(statement)


def downgrade() -> None:
    for statement in split_sql(DOWNGRADE_SQL):
        op.execute(statement)
