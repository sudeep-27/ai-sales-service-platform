-- Hostile-data checks for the core schema. Run against a freshly migrated database:
--   psql "$URL" -v ON_ERROR_STOP=1 -f tests/sql/constraints_check.sql
-- Each block asserts that the database itself rejects invalid data.
\set QUIET on
BEGIN;

CREATE FUNCTION pg_temp.expect_error(stmt text, label text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE stmt;
  RAISE EXCEPTION 'EXPECTED FAILURE DID NOT HAPPEN: %', label;
EXCEPTION
  WHEN raise_exception THEN RAISE;  -- our own "did not happen" error: propagate
  WHEN OTHERS THEN RAISE NOTICE 'ok  % (%)', label, SQLSTATE;
END;
$$;

INSERT INTO organizations (id, name, slug) VALUES ('00000000-0000-7000-8000-000000000001', 'Test Org', 'test-org');
INSERT INTO users (id, organization_id, email, full_name, password_hash)
  VALUES ('00000000-0000-7000-8000-0000000000a1', '00000000-0000-7000-8000-000000000001', 'Admin@Example.com', 'Admin User', 'x');
INSERT INTO categories (id, organization_id, name, slug)
  VALUES ('00000000-0000-7000-8000-0000000000c1', '00000000-0000-7000-8000-000000000001', 'Solar', 'solar');
INSERT INTO products (id, organization_id, category_id, sku, name, slug, current_price, tax_rate)
  VALUES ('00000000-0000-7000-8000-0000000000b1', '00000000-0000-7000-8000-000000000001',
          '00000000-0000-7000-8000-0000000000c1', 'SOL-1', 'Panel', 'panel', 10000.00, 12.00);
INSERT INTO stock_locations (id, organization_id, name)
  VALUES ('00000000-0000-7000-8000-0000000000d1', '00000000-0000-7000-8000-000000000001', 'Main');
INSERT INTO stock_levels (id, organization_id, product_id, location_id, on_hand, reserved)
  VALUES ('00000000-0000-7000-8000-0000000000e1', '00000000-0000-7000-8000-000000000001',
          '00000000-0000-7000-8000-0000000000b1', '00000000-0000-7000-8000-0000000000d1', 1, 0);
INSERT INTO customers (id, organization_id, full_name, phone)
  VALUES ('00000000-0000-7000-8000-0000000000f1', '00000000-0000-7000-8000-000000000001', 'Ravi Gowda', '+919845012345');

-- users
SELECT pg_temp.expect_error($$INSERT INTO users (id, organization_id, email, full_name, password_hash)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'admin@example.COM', 'Dup', 'x')$$,
  'duplicate email is case-insensitive (citext)');

-- stock
SELECT pg_temp.expect_error($$UPDATE stock_levels SET on_hand = -1$$, 'on_hand cannot go negative');
SELECT pg_temp.expect_error($$UPDATE stock_levels SET reserved = 2$$, 'reserved cannot exceed on_hand');
INSERT INTO stock_movements (id, organization_id, product_id, location_id, movement_type, quantity, on_hand_after, reserved_after)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000b1',
          '00000000-0000-7000-8000-0000000000d1', 'receipt', 1, 1, 0);
SELECT pg_temp.expect_error($$UPDATE stock_movements SET quantity = 99$$, 'stock ledger is append-only (update)');
SELECT pg_temp.expect_error($$DELETE FROM stock_movements$$, 'stock ledger is append-only (delete)');
SELECT pg_temp.expect_error($$INSERT INTO stock_movements (id, organization_id, product_id, location_id, movement_type, quantity, on_hand_after, reserved_after)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000b1',
          '00000000-0000-7000-8000-0000000000d1', 'receipt', 0, 1, 0)$$, 'zero-quantity movement rejected');

-- audit
INSERT INTO audit_logs (id, organization_id, actor_type, action, entity_type)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'system', 'test.event', 'test');
SELECT pg_temp.expect_error($$DELETE FROM audit_logs$$, 'audit log is append-only');

-- products & prices
SELECT pg_temp.expect_error($$UPDATE products SET current_price = -5$$, 'negative price rejected');
SELECT pg_temp.expect_error($$UPDATE products SET tax_rate = 120$$, 'tax rate above 100 rejected');

-- customers
SELECT pg_temp.expect_error($$INSERT INTO customers (id, organization_id, full_name, phone)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'Dup', '+919845012345')$$, 'duplicate customer phone');
SELECT pg_temp.expect_error($$INSERT INTO customers (id, organization_id, full_name)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'No Contact')$$, 'customer needs phone or email');
SELECT pg_temp.expect_error($$INSERT INTO customers (id, organization_id, full_name, phone)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'Bad', '98450')$$, 'phone must be E.164');

-- leads
SELECT pg_temp.expect_error($$INSERT INTO leads (id, organization_id, customer_id, source, status)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000f1', 'phone', 'new')$$,
  'open lead needs a follow-up date');
SELECT pg_temp.expect_error($$INSERT INTO leads (id, organization_id, customer_id, source, status)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000f1', 'phone', 'lost')$$,
  'lost lead needs a reason');

-- quotations: frozen once sent
INSERT INTO quotations (id, organization_id, quotation_number, customer_id, valid_until, subtotal, discount_total, tax_total, grand_total)
  VALUES ('00000000-0000-7000-8000-000000000101', '00000000-0000-7000-8000-000000000001', 'QT-2026-00001',
          '00000000-0000-7000-8000-0000000000f1', current_date + 30, 10000.00, 0, 1200.00, 11200.00);
SELECT pg_temp.expect_error($$UPDATE quotations SET grand_total = 999 WHERE id = '00000000-0000-7000-8000-000000000101'$$,
  'totals must stay consistent');
INSERT INTO quotation_items (id, quotation_id, line_no, product_id, sku_snapshot, description_snapshot, quantity, unit_price, tax_rate, tax_amount, line_total)
  VALUES ('00000000-0000-7000-8000-000000000201', '00000000-0000-7000-8000-000000000101', 1, '00000000-0000-7000-8000-0000000000b1',
          'SOL-1', 'Panel', 1, 10000.00, 12.00, 1200.00, 11200.00);
