import { describe, expect, it } from "vitest";

import { navForUser } from "@/components/app/nav-config";
import type { SessionUser } from "@/features/session/roles";
import { formatMoney } from "@/lib/format";

import { overviewParams, type ReportOverview } from "./api";
import {
  daysText,
  funnelData,
  hoursText,
  isIsoDate,
  moneyData,
  monthlyCsv,
  periodError,
  quotationOutcomeData,
  ratingText,
  starData,
  presetPeriod,
  rateText,
  readPeriod,
  shortMonth,
} from "./query";

const TODAY = "2026-10-31";

describe("periods", () => {
  it("explains why a custom period cannot be applied, like the server", () => {
    expect(periodError("2026-01-01", "2026-10-31")).toBeNull();
    expect(periodError("2026-10-31", "2026-10-31")).toBeNull();
    expect(periodError("", "2026-10-31")).toBe("Choose both a start and an end date.");
    expect(periodError("2026-11-01", "2026-10-31")).toBe(
      "The start date must be on or before the end date.",
    );
    expect(periodError("2024-11-01", "2026-10-31")).toBeNull(); // exactly 24 calendar months
    expect(periodError("2024-10-31", "2026-10-01")).toMatch(/at most 24 calendar months/);
  });

  it("presets run from the first of the month to today", () => {
    expect(presetPeriod(6, TODAY)).toEqual({ from: "2026-05-01", to: TODAY });
    expect(presetPeriod(12, TODAY)).toEqual({ from: "2025-11-01", to: TODAY });
    expect(presetPeriod(3, "2026-02-10")).toEqual({ from: "2025-12-01", to: "2026-02-10" });
  });

  it("reads the period from the URL", () => {
    expect(readPeriod(new URLSearchParams(""), TODAY)).toEqual({
      preset: "6m",
      query: { from: "2026-05-01", to: TODAY },
    });
    expect(readPeriod(new URLSearchParams("period=24m"), TODAY).query.from).toBe("2024-11-01");
    expect(readPeriod(new URLSearchParams("period=nonsense"), TODAY).preset).toBe("6m");
    expect(readPeriod(new URLSearchParams("from=2026-01-01&to=2026-03-31"), TODAY)).toEqual({
      preset: "custom",
      query: { from: "2026-01-01", to: "2026-03-31" },
    });
  });

  it("only accepts real calendar dates", () => {
    expect(isIsoDate("2026-02-28")).toBe(true);
    expect(isIsoDate("2026-02-30")).toBe(false);
    expect(isIsoDate("31-10-2026")).toBe(false);
    expect(isIsoDate(null)).toBe(false);
  });

  it("builds the query string", () => {
    expect(overviewParams({}).toString()).toBe("");
    expect(overviewParams({ from: "2026-01-01", to: "2026-01-31" }).toString()).toBe(
      "from=2026-01-01&to=2026-01-31",
    );
  });
});

describe("display text", () => {
  it("shows a dash when there is nothing to divide by", () => {
    expect(rateText(null)).toBe("—");
    expect(rateText(0)).toBe("0%");
    expect(rateText(0.6667)).toBe("67%");
  });

  it("switches long times to days", () => {
    expect(hoursText(null)).toBe("—");
    expect(hoursText(5.5)).toBe("5.5 h");
    expect(hoursText(60)).toBe("2.5 days");
  });

  it("shortens month labels", () => {
    expect(shortMonth("Oct 2026")).toBe("Oct 26");
  });

  it("charts keep the server's amounts for display", () => {
    expect(moneyData([{ label: "Solar", amount: "185000.00" }])).toEqual([
      { label: "Solar", value: 185000, display: formatMoney("185000.00", { compact: true }) },
    ]);
    expect(
      funnelData({ created: 5, quoted: 3, won: 1 } as ReportOverview["leads"]).map((d) => d.value),
    ).toEqual([5, 3, 1]);
  });
});

describe("CSV", () => {
  it("joins sales and tickets per month and escapes cells", () => {
    const report = {
      sales: {
        monthly: [
          {
            month: "2026-09",
            label: "Sep 2026",
            orders: 2,
            booked: "1000.50",
            collected: "500.00",
          },
          { month: "2026-10", label: "Oct 2026", orders: 0, booked: "0.00", collected: "0.00" },
        ],
      },
      service: { monthly: [{ month: "2026-09", label: "Sep 2026", raised: 3, resolved: 1 }] },
    } as unknown as ReportOverview;
    expect(monthlyCsv(report)).toBe(
      "Month,Orders,Booked (INR),Collected (INR),Tickets raised,Tickets resolved\n" +
        "2026-09,2,1000.50,500.00,3,1\n" +
        "2026-10,0,0.00,0.00,0,0\n",
    );
  });
});

describe("navigation", () => {
  const user = (role: SessionUser["role"], permissions: string[]): SessionUser => ({
    id: "u",
    name: "U",
    email: "u@example.com",
    role,
    permissions: new Set(permissions),
    customerId: null,
  });
  const hasReports = (u: SessionUser) =>
    navForUser(u).some((section) => section.items.some((item) => item.href === "/app/reports"));

  it("shows Reports to admins with the permission only", () => {
    expect(hasReports(user("admin", ["report:read"]))).toBe(true);
    expect(hasReports(user("sales_executive", ["lead:read"]))).toBe(false);
  });
});

describe("new report sections", () => {
  it("quotation outcomes add up to the quotations sent", () => {
    const q = {
      sent: 6,
      sent_value: "0",
      accepted: 2,
      accepted_value: "0",
      rejected: 1,
      expired: 1,
      awaiting_decision: 2,
      conversion_rate: 0.3333,
      win_rate_of_decided: 0.5,
      average_days_to_decision: 3.5,
    };
    const bars = quotationOutcomeData(q);
    expect(bars.map((b) => b.label)).toEqual([
      "Accepted",
      "Awaiting decision",
      "Rejected",
      "Expired",
    ]);
    expect(bars.reduce((n, b) => n + b.value, 0)).toBe(q.sent);
  });

  it("star ratings from five down to one", () => {
    const bars = starData([1, 0, 2, 0, 5]);
    expect(bars.map((b) => [b.label, b.value])).toEqual([
      ["5 stars", 5],
      ["4 stars", 0],
      ["3 stars", 2],
      ["2 stars", 0],
      ["1 star", 1],
    ]);
    expect(bars[4]?.tone).toBe("danger");
  });

  it("formats ratings and durations, with a dash when there is no data", () => {
    expect(ratingText(4.25)).toBe("4.3 / 5");
    expect(ratingText(null)).toBe("—");
    expect(daysText(null)).toBe("—");
    expect(daysText(0.4)).toBe("under a day");
    expect(daysText(3.25)).toBe("3.3 days");
  });
});
