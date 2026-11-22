"""Recommender v2 (Prompt 6): the weights each run used and where they came from, and per
recommended product the installation charge, availability and the attributes compared.

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-03 09:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

from app.core.sql_script import split_sql

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROTECT_V1 = r"""
CREATE OR REPLACE FUNCTION protect_recommendation_runs() RETURNS trigger LANGUAGE plpgsql AS $$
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
"""

UPGRADE_SQL = r"""
ALTER TABLE recommendation_runs
  ADD COLUMN scoring_weights jsonb NOT NULL DEFAULT '{}',
  ADD COLUMN config_source text NOT NULL DEFAULT 'default',
  ADD CONSTRAINT ck_recommendation_runs_scoring_weights_object
    CHECK (jsonb_typeof(scoring_weights) = 'object'),
  ADD CONSTRAINT ck_recommendation_runs_config_source
    CHECK (config_source IN ('default', 'organisation'));

ALTER TABLE recommendation_items
  ADD COLUMN installation_charge numeric(12,2) NOT NULL DEFAULT 0,
  ADD COLUMN availability text,
  ADD COLUMN available_units integer,
  ADD COLUMN attributes jsonb NOT NULL DEFAULT '[]',
  ADD CONSTRAINT ck_recommendation_items_installation_charge_non_negative
    CHECK (installation_charge >= 0),
  ADD CONSTRAINT ck_recommendation_items_availability
    CHECK (availability IS NULL OR availability IN ('in_stock', 'made_to_order', 'out_of_stock')),
  ADD CONSTRAINT ck_recommendation_items_available_units_non_negative
    CHECK (available_units IS NULL OR available_units >= 0),
  ADD CONSTRAINT ck_recommendation_items_attributes_array
    CHECK (jsonb_typeof(attributes) = 'array');

CREATE OR REPLACE FUNCTION protect_recommendation_runs() RETURNS trigger LANGUAGE plpgsql AS $$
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
     NEW.scoring_weights IS DISTINCT FROM OLD.scoring_weights OR
     NEW.config_source IS DISTINCT FROM OLD.config_source OR
     NEW.created_by IS DISTINCT FROM OLD.created_by OR
     NEW.created_at IS DISTINCT FROM OLD.created_at THEN
    RAISE EXCEPTION 'a recommendation run keeps its answers and results'
      USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END;
$$;
"""

DOWNGRADE_SQL = (
    PROTECT_V1
    + r"""
ALTER TABLE recommendation_items
  DROP COLUMN IF EXISTS attributes,
  DROP COLUMN IF EXISTS available_units,
  DROP COLUMN IF EXISTS availability,
  DROP COLUMN IF EXISTS installation_charge;
ALTER TABLE recommendation_runs
  DROP COLUMN IF EXISTS config_source,
  DROP COLUMN IF EXISTS scoring_weights;
"""
)


def upgrade() -> None:
    for statement in split_sql(UPGRADE_SQL):
        op.execute(statement)


def downgrade() -> None:
    for statement in split_sql(DOWNGRADE_SQL):
        op.execute(statement)