UPDATE quotations SET status = 'sent', sent_at = now() WHERE id = '00000000-0000-7000-8000-000000000101';
SELECT pg_temp.expect_error($$UPDATE quotations SET subtotal = 1, grand_total = 1201 WHERE id = '00000000-0000-7000-8000-000000000101'$$,
  'sent quotation prices are frozen');
SELECT pg_temp.expect_error($$UPDATE quotation_items SET unit_price = 1 WHERE id = '00000000-0000-7000-8000-000000000201'$$,
  'sent quotation lines are frozen');
SELECT pg_temp.expect_error($$DELETE FROM quotations WHERE id = '00000000-0000-7000-8000-000000000101'$$,
  'sent quotation cannot be deleted');
-- status-only changes on a sent quotation are allowed
UPDATE quotations SET status = 'converted', decided_at = now() WHERE id = '00000000-0000-7000-8000-000000000101';

-- orders: exactly one per quotation; paid amount bounded; generated balance
INSERT INTO orders (id, organization_id, order_number, quotation_id, customer_id, subtotal, discount_total, tax_total, grand_total)
  VALUES ('00000000-0000-7000-8000-000000000301', '00000000-0000-7000-8000-000000000001', 'SO-2026-00001',
          '00000000-0000-7000-8000-000000000101', '00000000-0000-7000-8000-0000000000f1', 10000.00, 0, 1200.00, 11200.00);
SELECT pg_temp.expect_error($$INSERT INTO orders (id, organization_id, order_number, quotation_id, customer_id, subtotal, discount_total, tax_total, grand_total)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'SO-2026-00002',
          '00000000-0000-7000-8000-000000000101', '00000000-0000-7000-8000-0000000000f1', 10000.00, 0, 1200.00, 11200.00)$$,
  'second order for the same quotation rejected');
SELECT pg_temp.expect_error($$UPDATE orders SET amount_paid = 11200.01$$, 'overpayment rejected');
SELECT pg_temp.expect_error($$UPDATE orders SET status = 'cancelled'$$, 'cancellation needs a reason');
UPDATE orders SET amount_paid = 5000.00;
DO $$ BEGIN
  IF (SELECT balance_due FROM orders) <> 6200.00 THEN RAISE EXCEPTION 'balance_due wrong'; END IF;
  RAISE NOTICE 'ok  balance_due is generated (6200.00)';
END $$;

-- payments
SELECT pg_temp.expect_error($$INSERT INTO payments (id, organization_id, payment_number, order_id, amount, method, received_at)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'PY-1', '00000000-0000-7000-8000-000000000301', 0, 'cash', now())$$,
  'zero payment rejected');
INSERT INTO payments (id, organization_id, payment_number, order_id, amount, method, received_at, idempotency_key)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'PY-2', '00000000-0000-7000-8000-000000000301', 100, 'upi', now(), 'key-1');
SELECT pg_temp.expect_error($$INSERT INTO payments (id, organization_id, payment_number, order_id, amount, method, received_at, idempotency_key)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'PY-3', '00000000-0000-7000-8000-000000000301', 100, 'upi', now(), 'key-1')$$,
  'duplicate idempotency key rejected');

-- payments are fixed records; amount_paid always equals recorded payments (migration 0006)
UPDATE orders SET amount_paid = 100.00 WHERE id = '00000000-0000-7000-8000-000000000301';
SET CONSTRAINTS ALL IMMEDIATE;
SELECT pg_temp.expect_error($$UPDATE orders SET amount_paid = 200.00 WHERE id = '00000000-0000-7000-8000-000000000301'$$,
  'amount_paid must equal the recorded payments');
SELECT pg_temp.expect_error($$INSERT INTO payments (id, organization_id, payment_number, order_id, amount, method, received_at)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'PY-4', '00000000-0000-7000-8000-000000000301', 50, 'cash', now())$$,
  'a payment without updating the order is rejected');
SELECT pg_temp.expect_error($$DELETE FROM payments$$, 'payments are never deleted');
SELECT pg_temp.expect_error($$UPDATE payments SET amount = 1 WHERE payment_number = 'PY-2'$$, 'payment amount is fixed');
SELECT pg_temp.expect_error($$UPDATE payments SET method = 'cash' WHERE payment_number = 'PY-2'$$, 'payment method is fixed');
SELECT pg_temp.expect_error($$UPDATE payments SET status = 'voided', voided_at = now() WHERE payment_number = 'PY-2'$$,
  'a void needs a reason');
SELECT pg_temp.expect_error($$UPDATE orders SET status = 'cancelled', cancel_reason = 'x', cancelled_at = now()
  WHERE id = '00000000-0000-7000-8000-000000000301'$$, 'an order with payments cannot be cancelled');

-- recommendation runs and items (migration 0009)
INSERT INTO recommendation_runs (id, organization_id, category_id, category_slug, customer_id, inputs, derived,
    engine_version, ruleset_version, eligible_count)
  VALUES ('00000000-0000-7000-8000-000000000901', '00000000-0000-7000-8000-000000000001',
          '00000000-0000-7000-8000-0000000000c1', 'solar', '00000000-0000-7000-8000-0000000000f1',
          '{"monthly_units_kwh": 300}', '[]', 'rec-engine-1', 'rec-rules-test', 1);
SELECT pg_temp.expect_error($$INSERT INTO recommendation_runs (id, organization_id, category_id, category_slug, inputs, derived,
    engine_version, ruleset_version, eligible_count)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000c1',
          'services', '{}', '[]', 'e', 'r', 0)$$, 'only supported categories get runs');
SELECT pg_temp.expect_error($$INSERT INTO recommendation_runs (id, organization_id, category_id, category_slug, inputs, derived,
    engine_version, ruleset_version, eligible_count)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000c1',
          'solar', '[]', '[]', 'e', 'r', 0)$$, 'answers are a JSON object');
SELECT pg_temp.expect_error($$UPDATE recommendation_runs SET quote_requested_at = now()$$,
  'a quote request always has a lead');
SELECT pg_temp.expect_error($$UPDATE recommendation_runs SET inputs = '{"monthly_units_kwh": 900}'$$,
  'a run keeps its answers');
