import { describe, expect, it } from "vitest";

import type { GuidancePassage, TicketEvent } from "./api";
import { sectionTitle, splitPassages } from "./guidance-model";
import {
  DEFAULT_TICKET_QUERY,
  describeEvent,
  hasActiveTicketFilters,
  parseTicketQuery,
  serializeTicketQuery,
  slaBadge,
  slaText,
  toTicketApiParams,
  toTicketInput,
  confidenceText,
  triageSourceLabel,
  validateTicket,
  viewsFor,
  type TicketFormValues,
} from "./query";

const now = new Date("2026-10-24T04:30:00Z");

function event(overrides: Partial<TicketEvent>): TicketEvent {
  return {
    id: "e1",
    event_type: "comment",
    from_value: null,
    to_value: null,
    body: null,
    is_internal: false,
    actor_name: "Tara Tech",
    by_customer: false,
    created_at: "2026-10-24T04:00:00Z",
    ...overrides,
  };
}

function form(overrides: Partial<TicketFormValues> = {}): TicketFormValues {
  return {
    customerId: "c1",
    assetId: "a1",
    category: "not_working",
    subject: "Inverter shows an error",
    description: "The display shows E02 since this morning.",
    priority: "",
    channel: "phone",
    ...overrides,
  };
}

describe("ticket list query", () => {
  it("round-trips through the URL and ignores junk", () => {
    const query = parseTicketQuery(new URLSearchParams("view=breaching&priority=p1&q=TK-1&page=2"));
    expect(query).toEqual({
      ...DEFAULT_TICKET_QUERY,
      view: "breaching",
      priority: "p1",
      q: "TK-1",
      page: 2,
    });
    expect(serializeTicketQuery(query)).toBe("view=breaching&priority=p1&q=TK-1&page=2");
    expect(parseTicketQuery(new URLSearchParams("view=mine&priority=p9&page=0"))).toEqual(
      DEFAULT_TICKET_QUERY,
    );
    expect(hasActiveTicketFilters(DEFAULT_TICKET_QUERY)).toBe(false);
  });

  it("turns each view into explicit API parameters", () => {
    const params = (view: (typeof DEFAULT_TICKET_QUERY)["view"]) =>
      Object.fromEntries(toTicketApiParams({ ...DEFAULT_TICKET_QUERY, view }));
    expect(params("open")).toMatchObject({ status: "open", sort: "sla_due_at", dir: "asc" });
    expect(params("unassigned")).toMatchObject({ status: "unassigned" });
    expect(params("breaching")).toMatchObject({ status: "open", breaching: "true" });
    expect(params("closed")).toMatchObject({ status: "closed", sort: "created_at", dir: "desc" });
    expect(params("open").breaching).toBeUndefined();
  });

  it("offers customers and technicians only the views that make sense for them", () => {
    expect(viewsFor("customer")).not.toContain("unassigned");
    expect(viewsFor("technician")).not.toContain("unassigned");
    expect(viewsFor("admin")).toContain("unassigned");
  });
});

describe("service level wording", () => {
  it("counts down and up in hours or days", () => {
    expect(slaText("2026-10-24T09:30:00Z", "on_track", now)).toBe("Due in 5 h");
    expect(slaText("2026-10-24T02:30:00Z", "breached", now)).toBe("Overdue by 2 h");
    expect(slaText("2026-10-28T04:30:00Z", "on_track", now)).toBe("Due in 4 days");
    expect(slaText("2026-10-24T04:40:00Z", "due_soon", now)).toBe("Due in under an hour");
    expect(slaText("2026-10-20T04:30:00Z", "met", now)).toBe("SLA met");
    expect(slaBadge("breached")).toBe("sla_breached");
  });
});

