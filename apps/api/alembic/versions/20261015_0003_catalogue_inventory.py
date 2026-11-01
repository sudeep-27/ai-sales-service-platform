"""Catalogue and inventory workflows: category specification schemas, product
installation details and images, low-stock thresholds, in-app notifications.

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-15 00:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

from app.core.sql_script import split_sql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = r"""
-- Categories describe which specifications their products carry (validated by the API).
ALTER TABLE categories
  ADD COLUMN description text,
  ADD COLUMN spec_schema jsonb NOT NULL DEFAULT '[]'::jsonb,
  ADD CONSTRAINT ck_categories_spec_schema_is_array CHECK (jsonb_typeof(spec_schema) = 'array');

ALTER TABLE products
  ADD COLUMN installation_required boolean NOT NULL DEFAULT false,
  ADD COLUMN installation_notes text,
  ADD COLUMN installation_charge numeric(12,2) NOT NULL DEFAULT 0,
  ADD COLUMN low_stock_threshold integer NOT NULL DEFAULT 0,
  ADD CONSTRAINT ck_products_specifications_is_object CHECK (jsonb_typeof(specifications) = 'object'),
  ADD CONSTRAINT ck_products_installation_charge_non_negative CHECK (installation_charge >= 0),
  ADD CONSTRAINT ck_products_low_stock_threshold_non_negative CHECK (low_stock_threshold >= 0);

-- Fast "contains" search on product names and SKUs.
CREATE INDEX ix_products_name_trgm ON products USING gin (name gin_trgm_ops);
CREATE INDEX ix_products_sku_trgm ON products USING gin (sku gin_trgm_ops);
CREATE INDEX ix_products_specifications ON products USING gin (specifications jsonb_path_ops);

-- Images are referenced by https URL (object storage upload arrives with ADR-011).
CREATE TABLE product_images (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  product_id uuid NOT NULL,
  url text NOT NULL,
  alt_text text NOT NULL,
  sort_order integer NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_product_images PRIMARY KEY (id),
  CONSTRAINT fk_product_images_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_product_images_product_id_products FOREIGN KEY (product_id)
    REFERENCES products (id) ON DELETE CASCADE,
  CONSTRAINT ck_product_images_url_https CHECK (url ~ '^https://[^\s]+$' AND length(url) <= 2000),
  CONSTRAINT ck_product_images_alt_text_present CHECK (length(btrim(alt_text)) > 0)
);
CREATE INDEX ix_product_images_product_id ON product_images (product_id, sort_order);

-- In-app notifications (low-stock alerts now; tickets and follow-ups later).
CREATE TABLE notifications (
  id uuid NOT NULL,
  organization_id uuid NOT NULL,
  user_id uuid NOT NULL,
  kind text NOT NULL,
  title text NOT NULL,
  body text,
  link text,
  entity_type text,
  entity_id uuid,
  read_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT pk_notifications PRIMARY KEY (id),
  CONSTRAINT fk_notifications_organization_id_organizations FOREIGN KEY (organization_id)
    REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_notifications_user_id_users FOREIGN KEY (user_id)
    REFERENCES users (id) ON DELETE CASCADE,
  CONSTRAINT ck_notifications_kind CHECK (kind IN ('low_stock')),
  CONSTRAINT ck_notifications_link_relative CHECK (link IS NULL OR link ~ '^/[^/]')
);
CREATE INDEX ix_notifications_user_id_created_at ON notifications (user_id, created_at DESC);
CREATE INDEX ix_notifications_user_id_unread ON notifications (user_id) WHERE read_at IS NULL;
"""

DOWNGRADE_SQL = r"""
DROP TABLE IF EXISTS notifications;
DROP TABLE IF EXISTS product_images;
DROP INDEX IF EXISTS ix_products_specifications;
DROP INDEX IF EXISTS ix_products_sku_trgm;
DROP INDEX IF EXISTS ix_products_name_trgm;
ALTER TABLE products
  DROP CONSTRAINT IF EXISTS ck_products_low_stock_threshold_non_negative,
  DROP CONSTRAINT IF EXISTS ck_products_installation_charge_non_negative,
  DROP CONSTRAINT IF EXISTS ck_products_specifications_is_object,
  DROP COLUMN IF EXISTS low_stock_threshold,
  DROP COLUMN IF EXISTS installation_charge,
  DROP COLUMN IF EXISTS installation_notes,
  DROP COLUMN IF EXISTS installation_required;
ALTER TABLE categories
  DROP CONSTRAINT IF EXISTS ck_categories_spec_schema_is_array,
  DROP COLUMN IF EXISTS spec_schema,
  DROP COLUMN IF EXISTS description;
"""


def upgrade() -> None:
    for statement in split_sql(UPGRADE_SQL):
        op.execute(statement)


def downgrade() -> None:
    for statement in split_sql(DOWNGRADE_SQL):
        op.execute(statement)