SELECT pg_temp.expect_error($$UPDATE recommendation_runs SET customer_id = NULL$$, 'a run keeps its customer');
SELECT pg_temp.expect_error($$DELETE FROM recommendation_runs$$, 'runs are never deleted');
INSERT INTO recommendation_items (id, run_id, product_id, sku_snapshot, name_snapshot, price_at_run, is_excluded,
    rank, total_score, headline, score_breakdown)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000901', '00000000-0000-7000-8000-0000000000b1',
          'SOL-1', 'Panel', 10000, false, 1, 0.9, 'Fits well.', '[{"key": "capacity"}]');
SELECT pg_temp.expect_error($$INSERT INTO recommendation_items (id, run_id, product_id, sku_snapshot, name_snapshot, price_at_run,
    is_excluded, rank, total_score, headline, score_breakdown)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000901', '00000000-0000-7000-8000-0000000000b1',
          'SOL-1', 'Panel', 10000, false, 2, 0.8, 'Again.', '[{"key": "capacity"}]')$$,
  'a product appears once per run');
SELECT pg_temp.expect_error($$INSERT INTO recommendation_items (id, run_id, product_id, sku_snapshot, name_snapshot, price_at_run, is_excluded)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000901', '00000000-0000-7000-8000-0000000000b1',
          'SOL-1', 'Panel', 10000, true)$$, 'an excluded product says why');
SELECT pg_temp.expect_error($$INSERT INTO recommendation_items (id, run_id, product_id, sku_snapshot, name_snapshot, price_at_run,
    is_excluded, rank, total_score, headline, score_breakdown)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000901', gen_random_uuid(),
          'X', 'X', 10000, false, 2, 1.5, 'Too good.', '[{"key": "capacity"}]')$$, 'scores are between 0 and 1');
SELECT pg_temp.expect_error($$UPDATE recommendation_items SET rank = 3$$, 'recommendation items are append-only');
-- recommender v2 (migration 0012)
SELECT pg_temp.expect_error($$UPDATE recommendation_runs SET scoring_weights = '{"capacity": 1}'$$,
  'a run keeps the weights it used');
SELECT pg_temp.expect_error($$UPDATE recommendation_runs SET config_source = 'organisation'$$,
  'a run keeps where its weights came from');
SELECT pg_temp.expect_error($$INSERT INTO recommendation_runs (id, organization_id, category_id, category_slug, inputs, derived,
  engine_version, ruleset_version, eligible_count, config_source)
  SELECT gen_random_uuid(), organization_id, category_id, 'solar', '{}', '[]', 'e', 'r', 0, 'magic'
  FROM recommendation_runs LIMIT 1$$, 'config source is default or organisation');
SELECT pg_temp.expect_error($$INSERT INTO recommendation_runs (id, organization_id, category_id, category_slug, inputs, derived,
  engine_version, ruleset_version, eligible_count, scoring_weights)
  SELECT gen_random_uuid(), organization_id, category_id, 'solar', '{}', '[]', 'e', 'r', 0, '[]'
  FROM recommendation_runs LIMIT 1$$, 'scoring weights are an object');
INSERT INTO recommendation_runs (id, organization_id, category_id, category_slug, inputs, derived,
  engine_version, ruleset_version, eligible_count, scoring_weights, config_source)
  VALUES ('00000000-0000-7000-8000-000000000902', '00000000-0000-7000-8000-000000000001',
          '00000000-0000-7000-8000-0000000000c1', 'solar', '{}', '[]', 'rec-engine-2', 'r', 0,
          '{"capacity": 1}', 'organisation');
SELECT pg_temp.expect_error($$INSERT INTO recommendation_items (id, run_id, product_id, sku_snapshot, name_snapshot, price_at_run,
    is_excluded, exclusion_reasons, availability)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000902', '00000000-0000-7000-8000-0000000000b1',
          'SOL-1', 'Panel', 10000, true, '["r"]', 'maybe')$$, 'availability is one of the known states');
SELECT pg_temp.expect_error($$INSERT INTO recommendation_items (id, run_id, product_id, sku_snapshot, name_snapshot, price_at_run,
    is_excluded, exclusion_reasons, installation_charge)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000902', '00000000-0000-7000-8000-0000000000b1',
          'SOL-1', 'Panel', 10000, true, '["r"]', -5)$$, 'installation charge cannot be negative');
INSERT INTO recommendation_items (id, run_id, product_id, sku_snapshot, name_snapshot, price_at_run,
    is_excluded, exclusion_reasons, installation_charge, availability, available_units, attributes)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000902', '00000000-0000-7000-8000-0000000000b1',
          'SOL-1', 'Panel', 10000, true, '["Out of stock right now"]', 500, 'out_of_stock', 0,
          '[{"key": "capacity_kw", "label": "Capacity", "value": "3 kW"}]');
SET CONSTRAINTS ALL DEFERRED;
UPDATE payments SET status = 'voided', void_reason = 'Cheque bounced', voided_at = now() WHERE payment_number = 'PY-2';
UPDATE orders SET amount_paid = 0 WHERE id = '00000000-0000-7000-8000-000000000301';
SET CONSTRAINTS ALL IMMEDIATE;
SELECT pg_temp.expect_error($$UPDATE payments SET status = 'recorded', void_reason = NULL, voided_at = NULL
  WHERE payment_number = 'PY-2'$$, 'a voided payment cannot be restored');
SELECT pg_temp.expect_error($$UPDATE orders SET status = 'cancelled', cancel_reason = 'x'
  WHERE id = '00000000-0000-7000-8000-000000000301'$$, 'a cancellation records when it happened');
UPDATE orders SET status = 'cancelled', cancel_reason = 'Customer withdrew', cancelled_at = now()
  WHERE id = '00000000-0000-7000-8000-000000000301';
SET CONSTRAINTS ALL DEFERRED;

