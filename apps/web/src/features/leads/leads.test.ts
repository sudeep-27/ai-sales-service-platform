import { describe, expect, it } from "vitest";

import { fromDateInputValue } from "@/lib/format";

import { toCreateBody, toLead, toListParams, type ApiLeadDetail } from "./api";
import { DEFAULT_LEAD_QUERY, LEAD_TRANSITIONS, isOverdue } from "./types";
import { hasActiveFilters, parseLeadQuery, serializeLeadQuery } from "./url-state";
import {
  EMPTY_LEAD_FORM,
  normalizeIndianMobile,
  validateActivity,
  validateLeadForm,
  validateStatusChange,
} from "./validation";

const TODAY = "2026-10-14";
const NOW = new Date("2026-10-14T06:30:00Z");

function apiLead(patch: Partial<ApiLeadDetail> = {}): ApiLeadDetail {
  return {
    id: "0192f7a0-0000-7000-8000-0000000000aa",
    lead_number: "LD-2026-00001",
    customer_id: "0192f7a0-0000-7000-8000-0000000000bb",
    customer_name: "Ravi Gowda",
    phone: "+919845012345",
    email: null,
    city: "Mysuru",
    category_slug: "solar",
    category_name: "Solar",
    source: "referral",
    status: "contacted",
    lost_reason: null,
    assigned_to: null,
    assigned_to_name: null,
    estimated_value: "185000.00",
    next_follow_up_at: "2026-10-13T04:30:00Z",
    requirements_complete: true,
    notes: null,
    created_at: "2026-10-01T04:30:00Z",
    last_activity_at: "2026-10-10T04:30:00Z",
    last_contact_at: null,
    closed_at: null,
    converted_order_id: null,
    score: 25,
    band: "cold",
    version: 3,
    score_reasons: [
      { label: "Referred by an existing customer", points: 15 },
      { label: "Requirements captured completely", points: 10 },
    ],
    score_rules_version: "lead-score-v1",
    activities: [
      {
        id: "a1",
        type: "call",
        summary: "Called",
        outcome: null,
        occurred_at: "2026-10-10T04:30:00Z",
        actor_name: null,
      },
    ],
    quotations: [
      {
        id: "q1",
        quotation_number: "QT-2026-00001",
        status: "sent",
        grand_total: "196840.00",
        created_at: "2026-10-11T04:30:00Z",
      },
    ],
    converted_order_number: null,
    ...patch,
  };
}

describe("API mapping", () => {
  it("maps a lead detail onto the UI type", () => {
    const lead = toLead(apiLead());
    expect(lead.leadNumber).toBe("LD-2026-00001");
    expect(lead.category).toBe("solar");
    expect(lead.score).toEqual({
      score: 25,
      band: "cold",
      reasons: [
        { label: "Referred by an existing customer", points: 15 },
        { label: "Requirements captured completely", points: 10 },
      ],
      rulesVersion: "lead-score-v1",
    });
    expect(lead.activities[0]?.actorName).toBe("System");
    expect(lead.quotations[0]?.number).toBe("QT-2026-00001");
    expect(isOverdue(lead, NOW)).toBe(true);
  });

  it("maps list items without detail-only data", () => {
    const {
      score_reasons,
      activities,
      quotations,
      converted_order_number,
      score_rules_version,
      ...item
    } = apiLead();
    void [score_reasons, activities, quotations, converted_order_number, score_rules_version];
    const lead = toLead(item);
    expect(lead.activities).toEqual([]);
    expect(lead.score.reasons).toEqual([]);
    expect(lead.score.rulesVersion).toBeNull();
  });

  it("builds list parameters with API names", () => {
    const params = toListParams({
      ...DEFAULT_LEAD_QUERY,
      q: " Ravi ",
      owner: "me",
      category: "solar",
      overdueOnly: true,
      sortKey: "nextFollowUpAt",
      sortDir: "asc",
    });
    expect(params.toString()).toBe(
      "status=open&sort=next_follow_up_at&dir=asc&page=1&page_size=10&q=Ravi&category=solar&owner=me&overdue=true",
    );
  });

  it("builds the create body from a validated form", () => {
    const form = validateLeadForm(
      {
        ...EMPTY_LEAD_FORM,
        customerName: "Test Customer",
        phone: "9845012345",
        city: "Hassan",
        category: "cctv",
        nextFollowUpDate: "2026-10-20",
      },
      TODAY,
      fromDateInputValue,
    );
    if (!form.ok) throw new Error("fixture invalid");
    expect(toCreateBody(form.value)).toEqual({
      customer_name: "Test Customer",
      phone: "+919845012345",
      email: null,
      city: "Hassan",
      category_slug: "cctv",
      source: "phone",
      estimated_value: null,
      next_follow_up_at: "2026-10-20T04:30:00.000Z",
      assigned_to: null,
      requirements_complete: false,
      notes: null,
    });
  });
});

