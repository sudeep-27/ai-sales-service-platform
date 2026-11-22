import { describe, expect, it } from "vitest";

import {
  DEFAULT_ASSET_QUERY,
  DEFAULT_JOBS_QUERY,
  completionProblems,
  formFromWindow,
  hasActiveJobFilters,
  hasCompletionProblems,
  parseAssetQuery,
  parseJobsQuery,
  parseSerials,
  serializeAssetQuery,
  serializeJobsQuery,
  toAssetApiParams,
  toCompletionInput,
  toVisitApiParams,
  toWindow,
  validateSchedule,
  warrantyBadge,
  type ScheduleFormValues,
} from "./query";

const TECH = "0193a5b2-7c1d-7e2f-8a3b-4c5d6e7f8a9b";
const today = "2026-10-23";
// 23 Oct 2026, 10:00 IST
const now = new Date("2026-10-23T04:30:00Z");

function form(overrides: Partial<ScheduleFormValues> = {}): ScheduleFormValues {
  return {
    date: "2026-10-24",
    time: "10:00",
    durationMinutes: 180,
    technicianIds: [TECH],
    siteAddress: "12 MG Road, Mysuru",
    contactPhone: "",
    instructions: "",
    ...overrides,
  };
}

describe("jobs list query", () => {
  it("parses the URL and ignores junk", () => {
    expect(
      parseJobsQuery(new URLSearchParams(`view=history&technician=${TECH}&page=3&q=JB-1`)),
    ).toEqual({
      ...DEFAULT_JOBS_QUERY,
      view: "history",
      technician: TECH,
      page: 3,
      q: "JB-1",
    });
    expect(parseJobsQuery(new URLSearchParams("view=later&technician=bob&page=-1"))).toEqual(
      DEFAULT_JOBS_QUERY,
    );
    expect(serializeJobsQuery(DEFAULT_JOBS_QUERY)).toBe("");
    expect(hasActiveJobFilters(DEFAULT_JOBS_QUERY)).toBe(false);
    expect(hasActiveJobFilters({ ...DEFAULT_JOBS_QUERY, view: "today" })).toBe(true);
  });

  it("turns each view into explicit API parameters", () => {
    const params = (view: (typeof DEFAULT_JOBS_QUERY)["view"]) =>
      Object.fromEntries(toVisitApiParams({ ...DEFAULT_JOBS_QUERY, view }, today));
    expect(params("open")).toMatchObject({ status: "open", dir: "asc", sort: "scheduled_start" });
    expect(params("today")).toMatchObject({ status: "all", from: today, to: today, dir: "asc" });
    expect(params("history")).toMatchObject({ status: "finished", dir: "desc" });
    expect(params("all")).toMatchObject({ status: "all", dir: "desc" });
    expect(params("open").from).toBeUndefined();
    expect(
      Object.fromEntries(
        toVisitApiParams({ ...DEFAULT_JOBS_QUERY, technician: TECH, q: " Ravi " }, today),
      ),
    ).toMatchObject({ technician_id: TECH, q: "Ravi", page: "1", page_size: "20" });
  });
});