-- catalogue workflow columns (migration 0003)
SELECT pg_temp.expect_error($$UPDATE categories SET spec_schema = '{}'$$, 'category spec schema must be a JSON array');
SELECT pg_temp.expect_error($$UPDATE products SET specifications = '[]'$$, 'product specifications must be a JSON object');
SELECT pg_temp.expect_error($$UPDATE products SET low_stock_threshold = -1$$, 'negative low-stock threshold rejected');
SELECT pg_temp.expect_error($$UPDATE products SET installation_charge = -1$$, 'negative installation charge rejected');
SELECT pg_temp.expect_error($$INSERT INTO product_images (id, organization_id, product_id, url, alt_text)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000b1',
          'http://insecure.example/a.png', 'Panel')$$, 'non-https image URL rejected');
SELECT pg_temp.expect_error($$INSERT INTO product_images (id, organization_id, product_id, url, alt_text)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000b1',
          'https://cdn.example/a.png', '   ')$$, 'image needs alt text');
SELECT pg_temp.expect_error($$INSERT INTO notifications (id, organization_id, user_id, kind, title, link)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000a1',
          'low_stock', 'x', 'https://evil.example')$$, 'notification links must be relative (no open redirect)');

-- CRM leads (migration 0004)
INSERT INTO leads (id, organization_id, customer_id, source, status, next_follow_up_at, lead_number, city)
  VALUES ('00000000-0000-7000-8000-0000000004a1', '00000000-0000-7000-8000-000000000001',
          '00000000-0000-7000-8000-0000000000f1', 'phone', 'new', now() + interval '1 day', 'LD-1', 'Mysuru');
SELECT pg_temp.expect_error($$INSERT INTO leads (id, organization_id, customer_id, source, status, next_follow_up_at, lead_number, city)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000f1',
          'phone', 'new', now(), 'LD-1', 'Mysuru')$$, 'duplicate lead number rejected');
SELECT pg_temp.expect_error($$UPDATE leads SET status = 'won', closed_at = now(), next_follow_up_at = NULL$$,
  'a lead can only be won through an order');
SELECT pg_temp.expect_error($$UPDATE leads SET status = 'lost', lost_reason = 'Budget', next_follow_up_at = NULL$$,
  'closed leads need closed_at');
SELECT pg_temp.expect_error($$UPDATE leads SET closed_at = now()$$, 'open leads cannot have closed_at');
SELECT pg_temp.expect_error($$UPDATE leads SET next_follow_up_at = NULL$$, 'open leads need a follow-up date');
INSERT INTO lead_activities (id, lead_id, type, summary)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-0000000004a1', 'call', 'Called the customer');
SELECT pg_temp.expect_error($$UPDATE lead_activities SET summary = 'rewritten'$$, 'lead history cannot be edited');
SELECT pg_temp.expect_error($$INSERT INTO lead_activities (id, lead_id, type, summary)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-0000000004a1', 'call', '   ')$$, 'empty activity rejected');

-- quotation revisions and status consistency (migration 0005)
INSERT INTO quotations (id, organization_id, quotation_number, customer_id, valid_until)
  VALUES ('00000000-0000-7000-8000-000000000102', '00000000-0000-7000-8000-000000000001', 'QT-2026-00002',
          '00000000-0000-7000-8000-0000000000f1', current_date + 30);
SELECT pg_temp.expect_error($$INSERT INTO quotations (id, organization_id, quotation_number, revision, parent_quotation_id, customer_id, valid_until)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'QT-2026-00002', 2,
          '00000000-0000-7000-8000-000000000102', '00000000-0000-7000-8000-0000000000f1', current_date + 30)$$,
  'only one revision of a number can be in preparation');
SELECT pg_temp.expect_error($$INSERT INTO quotations (id, organization_id, quotation_number, revision, customer_id, valid_until)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'QT-2026-00009', 2,
          '00000000-0000-7000-8000-0000000000f1', current_date + 30)$$, 'a revision must point at its parent');
SELECT pg_temp.expect_error($$INSERT INTO quotations (id, organization_id, quotation_number, parent_quotation_id, customer_id, valid_until)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'QT-2026-00009',
          '00000000-0000-7000-8000-000000000102', '00000000-0000-7000-8000-0000000000f1', current_date + 30)$$,
  'revision 1 cannot have a parent');
SELECT pg_temp.expect_error($$UPDATE quotations SET status = 'sent' WHERE id = '00000000-0000-7000-8000-000000000102'$$,
  'a sent quotation records when it was sent');
SELECT pg_temp.expect_error($$UPDATE quotations SET status = 'approved' WHERE id = '00000000-0000-7000-8000-000000000102'$$,
  'an approved quotation records when it was approved');
UPDATE quotations SET status = 'sent', sent_at = now() WHERE id = '00000000-0000-7000-8000-000000000102';
SELECT pg_temp.expect_error($$UPDATE quotations SET valid_until = current_date + 90 WHERE id = '00000000-0000-7000-8000-000000000102'$$,
  'validity date is frozen once sent');
SELECT pg_temp.expect_error($$UPDATE quotations SET status = 'rejected', decided_at = now() WHERE id = '00000000-0000-7000-8000-000000000102'$$,
  'a rejection needs a reason');
INSERT INTO quotations (id, organization_id, quotation_number, revision, parent_quotation_id, customer_id, valid_until)
  VALUES ('00000000-0000-7000-8000-000000000103', '00000000-0000-7000-8000-000000000001', 'QT-2026-00002', 2,
          '00000000-0000-7000-8000-000000000102', '00000000-0000-7000-8000-0000000000f1', current_date + 30);
SELECT pg_temp.expect_error($$UPDATE quotations SET status = 'sent', sent_at = now() WHERE id = '00000000-0000-7000-8000-000000000103'$$,
  'only one revision of a number can be in front of the customer');
UPDATE quotations SET status = 'superseded' WHERE id = '00000000-0000-7000-8000-000000000102';
UPDATE quotations SET status = 'sent', sent_at = now() WHERE id = '00000000-0000-7000-8000-000000000103';
SELECT pg_temp.expect_error($$INSERT INTO notifications (id, organization_id, user_id, kind, title, link)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000a1',
          'bogus', 'x', '/app')$$, 'unknown notification kind rejected');
INSERT INTO notifications (id, organization_id, user_id, kind, title, link)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000a1',
          'quotation_sent', 'Quotation sent', '/app/quotations/x');

