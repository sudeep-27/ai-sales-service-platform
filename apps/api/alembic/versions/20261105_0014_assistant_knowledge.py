"""Sales assistant and knowledge base: approved documents with full-text chunks,
conversations, messages, confirmable actions, the `assistant:use` and `knowledge:manage`
permissions, the `assistant` lead source and the assistant's AI-call statuses.

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-05 09:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

from app.core.sql_script import split_sql

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = r"""
INSERT INTO permissions (code, description) VALUES
  ('assistant:use', 'Use the product and service assistant'),
  ('knowledge:manage', 'See knowledge documents and withdraw or approve them');
INSERT INTO role_permissions (role_id, permission_code)
SELECT r.id, 'assistant:use'
  FROM roles r
 WHERE r.is_system AND r.name IN ('admin', 'sales_executive', 'technician', 'customer')
ON CONFLICT DO NOTHING;
INSERT INTO role_permissions (role_id, permission_code)
SELECT r.id, 'knowledge:manage'
  FROM roles r
 WHERE r.is_system AND r.name = 'admin'
ON CONFLICT DO NOTHING;

ALTER TABLE leads DROP CONSTRAINT ck_leads_source;
ALTER TABLE leads ADD CONSTRAINT ck_leads_source CHECK (
  source IN ('website', 'recommendation', 'assistant', 'phone', 'walk_in', 'referral', 'other'));

ALTER TABLE ai_interactions DROP CONSTRAINT ck_ai_interactions_feature;
ALTER TABLE ai_interactions ADD CONSTRAINT ck_ai_interactions_feature
  CHECK (feature IN ('triage', 'assistant'));
ALTER TABLE ai_interactions DROP CONSTRAINT ck_ai_interactions_status;
ALTER TABLE ai_interactions ADD CONSTRAINT ck_ai_interactions_status CHECK (
  status IN ('ok', 'error', 'invalid', 'blocked', 'unsafe', 'no_answer', 'timeout'));

CREATE TABLE knowledge_documents (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  slug text NOT NULL,
  title text NOT NULL,
  doc_type text NOT NULL,
  category text NOT NULL,
  audience text NOT NULL,
  version text NOT NULL,
  status text NOT NULL,
  approved_by text,
  approved_on date,
  content_hash text NOT NULL,
  source_path text,
  chunk_count integer NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_knowledge_documents PRIMARY KEY (id),
  CONSTRAINT fk_knowledge_documents_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT uq_knowledge_documents_organization_id_slug UNIQUE (organization_id, slug),
  CONSTRAINT ck_knowledge_documents_doc_type CHECK (doc_type IN
    ('warranty', 'installation', 'maintenance', 'troubleshooting', 'safety', 'policy',
     'product_guide')),
  CONSTRAINT ck_knowledge_documents_category CHECK (
    category IN ('general', 'solar', 'cctv', 'purifier')),
  CONSTRAINT ck_knowledge_documents_audience CHECK (
    audience IN ('customer', 'staff', 'technician')),
  CONSTRAINT ck_knowledge_documents_status CHECK (status IN ('approved', 'draft', 'withdrawn')),
  CONSTRAINT ck_knowledge_documents_approval CHECK (
    status <> 'approved' OR (approved_by IS NOT NULL AND approved_on IS NOT NULL)),
  CONSTRAINT ck_knowledge_documents_slug CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  CONSTRAINT ck_knowledge_documents_chunk_count CHECK (chunk_count >= 0)
);

CREATE TABLE knowledge_chunks (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  document_id uuid NOT NULL,
  position integer NOT NULL,
  heading text NOT NULL,
  audience text NOT NULL,
  content text NOT NULL,
  word_count integer NOT NULL,
  search tsvector GENERATED ALWAYS AS (
    setweight(to_tsvector('english', coalesce(heading, '')), 'A') ||
    setweight(to_tsvector('english', content), 'B')) STORED,
  CONSTRAINT pk_knowledge_chunks PRIMARY KEY (id),
  CONSTRAINT fk_knowledge_chunks_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_knowledge_chunks_document_id_knowledge_documents FOREIGN KEY (document_id)
    REFERENCES knowledge_documents (id) ON DELETE CASCADE,
  CONSTRAINT uq_knowledge_chunks_document_id_position UNIQUE (document_id, position),
  CONSTRAINT ck_knowledge_chunks_audience CHECK (audience IN ('customer', 'staff', 'technician')),
  CONSTRAINT ck_knowledge_chunks_position CHECK (position >= 1),
  CONSTRAINT ck_knowledge_chunks_content CHECK (char_length(content) > 0)
);
CREATE INDEX ix_knowledge_chunks_search ON knowledge_chunks USING gin (search);
CREATE INDEX ix_knowledge_chunks_organization_id ON knowledge_chunks (organization_id);

CREATE TABLE assistant_conversations (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  user_id uuid NOT NULL,
  title text NOT NULL,
  message_count integer NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_assistant_conversations PRIMARY KEY (id),
  CONSTRAINT fk_assistant_conversations_organization_id_organizations
    FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_assistant_conversations_user_id_users FOREIGN KEY (user_id)
    REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT ck_assistant_conversations_title CHECK (char_length(title) BETWEEN 1 AND 120),
  CONSTRAINT ck_assistant_conversations_message_count CHECK (message_count >= 0)
);
CREATE INDEX ix_assistant_conversations_user_id_updated_at
  ON assistant_conversations (user_id, updated_at);