describe("booking form", () => {
  it("reads the date and time as Indian Standard Time", () => {
    expect(toWindow("2026-10-24", "10:00", 180)).toEqual({
      start: "2026-10-24T04:30:00.000Z",
      end: "2026-10-24T07:30:00.000Z",
    });
    expect(toWindow("2026-10-24", "25:00", 60)).toBeNull();
    expect(toWindow("", "10:00", 60)).toBeNull();
  });

  it("pre-fills the form from an existing visit", () => {
    expect(formFromWindow("2026-10-24T04:30:00Z", "2026-10-24T06:30:00Z")).toEqual({
      date: "2026-10-24",
      time: "10:00",
      durationMinutes: 120,
    });
    // 11 pm IST is still the same IST day even though it is 5:30 pm UTC
    expect(formFromWindow("2026-10-24T17:30:00Z", "2026-10-24T18:00:00Z").date).toBe("2026-10-24");
  });

  it("accepts a complete booking", () => {
    expect(validateSchedule(form(), now, "book")).toEqual({});
    expect(validateSchedule(form({ contactPhone: "98450 12345" }), now, "book")).toEqual({});
  });

  it("explains what is missing or wrong", () => {
    const errors = validateSchedule(
      form({
        date: "",
        technicianIds: [],
        siteAddress: "x",
        contactPhone: "12345",
        durationMinutes: 7,
      }),
      now,
      "book",
    );
    expect(Object.keys(errors).sort()).toEqual([
      "contactPhone",
      "date",
      "durationMinutes",
      "siteAddress",
      "technicianIds",
    ]);
    expect(validateSchedule(form({ date: "2026-10-23", time: "09:00" }), now, "book").time).toMatch(
      /future/,
    );
    expect(
      validateSchedule(form({ technicianIds: ["a", "b", "c", "d", "e", "f"] }), now, "book")
        .technicianIds,
    ).toMatch(/At most 5/);
  });

  it("does not ask for the address when rescheduling", () => {
    expect(validateSchedule(form({ siteAddress: "" }), now, "reschedule")).toEqual({});
  });

  it("lets service and maintenance visits use the product's address", () => {
    const optional = { addressRequired: false };
    expect(validateSchedule(form({ siteAddress: "" }), now, "book", optional)).toEqual({});
    expect(
      validateSchedule(form({ siteAddress: "abc" }), now, "book", optional).siteAddress,
    ).toMatch(/address/);
    expect(validateSchedule(form({ siteAddress: "" }), now, "book").siteAddress).toMatch(/address/);
  });
});

describe("completion", () => {
  const labels = ["Installed", "Tested"];
  const lines = [
    { line_no: 1, units: 1, stocked: true },
    { line_no: 2, units: 1, stocked: false },
    { line_no: 3, units: 2, stocked: true },
  ];

  it("splits serial numbers on new lines and commas", () => {
    expect(parseSerials(" INV-1\nINV-2, INV-3;;\n\n ")).toEqual(["INV-1", "INV-2", "INV-3"]);
    expect(parseSerials("")).toEqual([]);
  });

  it("needs every step ticked and no more serials than units", () => {
    const ok = completionProblems(labels, { Installed: true, Tested: true }, lines, {
      1: "INV-1",
      3: "P-1\nP-2",
    });
    expect(hasCompletionProblems(ok)).toBe(false);
    const bad = completionProblems(labels, { Installed: true }, lines, {
      1: "INV-1, INV-2",
      3: "p-1\nP-1",
      2: "x, y",
    });
    expect(bad.checklist).toMatch(/Tick every step/);
    expect(Object.keys(bad.serials)).toEqual(["1", "3"]); // line 2 is not a stock item
    expect(hasCompletionProblems(bad)).toBe(true);
  });

  it("sends the checklist, trimmed notes and only lines with serials", () => {
    expect(
      toCompletionInput(
        4,
        labels,
        { Installed: true, Tested: true },
        lines,
        { 1: "INV-1", 2: "ignored" },
        "  ",
      ),
    ).toEqual({
      version: 4,
      checklist: [
        { label: "Installed", done: true },
        { label: "Tested", done: true },
      ],
      notes: null,
      serials: [{ line_no: 1, serial_numbers: ["INV-1"] }],
    });
  });
});

describe("installed products query", () => {
  it("round-trips through the URL", () => {
    const query = parseAssetQuery(new URLSearchParams("warranty=expired&q=INV&page=2"));
    expect(query).toEqual({ ...DEFAULT_ASSET_QUERY, warranty: "expired", q: "INV", page: 2 });
    expect(serializeAssetQuery(query)).toBe("q=INV&warranty=expired&page=2");
    expect(parseAssetQuery(new URLSearchParams("warranty=forever"))).toEqual(DEFAULT_ASSET_QUERY);
    expect(Object.fromEntries(toAssetApiParams(DEFAULT_ASSET_QUERY))).toEqual({
      warranty: "any",
      page: "1",
      page_size: "20",
    });
  });

  it("maps warranty states to badges", () => {
    expect([warrantyBadge("active"), warrantyBadge("expired"), warrantyBadge("none")]).toEqual([
      "under_warranty",
      "warranty_expired",
      "no_warranty",
    ]);
  });
});