-- installation visits, crew double-booking, assets and warranties (migration 0007)
SET CONSTRAINTS ALL IMMEDIATE;
INSERT INTO users (id, organization_id, email, full_name, password_hash)
  VALUES ('00000000-0000-7000-8000-0000000000a2', '00000000-0000-7000-8000-000000000001', 'tech@example.com', 'Tech One', 'x');
SELECT pg_temp.expect_error($$UPDATE products SET maintenance_interval_months = 6$$,
  'a maintenance interval needs a task');
UPDATE products SET maintenance_interval_months = 6, maintenance_task = 'Panel cleaning';
SELECT pg_temp.expect_error($$INSERT INTO appointments (id, organization_id, appointment_number, type, customer_id, scheduled_start, scheduled_end, site_address)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'JB-0', 'installation',
          '00000000-0000-7000-8000-0000000000f1', '2030-01-01 10:00+05:30', '2030-01-01 12:00+05:30', '12 MG Road, Mysuru')$$,
  'an installation visit belongs to an order');
SELECT pg_temp.expect_error($$INSERT INTO appointments (id, organization_id, appointment_number, type, order_id, customer_id, scheduled_start, scheduled_end, site_address)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'JB-0', 'installation', '00000000-0000-7000-8000-000000000301',
          '00000000-0000-7000-8000-0000000000f1', '2030-01-01 12:00+05:30', '2030-01-01 10:00+05:30', '12 MG Road, Mysuru')$$,
  'a visit ends after it starts');
SELECT pg_temp.expect_error($$INSERT INTO appointments (id, organization_id, appointment_number, type, order_id, customer_id, scheduled_start, scheduled_end, site_address)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'JB-0', 'installation', '00000000-0000-7000-8000-000000000301',
          '00000000-0000-7000-8000-0000000000f1', '2030-01-01 06:00+05:30', '2030-01-01 20:00+05:30', '12 MG Road, Mysuru')$$,
  'a visit lasts at most 12 hours');
INSERT INTO appointments (id, organization_id, appointment_number, type, order_id, customer_id, scheduled_start, scheduled_end, site_address)
  VALUES ('00000000-0000-7000-8000-000000000701', '00000000-0000-7000-8000-000000000001', 'JB-1', 'installation',
          '00000000-0000-7000-8000-000000000301', '00000000-0000-7000-8000-0000000000f1',
          '2030-01-01 10:00+05:30', '2030-01-01 13:00+05:30', '12 MG Road, Mysuru');
SELECT pg_temp.expect_error($$INSERT INTO appointments (id, organization_id, appointment_number, type, order_id, customer_id, scheduled_start, scheduled_end, site_address)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'JB-2', 'installation', '00000000-0000-7000-8000-000000000301',
          '00000000-0000-7000-8000-0000000000f1', '2030-02-01 10:00+05:30', '2030-02-01 13:00+05:30', '12 MG Road, Mysuru')$$,
  'only one open installation visit per order');
INSERT INTO appointments (id, organization_id, appointment_number, type, customer_id, scheduled_start, scheduled_end, site_address)
  VALUES ('00000000-0000-7000-8000-000000000702', '00000000-0000-7000-8000-000000000001', 'JB-3', 'site_survey',
          '00000000-0000-7000-8000-0000000000f1', '2030-01-01 12:00+05:30', '2030-01-01 14:00+05:30', '5 Temple Road, Mysuru');
INSERT INTO appointment_technicians (appointment_id, technician_id, organization_id, scheduled_window)
  VALUES ('00000000-0000-7000-8000-000000000701', '00000000-0000-7000-8000-0000000000a2',
          '00000000-0000-7000-8000-000000000001', 'empty');
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM appointment_technicians
                  WHERE appointment_id = '00000000-0000-7000-8000-000000000701' AND is_active
                    AND scheduled_window = tstzrange('2030-01-01 10:00+05:30', '2030-01-01 13:00+05:30', '[)')) THEN
    RAISE EXCEPTION 'crew window was not copied from the visit';
  END IF;
  RAISE NOTICE 'ok  crew window is copied from the visit, never taken from the client';
END;
$$;
SELECT pg_temp.expect_error($$INSERT INTO appointment_technicians (appointment_id, technician_id, organization_id, scheduled_window)
  VALUES ('00000000-0000-7000-8000-000000000702', '00000000-0000-7000-8000-0000000000a2',
          '00000000-0000-7000-8000-000000000001', 'empty')$$, 'a technician cannot be on two overlapping visits');
UPDATE appointments SET scheduled_start = '2030-01-01 14:00+05:30', scheduled_end = '2030-01-01 16:00+05:30'
  WHERE id = '00000000-0000-7000-8000-000000000702';
INSERT INTO appointment_technicians (appointment_id, technician_id, organization_id, scheduled_window)
  VALUES ('00000000-0000-7000-8000-000000000702', '00000000-0000-7000-8000-0000000000a2',
          '00000000-0000-7000-8000-000000000001', 'empty');
SELECT pg_temp.expect_error($$UPDATE appointments SET scheduled_end = '2030-01-01 15:00+05:30', scheduled_start = '2030-01-01 12:30+05:30'
  WHERE id = '00000000-0000-7000-8000-000000000701'$$, 'rescheduling into a clash is rejected too');
UPDATE appointments SET status = 'cancelled', cancelled_at = now(), cancel_reason = 'Customer away'
  WHERE id = '00000000-0000-7000-8000-000000000702';
UPDATE appointments SET scheduled_end = '2030-01-01 15:00+05:30' WHERE id = '00000000-0000-7000-8000-000000000701';
SELECT pg_temp.expect_error($$UPDATE appointments SET site_address = 'Somewhere else 1' WHERE id = '00000000-0000-7000-8000-000000000702'$$,
  'a cancelled visit is a fixed record');
SELECT pg_temp.expect_error($$UPDATE appointments SET status = 'in_progress' WHERE id = '00000000-0000-7000-8000-000000000701'$$,
  'a started visit records when it started');
SELECT pg_temp.expect_error($$UPDATE appointments SET status = 'completed', started_at = now() WHERE id = '00000000-0000-7000-8000-000000000701'$$,
  'a completed visit records when it was completed');
