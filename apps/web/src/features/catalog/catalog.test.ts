import { describe, expect, it } from "vitest";

import type { ProductDetail, SpecField } from "@/lib/api/types";

import {
  EMPTY_PRODUCT_FORM,
  fromProduct,
  normaliseFieldPath,
  slugify,
  specValues,
  toCreatePayload,
  toUpdatePayload,
  validateProductForm,
  type ProductFormValues,
} from "./product-form-model";
import {
  DEFAULT_PRODUCT_QUERY,
  hasActiveProductFilters,
  parseProductQuery,
  serializeProductQuery,
  toApiParams,
} from "./query";
import { keyFromLabel, toSchema, validateSchema, type SpecDraft } from "./schema-model";

const CATEGORY = "0192f7a0-0000-7000-8000-000000000001";
const SCHEMA: SpecField[] = [
  {
    key: "capacity_kw",
    label: "Capacity",
    type: "number",
    unit: "kW",
    options: null,
    required: true,
    filterable: true,
  },
  {
    key: "phase",
    label: "Phase",
    type: "select",
    unit: null,
    options: ["Single", "Three"],
    required: false,
    filterable: true,
  },
  {
    key: "hybrid",
    label: "Hybrid",
    type: "boolean",
    unit: null,
    options: null,
    required: false,
    filterable: true,
  },
];

describe("product list query", () => {
  it("round-trips filters through the URL, dropping defaults", () => {
    const query = {
      ...DEFAULT_PRODUCT_QUERY,
      q: " panel ",
      categoryId: CATEGORY,
      minPrice: "1000",
      inStock: "yes" as const,
      sort: "-price" as const,
      page: 3,
      specs: { "spec.capacity_kw.min": "3", "spec.phase": "Three" },
    };
    const qs = serializeProductQuery(query);
    expect(qs).toBe(
      `q=panel&category_id=${CATEGORY}&min_price=1000&in_stock=true&spec.capacity_kw.min=3&spec.phase=Three&sort=-price&page=3`,
    );
    const parsed = parseProductQuery(new URLSearchParams(qs));
    expect(parsed).toEqual({ ...query, q: "panel" });
  });

  it("ignores invalid or unsafe values", () => {
    const parsed = parseProductQuery(
      new URLSearchParams(
        "category_id=not-a-uuid&min_price=-5&sort=evil&status=x&page=-2&spec.capacity_kw.min=3&spec.Bad=1",
      ),
    );
    expect(parsed.categoryId).toBeNull();
    expect(parsed.minPrice).toBe("");
    expect(parsed.sort).toBe("name");
    expect(parsed.status).toBe("published");
    expect(parsed.page).toBe(1);
    expect(parsed.specs).toEqual({}); // spec filters need a category
    expect(hasActiveProductFilters(parsed)).toBe(false);
  });

  it("always sends explicit paging to the API", () => {
    const params = toApiParams(DEFAULT_PRODUCT_QUERY);
    expect(params.toString()).toBe("status=published&sort=name&page=1&page_size=20");
  });
});