CREATE TABLE assistant_actions (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  user_id uuid NOT NULL,
  kind text NOT NULL,
  payload jsonb NOT NULL,
  summary text NOT NULL,
  status text NOT NULL DEFAULT 'pending',
  result jsonb,
  expires_at timestamptz NOT NULL,
  decided_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_assistant_actions PRIMARY KEY (id),
  CONSTRAINT fk_assistant_actions_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_assistant_actions_conversation_id_assistant_conversations
    FOREIGN KEY (conversation_id) REFERENCES assistant_conversations (id) ON DELETE CASCADE,
  CONSTRAINT fk_assistant_actions_user_id_users FOREIGN KEY (user_id)
    REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT ck_assistant_actions_kind CHECK (kind IN ('quote_request')),
  CONSTRAINT ck_assistant_actions_status CHECK (status IN ('pending', 'confirmed', 'cancelled')),
  CONSTRAINT ck_assistant_actions_decided CHECK ((status = 'pending') = (decided_at IS NULL)),
  CONSTRAINT ck_assistant_actions_confirmed_result CHECK (
    status <> 'confirmed' OR result IS NOT NULL)
);
CREATE INDEX ix_assistant_actions_conversation_id ON assistant_actions (conversation_id);

CREATE TABLE assistant_messages (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  role text NOT NULL,
  content text NOT NULL,
  mode text,
  notice text,
  products jsonb NOT NULL DEFAULT '[]',
  sources jsonb NOT NULL DEFAULT '[]',
  follow_ups jsonb NOT NULL DEFAULT '[]',
  links jsonb NOT NULL DEFAULT '[]',
  tools jsonb NOT NULL DEFAULT '[]',
  action_id uuid,
  interaction_id uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_assistant_messages PRIMARY KEY (id),
  CONSTRAINT fk_assistant_messages_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_assistant_messages_conversation_id_assistant_conversations
    FOREIGN KEY (conversation_id) REFERENCES assistant_conversations (id) ON DELETE CASCADE,
  CONSTRAINT fk_assistant_messages_action_id_assistant_actions FOREIGN KEY (action_id)
    REFERENCES assistant_actions (id) ON DELETE SET NULL,
  CONSTRAINT fk_assistant_messages_interaction_id_ai_interactions FOREIGN KEY (interaction_id)
    REFERENCES ai_interactions (id) ON DELETE RESTRICT,
  CONSTRAINT ck_assistant_messages_role CHECK (role IN ('user', 'assistant')),
  CONSTRAINT ck_assistant_messages_mode CHECK (
    mode IN ('ai', 'search', 'safety', 'fallback', 'blocked')),
  CONSTRAINT ck_assistant_messages_mode_role CHECK ((role = 'user') = (mode IS NULL)),
  CONSTRAINT ck_assistant_messages_content CHECK (char_length(content) BETWEEN 1 AND 4000)
);
CREATE INDEX ix_assistant_messages_conversation_id_created_at
  ON assistant_messages (conversation_id, created_at);
-- messages are a record of what was said: never edited (deleted only with their conversation;
-- action_id is left out so the ON DELETE SET NULL of a deleted action still works)
CREATE TRIGGER trg_assistant_messages_no_update
  BEFORE UPDATE OF organization_id, conversation_id, role, content, mode, notice, products,
    sources, follow_ups, links, tools, interaction_id, created_at
  ON assistant_messages
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
"""

DOWNGRADE_SQL = r"""
DROP TABLE IF EXISTS assistant_messages;
DROP TABLE IF EXISTS assistant_actions;
DROP TABLE IF EXISTS assistant_conversations;
DROP TABLE IF EXISTS knowledge_chunks;
DROP TABLE IF EXISTS knowledge_documents;

ALTER TABLE ai_interactions DISABLE TRIGGER trg_ai_interactions_append_only;
DELETE FROM ai_interactions WHERE feature = 'assistant';
ALTER TABLE ai_interactions ENABLE TRIGGER trg_ai_interactions_append_only;
ALTER TABLE ai_interactions DROP CONSTRAINT ck_ai_interactions_status;
ALTER TABLE ai_interactions ADD CONSTRAINT ck_ai_interactions_status
  CHECK (status IN ('ok', 'error', 'invalid'));
ALTER TABLE ai_interactions DROP CONSTRAINT ck_ai_interactions_feature;
ALTER TABLE ai_interactions ADD CONSTRAINT ck_ai_interactions_feature
  CHECK (feature IN ('triage'));

UPDATE leads SET source = 'other' WHERE source = 'assistant';
ALTER TABLE leads DROP CONSTRAINT ck_leads_source;
ALTER TABLE leads ADD CONSTRAINT ck_leads_source CHECK (
  source IN ('website', 'recommendation', 'phone', 'walk_in', 'referral', 'other'));

DELETE FROM role_permissions WHERE permission_code IN ('assistant:use', 'knowledge:manage');
DELETE FROM permissions WHERE code IN ('assistant:use', 'knowledge:manage');
"""


def upgrade() -> None:
    for statement in split_sql(UPGRADE_SQL):
        op.execute(statement)


def downgrade() -> None:
    for statement in split_sql(DOWNGRADE_SQL):
        op.execute(statement)