SELECT pg_temp.expect_error($$UPDATE appointments SET order_id = NULL, type = 'service' WHERE id = '00000000-0000-7000-8000-000000000701'$$,
  'a visit keeps its type and order');
SELECT pg_temp.expect_error($$DELETE FROM appointments WHERE id = '00000000-0000-7000-8000-000000000701'$$,
  'visits are never deleted');
UPDATE appointments SET status = 'completed', started_at = now(), completed_at = now()
  WHERE id = '00000000-0000-7000-8000-000000000701';
SELECT pg_temp.expect_error($$UPDATE appointments SET completion_notes = 'edited later' WHERE id = '00000000-0000-7000-8000-000000000701'$$,
  'a completed visit is a fixed record');
INSERT INTO installed_assets (id, organization_id, customer_id, product_id, order_id, appointment_id, quantity, site_address, installed_on)
  VALUES ('00000000-0000-7000-8000-000000000711', '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000f1',
          '00000000-0000-7000-8000-0000000000b1', '00000000-0000-7000-8000-000000000301',
          '00000000-0000-7000-8000-000000000701', 1, '12 MG Road, Mysuru', current_date);
INSERT INTO asset_serials (id, organization_id, asset_id, product_id, serial_number)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000711',
          '00000000-0000-7000-8000-0000000000b1', 'INV-2030-0001');
SELECT pg_temp.expect_error($$INSERT INTO asset_serials (id, organization_id, asset_id, product_id, serial_number)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000711',
          '00000000-0000-7000-8000-0000000000b1', 'INV-2030-0002')$$, 'no more serial numbers than units');
SELECT pg_temp.expect_error($$INSERT INTO asset_serials (id, organization_id, asset_id, product_id, serial_number)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000711',
          '00000000-0000-7000-8000-0000000000b1', 'inv 1')$$, 'serial numbers are normalised (upper case, no spaces)');
INSERT INTO installed_assets (id, organization_id, customer_id, product_id, quantity, site_address, installed_on)
  VALUES ('00000000-0000-7000-8000-000000000712', '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000f1',
          '00000000-0000-7000-8000-0000000000b1', 2, '12 MG Road, Mysuru', current_date);
SELECT pg_temp.expect_error($$INSERT INTO asset_serials (id, organization_id, asset_id, product_id, serial_number)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000712',
          '00000000-0000-7000-8000-0000000000b1', 'INV-2030-0001')$$, 'a serial number is registered only once per product');
INSERT INTO warranties (id, organization_id, asset_id, type, starts_on, ends_on)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000711',
          'manufacturer', current_date, current_date + 365);
SELECT pg_temp.expect_error($$INSERT INTO warranties (id, organization_id, asset_id, type, starts_on, ends_on)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000711',
          'manufacturer', current_date, current_date + 30)$$, 'one manufacturer warranty per product');
SELECT pg_temp.expect_error($$INSERT INTO warranties (id, organization_id, asset_id, type, starts_on, ends_on)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000712',
          'installer', current_date, current_date - 1)$$, 'a warranty cannot end before it starts');
SELECT pg_temp.expect_error($$UPDATE warranties SET ends_on = ends_on + 3650$$, 'warranties cannot be extended by editing');
INSERT INTO maintenance_schedules (id, organization_id, asset_id, task, due_on)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000711',
          'Panel cleaning', current_date + 180);
SELECT pg_temp.expect_error($$INSERT INTO maintenance_schedules (id, organization_id, asset_id, task, due_on)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000711',
          'Panel cleaning', current_date + 360)$$, 'one open maintenance task per product');
SELECT pg_temp.expect_error($$UPDATE maintenance_schedules SET status = 'scheduled'$$,
  'a scheduled maintenance task points at its visit');

-- service tickets, timeline, parts and visit targets (migration 0008)
SELECT pg_temp.expect_error($$UPDATE maintenance_schedules SET status = 'skipped', closed_on = current_date$$,
  'a skipped maintenance task needs a reason');
SELECT pg_temp.expect_error($$UPDATE maintenance_schedules SET status = 'done'$$,
  'a finished maintenance task records when');
INSERT INTO service_tickets (id, organization_id, ticket_number, customer_id, asset_id, channel, category,
    subject, description, priority, warranty_status, sla_due_at)
  VALUES ('00000000-0000-7000-8000-000000000801', '00000000-0000-7000-8000-000000000001', 'TK-1',
          '00000000-0000-7000-8000-0000000000f1', '00000000-0000-7000-8000-000000000711', 'portal',
          'not_working', 'Inverter shows error', 'The inverter display shows E02 since morning.',
          'p2', 'in_warranty', now() + interval '1 day');
SELECT pg_temp.expect_error($$INSERT INTO service_tickets (id, organization_id, ticket_number, customer_id, channel, category,
    subject, description, priority, warranty_status, sla_due_at)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'TK-1', '00000000-0000-7000-8000-0000000000f1',
          'portal', 'other', 'Another one', 'Duplicate number test.', 'p3', 'unknown', now() + interval '1 day')$$,
  'ticket numbers are unique');
SELECT pg_temp.expect_error($$UPDATE service_tickets SET status = 'assigned'$$, 'an assigned ticket has an assignee');
SELECT pg_temp.expect_error($$UPDATE service_tickets SET status = 'resolved', assigned_to = '00000000-0000-7000-8000-0000000000a2'$$,
  'a resolved ticket records when and how');
SELECT pg_temp.expect_error($$UPDATE service_tickets SET charge_amount = 500$$, 'only chargeable tickets carry a charge');
SELECT pg_temp.expect_error($$UPDATE service_tickets SET sla_due_at = created_at - interval '1 hour'$$,
  'the SLA deadline is after the ticket was raised');
SELECT pg_temp.expect_error($$UPDATE service_tickets SET warranty_status = 'out_of_warranty'$$,
  'the warranty check at creation is fixed');
SELECT pg_temp.expect_error($$UPDATE service_tickets SET description = 'Rewritten complaint text'$$,
  'the customer''s description cannot be rewritten');