describe("validation", () => {
  it("normalises Indian mobile numbers", () => {
    expect(normalizeIndianMobile("98450 12345")).toBe("+919845012345");
    expect(normalizeIndianMobile("+91-98450-12345")).toBe("+919845012345");
    expect(normalizeIndianMobile("09845012345")).toBe("+919845012345");
    expect(normalizeIndianMobile("5845012345")).toBeNull();
  });

  it("reports every missing required field", () => {
    const result = validateLeadForm(EMPTY_LEAD_FORM, TODAY, fromDateInputValue);
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(Object.keys(result.errors).sort()).toEqual([
        "category",
        "city",
        "customerName",
        "nextFollowUpDate",
        "phone",
      ]);
    }
  });

  it("returns clean values for a valid form", () => {
    const result = validateLeadForm(
      {
        ...EMPTY_LEAD_FORM,
        customerName: " Ravi Gowda ",
        phone: "9845012345",
        city: "Mysuru",
        category: "solar",
        estimatedValue: "1,85,000",
        nextFollowUpDate: "2026-10-20",
      },
      TODAY,
      fromDateInputValue,
    );
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.value.customerName).toBe("Ravi Gowda");
      expect(result.value.estimatedValue).toBe("185000");
      expect(result.value.email).toBeNull();
    }
  });

  it("follows the same status rules as the API", () => {
    const blank = { lostReason: "", nextFollowUpDate: "", note: "" };
    const lost = validateStatusChange(
      { ...blank, status: "lost" },
      "contacted",
      TODAY,
      fromDateInputValue,
    );
    expect(lost.ok).toBe(false);
    const openWithoutDate = validateStatusChange(
      { ...blank, status: "qualified" },
      "contacted",
      TODAY,
      fromDateInputValue,
    );
    expect(openWithoutDate.ok).toBe(false);
    const won = validateStatusChange(
      { ...blank, status: "won" },
      "quoted",
      TODAY,
      fromDateInputValue,
    );
    expect(won.ok).toBe(false); // only an accepted quotation wins a lead
    const jump = validateStatusChange(
      { ...blank, status: "quoted", nextFollowUpDate: "2026-10-20" },
      "new",
      TODAY,
      fromDateInputValue,
    );
    expect(jump.ok).toBe(false);
    const reopen = validateStatusChange(
      { ...blank, status: "contacted", nextFollowUpDate: "2026-10-20" },
      "lost",
      TODAY,
      fromDateInputValue,
    );
    expect(reopen.ok).toBe(true);
    expect(LEAD_TRANSITIONS.won).toEqual([]);
  });

  it("requires a meaningful activity summary", () => {
    expect(
      validateActivity(
        { type: "call", summary: "hi", outcome: "", nextFollowUpDate: "" },
        TODAY,
        fromDateInputValue,
      ).ok,
    ).toBe(false);
    expect(
      validateActivity(
        { type: "call", summary: "Called the customer", outcome: "", nextFollowUpDate: "" },
        TODAY,
        fromDateInputValue,
      ).ok,
    ).toBe(true);
  });
});

describe("url state", () => {
  it("round-trips non-default filters and ignores junk", () => {
    const query = {
      ...DEFAULT_LEAD_QUERY,
      q: "Mysuru",
      status: "won" as const,
      category: "solar",
      owner: "me",
      overdueOnly: true,
      page: 3,
    };
    expect(parseLeadQuery(new URLSearchParams(serializeLeadQuery(query)))).toEqual(query);
    expect(serializeLeadQuery(DEFAULT_LEAD_QUERY)).toBe("");
    expect(
      parseLeadQuery(
        new URLSearchParams("status=bogus&sort=evil&page=-4&owner=../x&category=Bad Slug"),
      ),
    ).toEqual(DEFAULT_LEAD_QUERY);
    expect(hasActiveFilters(DEFAULT_LEAD_QUERY)).toBe(false);
  });
});