describe("timeline", () => {
  it("describes what happened in plain words", () => {
    expect(describeEvent(event({ event_type: "created" }))).toBe("Tara Tech raised the ticket");
    expect(describeEvent(event({ event_type: "assignment", to_value: "Tom Tech" }))).toBe(
      "Tara Tech assigned it to Tom Tech",
    );
    expect(
      describeEvent(
        event({ event_type: "status_change", from_value: "resolved", to_value: "assigned" }),
      ),
    ).toBe("Tara Tech reopened the ticket");
    expect(
      describeEvent(
        event({ event_type: "status_change", from_value: "assigned", to_value: "in_progress" }),
      ),
    ).toBe("Tara Tech changed the status to in progress");
    expect(describeEvent(event({ event_type: "priority_change", to_value: "p1" }))).toBe(
      "Tara Tech changed the priority to P1 · Urgent",
    );
    expect(
      describeEvent(
        event({ event_type: "visit_booked", to_value: "JB-2026-00003", actor_name: null }),
      ),
    ).toBe("System booked visit JB-2026-00003");
  });
});

describe("new ticket form", () => {
  it("needs a category, a title and a description, and a customer for staff", () => {
    expect(validateTicket(form(), true)).toEqual({});
    const errors = validateTicket(
      form({ customerId: "", category: "", subject: "Hi", description: "short" }),
      true,
    );
    expect(Object.keys(errors).sort()).toEqual([
      "category",
      "customerId",
      "description",
      "subject",
    ]);
    expect(validateTicket(form({ customerId: "" }), false)).toEqual({});
  });

  it("never sends priority or channel for customers", () => {
    expect(toTicketInput(form({ priority: "p1" }), false)).toEqual({
      asset_id: "a1",
      category: "not_working",
      subject: "Inverter shows an error",
      description: "The display shows E02 since this morning.",
    });
    expect(toTicketInput(form({ priority: "p1", assetId: "" }), true)).toMatchObject({
      customer_id: "c1",
      asset_id: null,
      priority: "p1",
      channel: "phone",
    });
    expect(toTicketInput(form(), true)).not.toHaveProperty("priority");
  });
});

describe("triage wording", () => {
  it("describes category changes and applied suggestions", () => {
    expect(
      describeEvent(
        event({ event_type: "category_change", to_value: "leak", actor_name: "Ada Admin" }),
      ),
    ).toBe("Ada Admin changed the problem type to leak");
    expect(
      describeEvent(
        event({ event_type: "triage_applied", to_value: "llm", actor_name: "Ada Admin" }),
      ),
    ).toBe("Ada Admin applied the AI suggestion");
    expect(
      describeEvent(event({ event_type: "triage_applied", to_value: "rules", actor_name: null })),
    ).toBe("System applied the rule-based suggestion");
  });

  it("names the source and the confidence honestly", () => {
    expect(triageSourceLabel({ source: "rules", model: null })).toBe("Rule-based suggestion");
    expect(triageSourceLabel({ source: "llm", model: "claude-haiku-5-5" })).toBe(
      "AI suggestion (claude-haiku-5-5)",
    );
    expect(confidenceText(0.82)).toBe("82% (high)");
    expect(confidenceText(0.6)).toBe("60% (medium)");
    expect(confidenceText(0.3)).toBe("30% (low)");
  });
});

describe("troubleshooting guidance", () => {
  const passage = (id: string, forTechnicians: boolean): GuidancePassage => ({
    source_id: id,
    title: "Rooftop solar care and troubleshooting",
    heading: `Rooftop solar care and troubleshooting > ${forTechnicians ? "Checks for technicians" : "Inverter errors"}`,
    version: "2026.11",
    content: "Text",
    for_technicians: forTechnicians,
  });

  it("keeps technician checks apart from general steps", () => {
    const { general, technical } = splitPassages([
      passage("a", false),
      passage("b", true),
      passage("c", false),
    ]);
    expect(general.map((p) => p.source_id)).toEqual(["a", "c"]);
    expect(technical.map((p) => p.source_id)).toEqual(["b"]);
  });

  it("shows the section name of a heading path", () => {
    expect(sectionTitle("Guide > Cleaning > Tools")).toBe("Tools");
    expect(sectionTitle("Guide")).toBe("Guide");
  });
});