SELECT pg_temp.expect_error($$DELETE FROM service_tickets$$, 'tickets are never deleted');
UPDATE service_tickets SET status = 'closed', closed_at = now(), resolution_notes = 'Duplicate of an earlier call'
  WHERE id = '00000000-0000-7000-8000-000000000801';
SELECT pg_temp.expect_error($$UPDATE service_tickets SET priority = 'p1'$$, 'a closed ticket cannot change');
INSERT INTO ticket_events (id, ticket_id, event_type, body)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000801', 'comment', 'Customer called again');
SELECT pg_temp.expect_error($$UPDATE ticket_events SET body = 'edited'$$, 'the ticket timeline is append-only');
SELECT pg_temp.expect_error($$INSERT INTO ticket_events (id, ticket_id, event_type, body, is_internal)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000801', 'internal_note', 'secret', false)$$,
  'internal notes are always internal');
SELECT pg_temp.expect_error($$INSERT INTO ticket_events (id, ticket_id, event_type, body)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000801', 'comment', '   ')$$, 'empty comments rejected');
INSERT INTO stock_movements (id, organization_id, product_id, location_id, movement_type, quantity, on_hand_after, reserved_after, reference_type)
  VALUES ('00000000-0000-7000-8000-000000000811', '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-0000000000b1',
          '00000000-0000-7000-8000-0000000000d1', 'issue', -1, 0, 0, 'ticket');
INSERT INTO ticket_parts (id, organization_id, ticket_id, product_id, sku_snapshot, description_snapshot, quantity, unit_price, chargeable, stock_movement_id)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000801',
          '00000000-0000-7000-8000-0000000000b1', 'SOL-1', 'Panel', 1, 10000, false, '00000000-0000-7000-8000-000000000811');
SELECT pg_temp.expect_error($$INSERT INTO ticket_parts (id, organization_id, ticket_id, product_id, sku_snapshot, description_snapshot, quantity, unit_price, chargeable, stock_movement_id)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000801',
          '00000000-0000-7000-8000-0000000000b1', 'SOL-1', 'Panel', 1, 10000, false, '00000000-0000-7000-8000-000000000811')$$,
  'a stock movement backs exactly one part');
SELECT pg_temp.expect_error($$DELETE FROM ticket_parts$$, 'parts used are append-only');
SELECT pg_temp.expect_error($$INSERT INTO appointments (id, organization_id, appointment_number, type, customer_id, scheduled_start, scheduled_end, site_address)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'JB-9', 'service',
          '00000000-0000-7000-8000-0000000000f1', '2030-03-01 10:00+05:30', '2030-03-01 12:00+05:30', '12 MG Road, Mysuru')$$,
  'a service visit belongs to a ticket');
SELECT pg_temp.expect_error($$INSERT INTO appointments (id, organization_id, appointment_number, type, order_id, ticket_id, customer_id, scheduled_start, scheduled_end, site_address)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'JB-9', 'installation', '00000000-0000-7000-8000-000000000301',
          '00000000-0000-7000-8000-000000000801', '00000000-0000-7000-8000-0000000000f1',
          '2030-03-01 10:00+05:30', '2030-03-01 12:00+05:30', '12 MG Road, Mysuru')$$,
  'a visit serves exactly one kind of record');
INSERT INTO appointments (id, organization_id, appointment_number, type, ticket_id, customer_id, scheduled_start, scheduled_end, site_address)
  VALUES ('00000000-0000-7000-8000-000000000821', '00000000-0000-7000-8000-000000000001', 'JB-10', 'service',
          '00000000-0000-7000-8000-000000000801', '00000000-0000-7000-8000-0000000000f1',
          '2030-03-01 10:00+05:30', '2030-03-01 12:00+05:30', '12 MG Road, Mysuru');
SELECT pg_temp.expect_error($$INSERT INTO appointments (id, organization_id, appointment_number, type, ticket_id, customer_id, scheduled_start, scheduled_end, site_address)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'JB-11', 'service',
          '00000000-0000-7000-8000-000000000801', '00000000-0000-7000-8000-0000000000f1',
          '2030-03-02 10:00+05:30', '2030-03-02 12:00+05:30', '12 MG Road, Mysuru')$$,
  'only one open service visit per ticket');
SELECT pg_temp.expect_error($$UPDATE appointments SET ticket_id = NULL, type = 'site_survey' WHERE id = '00000000-0000-7000-8000-000000000821'$$,
  'a service visit keeps its ticket');
-- AI interactions and ticket triage (migration 0010)
INSERT INTO ai_interactions (id, organization_id, feature, provider, model, prompt_version, status, request_redacted, response)
  VALUES ('00000000-0000-7000-8000-000000000a01', '00000000-0000-7000-8000-000000000001', 'triage', 'fake',
          'fake-model', 'triage-v1', 'ok', '{"prompt": "<complaint>…</complaint>"}', '{"category": "leak"}');
SELECT pg_temp.expect_error($$INSERT INTO ai_interactions (id, organization_id, feature, provider, model, prompt_version, status, request_redacted)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'triage', 'fake', 'm', 'v', 'error', '{}')$$,
  'a failed AI call records the error');
SELECT pg_temp.expect_error($$UPDATE ai_interactions SET input_tokens = 0$$, 'the AI call log is append-only');
SELECT pg_temp.expect_error($$INSERT INTO ticket_triages (id, organization_id, ticket_id, source, category, urgency, suggested_priority,
    summary, confidence, needs_review, prompt_version)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000801',
          'rules', 'leak', 'high', 'p4', 'Leak', 0.7, false, 'r')$$, 'the priority follows from the urgency');
SELECT pg_temp.expect_error($$INSERT INTO ticket_triages (id, organization_id, ticket_id, source, category, urgency, suggested_priority,
    summary, confidence, needs_review, prompt_version, safety_terms)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000801',
          'rules', 'noise', 'low', 'p4', 'Smoke', 0.7, false, 'r', '["smoke"]')$$,
  'hazard words always mean a critical safety suggestion');
SELECT pg_temp.expect_error($$INSERT INTO ticket_triages (id, organization_id, ticket_id, source, category, urgency, suggested_priority,
    summary, confidence, needs_review, prompt_version)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000801',
          'llm', 'leak', 'high', 'p2', 'Leak', 0.7, false, 'triage-v1')$$,
  'an AI suggestion names its model and logged call');
