"""AI triage: a log of every call to an AI provider, triage suggestions on tickets, and
timeline events for category changes and applied suggestions.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-01 09:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

from app.core.sql_script import split_sql

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = r"""
CREATE TABLE ai_interactions (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  feature text NOT NULL,
  provider text NOT NULL,
  model text NOT NULL,
  prompt_version text NOT NULL,
  status text NOT NULL,
  input_tokens integer NOT NULL DEFAULT 0,
  output_tokens integer NOT NULL DEFAULT 0,
  latency_ms integer,
  entity_type text,
  entity_id uuid,
  request_redacted jsonb NOT NULL,
  response jsonb,
  error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_ai_interactions PRIMARY KEY (id),
  CONSTRAINT fk_ai_interactions_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT ck_ai_interactions_feature CHECK (feature IN ('triage')),
  CONSTRAINT ck_ai_interactions_status CHECK (status IN ('ok', 'error', 'invalid')),
  CONSTRAINT ck_ai_interactions_tokens_non_negative CHECK (input_tokens >= 0 AND output_tokens >= 0),
  CONSTRAINT ck_ai_interactions_ok_has_response CHECK (status <> 'ok' OR response IS NOT NULL),
  CONSTRAINT ck_ai_interactions_failure_has_error CHECK (status = 'ok' OR error IS NOT NULL)
);
CREATE INDEX ix_ai_interactions_organization_id_feature_created_at
  ON ai_interactions (organization_id, feature, created_at);
CREATE TRIGGER trg_ai_interactions_append_only BEFORE UPDATE OR DELETE ON ai_interactions
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

CREATE TABLE ticket_triages (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  ticket_id uuid NOT NULL,
  source text NOT NULL,
  category text NOT NULL,
  urgency text NOT NULL,
  suggested_priority text NOT NULL,
  summary text NOT NULL,
  confidence numeric(3,2) NOT NULL,
  symptoms jsonb NOT NULL DEFAULT '[]',
  safety_terms jsonb NOT NULL DEFAULT '[]',
  needs_review boolean NOT NULL,
  model text,
  prompt_version text NOT NULL,
  fallback_reason text,
  interaction_id uuid,
  created_by uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_ticket_triages PRIMARY KEY (id),
  CONSTRAINT fk_ticket_triages_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_ticket_triages_ticket_id_service_tickets FOREIGN KEY (ticket_id)
    REFERENCES service_tickets (id) ON DELETE RESTRICT,
  CONSTRAINT fk_ticket_triages_interaction_id_ai_interactions FOREIGN KEY (interaction_id)
    REFERENCES ai_interactions (id) ON DELETE RESTRICT,
  CONSTRAINT fk_ticket_triages_created_by_users FOREIGN KEY (created_by)
    REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT ck_ticket_triages_source CHECK (source IN ('rules', 'llm')),
  CONSTRAINT ck_ticket_triages_category CHECK (category IN (
    'not_working', 'safety', 'leak', 'performance', 'noise', 'damage', 'installation_issue',
    'maintenance_request', 'other')),
  -- the suggested priority always follows from the urgency
  CONSTRAINT ck_ticket_triages_urgency_priority CHECK (
    (urgency, suggested_priority) IN
      (('critical', 'p1'), ('high', 'p2'), ('medium', 'p3'), ('low', 'p4'))),
  CONSTRAINT ck_ticket_triages_confidence CHECK (confidence BETWEEN 0 AND 1),
  CONSTRAINT ck_ticket_triages_summary_length CHECK (char_length(summary) BETWEEN 1 AND 600),
  CONSTRAINT ck_ticket_triages_json_arrays CHECK (
    jsonb_typeof(symptoms) = 'array' AND jsonb_typeof(safety_terms) = 'array'),
  -- hazard words always mean a critical safety suggestion
  CONSTRAINT ck_ticket_triages_safety_rule CHECK (
    jsonb_array_length(safety_terms) = 0 OR (category = 'safety' AND urgency = 'critical')),
  -- an AI suggestion names its model and points at the logged call
  CONSTRAINT ck_ticket_triages_llm_traceable CHECK (
    source <> 'llm' OR (model IS NOT NULL AND interaction_id IS NOT NULL))
);
CREATE INDEX ix_ticket_triages_ticket_id_created_at ON ticket_triages (ticket_id, created_at);
CREATE TRIGGER trg_ticket_triages_append_only BEFORE UPDATE OR DELETE ON ticket_triages
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

ALTER TABLE ticket_events DROP CONSTRAINT ck_ticket_events_event_type;
ALTER TABLE ticket_events ADD CONSTRAINT ck_ticket_events_event_type CHECK (event_type IN (
  'created', 'status_change', 'assignment', 'comment', 'internal_note', 'part_used',
  'priority_change', 'charge_change', 'visit_booked', 'category_change', 'triage_applied'));
"""

DOWNGRADE_SQL = r"""
ALTER TABLE ticket_events DISABLE TRIGGER trg_ticket_events_append_only;
DELETE FROM ticket_events WHERE event_type IN ('category_change', 'triage_applied');
ALTER TABLE ticket_events ENABLE TRIGGER trg_ticket_events_append_only;
ALTER TABLE ticket_events DROP CONSTRAINT ck_ticket_events_event_type;
ALTER TABLE ticket_events ADD CONSTRAINT ck_ticket_events_event_type CHECK (event_type IN (
  'created', 'status_change', 'assignment', 'comment', 'internal_note', 'part_used',
  'priority_change', 'charge_change', 'visit_booked'));

DROP TABLE IF EXISTS ticket_triages, ai_interactions CASCADE;
"""


def upgrade() -> None:
    for statement in split_sql(UPGRADE_SQL):
        op.execute(statement)


def downgrade() -> None:
    for statement in split_sql(DOWNGRADE_SQL):
        op.execute(statement)
