"""Link a quotation to the recommendation it was prepared from, so recommendations can be
evaluated on real outcomes (which ranked product was quoted, and whether it was ordered).

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-04 09:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

from app.core.sql_script import split_sql

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = r"""
ALTER TABLE quotations
  ADD COLUMN recommendation_run_id uuid,
  ADD CONSTRAINT fk_quotations_recommendation_run_id_recommendation_runs
    FOREIGN KEY (recommendation_run_id) REFERENCES recommendation_runs (id) ON DELETE RESTRICT;
CREATE INDEX ix_quotations_recommendation_run_id ON quotations (recommendation_run_id)
  WHERE recommendation_run_id IS NOT NULL;

-- the link is part of the record: set when the quotation is created, never changed
CREATE FUNCTION protect_quotation_recommendation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.recommendation_run_id IS DISTINCT FROM OLD.recommendation_run_id THEN
    RAISE EXCEPTION 'a quotation keeps the recommendation it came from'
      USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER trg_quotations_protect_recommendation BEFORE UPDATE OF recommendation_run_id
  ON quotations FOR EACH ROW EXECUTE FUNCTION protect_quotation_recommendation();
"""

DOWNGRADE_SQL = r"""
DROP TRIGGER IF EXISTS trg_quotations_protect_recommendation ON quotations;
DROP FUNCTION IF EXISTS protect_quotation_recommendation();
DROP INDEX IF EXISTS ix_quotations_recommendation_run_id;
ALTER TABLE quotations DROP COLUMN IF EXISTS recommendation_run_id;
"""


def upgrade() -> None:
    for statement in split_sql(UPGRADE_SQL):
        op.execute(statement)


def downgrade() -> None:
    for statement in split_sql(DOWNGRADE_SQL):
        op.execute(statement)