INSERT INTO ticket_triages (id, organization_id, ticket_id, source, category, urgency, suggested_priority,
    summary, confidence, needs_review, model, prompt_version, interaction_id)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000801',
          'llm', 'leak', 'high', 'p2', 'Leak at the base.', 0.85, false, 'fake-model', 'triage-v1',
          '00000000-0000-7000-8000-000000000a01');
SELECT pg_temp.expect_error($$UPDATE ticket_triages SET category = 'noise'$$, 'triage suggestions are append-only');
SELECT pg_temp.expect_error($$INSERT INTO ticket_triages (id, organization_id, ticket_id, source, category, urgency, suggested_priority,
    summary, confidence, needs_review, prompt_version)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000801',
          'rules', 'leak', 'high', 'p2', 'Leak', 1.5, false, 'r')$$, 'confidence is between 0 and 1');
SET CONSTRAINTS ALL DEFERRED;

-- referential integrity
SELECT pg_temp.expect_error($$DELETE FROM products$$,'products referenced by quotes/stock cannot be deleted');
SELECT pg_temp.expect_error($$DELETE FROM customers$$, 'customers with quotations cannot be deleted');

-- quotation ↔ recommendation link (migration 0013)
SELECT pg_temp.expect_error($$UPDATE quotations SET recommendation_run_id = '00000000-0000-7000-8000-000000000902'$$,
  'a quotation keeps the recommendation it came from');
SELECT pg_temp.expect_error($$INSERT INTO quotations (id, organization_id, quotation_number, customer_id, valid_until, recommendation_run_id)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'QT-LINK-1', '00000000-0000-7000-8000-0000000000f1',
          current_date + 30, gen_random_uuid())$$, 'the recommendation must exist');

-- knowledge base and assistant (migration 0014)
SELECT pg_temp.expect_error($$INSERT INTO knowledge_documents (id, organization_id, slug, title, doc_type, category, audience,
    version, status, content_hash)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'unsigned', 'U', 'policy', 'general', 'customer',
          '1', 'approved', 'h')$$, 'an approved document names who approved it and when');
SELECT pg_temp.expect_error($$INSERT INTO knowledge_documents (id, organization_id, slug, title, doc_type, category, audience,
    version, status, content_hash)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', 'Bad Slug', 'U', 'policy', 'general', 'customer',
          '1', 'draft', 'h')$$, 'document slugs are lowercase words');
INSERT INTO knowledge_documents (id, organization_id, slug, title, doc_type, category, audience, version, status,
    approved_by, approved_on, content_hash)
  VALUES ('00000000-0000-7000-8000-000000000c01', '00000000-0000-7000-8000-000000000001', 'guide', 'Guide',
          'troubleshooting', 'solar', 'customer', '1', 'approved', 'Ops', current_date, 'h');
SELECT pg_temp.expect_error($$INSERT INTO knowledge_chunks (id, organization_id, document_id, position, heading, audience,
    content, word_count)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000c01', 1, 'H',
          'everyone', 'Text', 1)$$, 'chunk audiences are customer, staff or technician');
INSERT INTO assistant_conversations (id, organization_id, user_id, title)
  VALUES ('00000000-0000-7000-8000-000000000c11', '00000000-0000-7000-8000-000000000001',
          (SELECT id FROM users ORDER BY created_at LIMIT 1), 'Hello');
SELECT pg_temp.expect_error($$INSERT INTO assistant_messages (id, organization_id, conversation_id, role, content, mode)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000c11',
          'user', 'hi', 'ai')$$, 'only assistant messages have a mode');
SELECT pg_temp.expect_error($$INSERT INTO assistant_messages (id, organization_id, conversation_id, role, content)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000c11',
          'assistant', 'hi')$$, 'assistant messages say how they were produced');
INSERT INTO assistant_messages (id, organization_id, conversation_id, role, content)
  VALUES ('00000000-0000-7000-8000-000000000c21', '00000000-0000-7000-8000-000000000001',
          '00000000-0000-7000-8000-000000000c11', 'user', 'hi');
SELECT pg_temp.expect_error($$UPDATE assistant_messages SET content = 'edited'$$, 'messages are never edited');
SELECT pg_temp.expect_error($$INSERT INTO assistant_actions (id, organization_id, conversation_id, user_id, kind, payload,
    summary, status, expires_at)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000c11',
          (SELECT id FROM users ORDER BY created_at LIMIT 1), 'quote_request', '{}', 'S', 'confirmed', now())$$,
  'a decided action records when, and a confirmed one its result');
SELECT pg_temp.expect_error($$INSERT INTO assistant_actions (id, organization_id, conversation_id, user_id, kind, payload,
    summary, expires_at)
  VALUES (gen_random_uuid(), '00000000-0000-7000-8000-000000000001', '00000000-0000-7000-8000-000000000c11',
          (SELECT id FROM users ORDER BY created_at LIMIT 1), 'change_order', '{}', 'S', now())$$,
  'the assistant can only prepare quote requests');
INSERT INTO assistant_actions (id, organization_id, conversation_id, user_id, kind, payload, summary, expires_at)
  VALUES ('00000000-0000-7000-8000-000000000c31', '00000000-0000-7000-8000-000000000001',
          '00000000-0000-7000-8000-000000000c11', (SELECT id FROM users ORDER BY created_at LIMIT 1),
          'quote_request', '{}', 'S', now());
INSERT INTO assistant_messages (id, organization_id, conversation_id, role, content, mode, action_id)
  VALUES ('00000000-0000-7000-8000-000000000c22', '00000000-0000-7000-8000-000000000001',
          '00000000-0000-7000-8000-000000000c11', 'assistant', 'Please confirm.', 'ai',
          '00000000-0000-7000-8000-000000000c31');
-- deleting a conversation removes its messages and actions despite the no-edit rule
DELETE FROM assistant_conversations WHERE id = '00000000-0000-7000-8000-000000000c11';

ROLLBACK;
\echo 'ALL CONSTRAINT CHECKS PASSED'