describe("product form", () => {
  const valid: ProductFormValues = {
    ...EMPTY_PRODUCT_FORM,
    categoryId: CATEGORY,
    sku: "SOL-KIT-3KW",
    name: "3 kW kit",
    slug: "3-kw-kit",
    price: "185000",
    specs: { capacity_kw: "3", phase: "Single", hybrid: "false" },
  };

  it("accepts a complete product", () => {
    expect(validateProductForm(valid, SCHEMA, "create")).toEqual({});
  });

  it("reports each invalid field with the API's field name", () => {
    const errors = validateProductForm(
      {
        ...valid,
        sku: "bad sku",
        slug: "Bad Slug",
        price: "12.345",
        taxRate: "120",
        warrantyMonths: "-1",
        specs: { capacity_kw: "three", phase: "Two" },
        images: [{ url: "http://insecure.example/a.jpg", altText: " " }],
      },
      SCHEMA,
      "create",
    );
    expect(Object.keys(errors).sort()).toEqual([
      "current_price",
      "images.0.alt_text",
      "images.0.url",
      "sku",
      "slug",
      "specifications.capacity_kw",
      "specifications.phase",
      "tax_rate",
      "warranty_months",
    ]);
  });

  it("needs both or neither of the maintenance interval and task", () => {
    expect(
      validateProductForm(
        { ...valid, maintenanceMonths: "6", maintenanceTask: "Filter check" },
        SCHEMA,
        "create",
      ),
    ).toEqual({});
    expect(
      Object.keys(validateProductForm({ ...valid, maintenanceMonths: "6" }, SCHEMA, "create")),
    ).toEqual(["maintenance_task"]);
    expect(
      Object.keys(
        validateProductForm({ ...valid, maintenanceTask: "Filter check" }, SCHEMA, "create"),
      ),
    ).toEqual(["maintenance_interval_months"]);
    expect(
      Object.keys(
        validateProductForm(
          { ...valid, maintenanceMonths: "0", maintenanceTask: "x y z" },
          SCHEMA,
          "create",
        ),
      ),
    ).toEqual(["maintenance_interval_months"]);
    const payload = toCreatePayload(
      { ...valid, maintenanceMonths: "6", maintenanceTask: " Filter check " },
      SCHEMA,
    );
    expect([payload.maintenance_interval_months, payload.maintenance_task]).toEqual([
      6,
      "Filter check",
    ]);
    expect(toCreatePayload(valid, SCHEMA).maintenance_interval_months).toBeNull();
  });

  it("requires required attributes", () => {
    const errors = validateProductForm({ ...valid, specs: {} }, SCHEMA, "create");
    expect(errors["specifications.capacity_kw"]).toBe("Capacity is required.");
  });

  it("converts attribute inputs to typed values", () => {
    expect(
      specValues(SCHEMA, { capacity_kw: "5.5", phase: " Three ", hybrid: "true", extra: "x" }),
    ).toEqual({
      capacity_kw: 5.5,
      phase: "Three",
      hybrid: true,
    });
  });

  it("builds a create payload with money as strings", () => {
    const payload = toCreatePayload(valid, SCHEMA);
    expect(payload.current_price).toBe("185000");
    expect(payload.specifications).toEqual({ capacity_kw: 3, phase: "Single", hybrid: false });
    expect(payload.brand).toBeNull();
  });

  it("sends only changed fields on update, with the version", () => {
    const product = {
      ...productStub(),
      specifications: { capacity_kw: 3 },
    };
    const original = fromProduct(product);
    const changed = { ...original, name: "Renamed", lowStockThreshold: "4" };
    expect(toUpdatePayload(changed, SCHEMA, original, 7)).toEqual({
      version: 7,
      name: "Renamed",
      low_stock_threshold: 4,
    });
    const moved = { ...original, categoryId: "0192f7a0-0000-7000-8000-000000000002" };
    expect(Object.keys(toUpdatePayload(moved, SCHEMA, original, 7)).sort()).toEqual([
      "category_id",
      "specifications",
      "version",
    ]);
  });

  it("makes slugs and normalises API field paths", () => {
    expect(slugify("  Café 3 kW — On-grid!  ")).toBe("cafe-3-kw-on-grid");
    expect(normaliseFieldPath("images[2].url")).toBe("images.2.url");
  });
});

describe("category attributes", () => {
  const draft = (patch: Partial<SpecDraft>): SpecDraft => ({
    key: "capacity",
    label: "Capacity",
    type: "number",
    unit: "kW",
    options: "",
    required: false,
    filterable: true,
    ...patch,
  });

  it("validates keys and options; hidden units are ignored", () => {
    const errors = validateSchema([
      draft({}),
      draft({ label: "Again" }),
      draft({ key: "9bad", label: "Bad" }),
      draft({ key: "lens", label: "Lens", type: "select", options: " , " }),
      draft({ key: "colour", label: "Colour", type: "text", unit: "cm" }),
    ]);
    expect(Object.keys(errors).sort()).toEqual(["1.key", "2.key", "3.options"]);
  });

  it("converts drafts to the API shape", () => {
    expect(toSchema([draft({ type: "select", options: "A, B ,", unit: "kW" })])).toEqual([
      {
        key: "capacity",
        label: "Capacity",
        type: "select",
        unit: null,
        options: ["A", "B"],
        required: false,
        filterable: true,
      },
    ]);
    expect(toSchema([draft({ type: "text", unit: "cm" })])[0]?.unit).toBeNull();
    expect(keyFromLabel("Max input TDS (ppm)")).toBe("max_input_tds_ppm");
    expect(keyFromLabel("3-phase")).toBe("a_3_phase");
  });
});

function productStub(): ProductDetail {
  return {
    id: "0192f7a0-0000-7000-8000-0000000000aa",
    category_id: CATEGORY,
    sku: "SOL-KIT-3KW",
    name: "3 kW kit",
    slug: "3-kw-kit",
    brand: null,
    model: null,
    description: null,
    specifications: {},
    unit_of_measure: "unit",
    current_price: "185000.00",
    tax_rate: "12.00",
    warranty_months: 60,
    installation_required: true,
    installation_notes: null,
    installation_charge: "8000.00",
    low_stock_threshold: 2,
    maintenance_interval_months: 6,
    maintenance_task: "Panel cleaning",
    is_stocked: true,
    is_published: true,
    archived_at: null,
    version: 7,
    created_at: "2026-10-15T00:00:00Z",
    updated_at: "2026-10-15T00:00:00Z",
    category: {
      id: CATEGORY,
      name: "Solar",
      slug: "solar",
      description: null,
      spec_schema: SCHEMA,
      is_active: true,
      sort_order: 0,
      product_count: 1,
    },
    images: [],
    in_stock: true,
    stock: null,
  };
}
