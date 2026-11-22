/**
 * Form validation for lead workflows. Mirrors the backend rules so users get
 * immediate feedback; the API remains the authority once it exists.
 */
import {
  ACTIVITY_TYPES,
  LEAD_SOURCES,
  LEAD_STATUSES,
  LEAD_TRANSITIONS,
  type ActivityInput,
  type LeadStatus,
  type NewLeadInput,
  type StatusChangeInput,
  isOpen,
} from "./types";

export type FieldErrors<K extends string> = Partial<Record<K, string>>;

export type ValidationResult<T, K extends string> =
  { ok: true; value: T } | { ok: false; errors: FieldErrors<K> };

const MONEY_PATTERN = /^\d{1,10}(\.\d{1,2})?$/;
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

/** Normalise an Indian mobile number to +91XXXXXXXXXX, or null if invalid. */
export function normalizeIndianMobile(raw: string): string | null {
  const digits = raw.replace(/[\s-()]/g, "");
  const match = /^(?:\+91|91|0)?([6-9]\d{9})$/.exec(digits);
  return match ? `+91${match[1]}` : null;
}

function trimmedOrNull(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === "" ? null : trimmed;
}

function includes<T extends string>(list: readonly T[], value: string): value is T {
  return (list as readonly string[]).includes(value);
}

export interface LeadFormValues {
  customerName: string;
  phone: string;
  email: string;
  city: string;
  category: string;
  source: string;
  estimatedValue: string;
  nextFollowUpDate: string;
  assignedTo: string;
  requirementsComplete: boolean;
  notes: string;
}

export type LeadFormField = keyof LeadFormValues;

export const EMPTY_LEAD_FORM: LeadFormValues = {
  customerName: "",
  phone: "",
  email: "",
  city: "",
  category: "",
  source: "phone",
  estimatedValue: "",
  nextFollowUpDate: "",
  assignedTo: "",
  requirementsComplete: false,
  notes: "",
};

/**
 * Validate the new-lead form. `today` is YYYY-MM-DD (IST); `toIso` converts a
 * date input value to an ISO timestamp.
 */
export function validateLeadForm(
  values: LeadFormValues,
  today: string,
  toIso: (date: string) => string,
): ValidationResult<NewLeadInput, LeadFormField> {
  const errors: FieldErrors<LeadFormField> = {};

  const customerName = values.customerName.trim();
  if (customerName.length < 2)
    errors.customerName = "Enter the customer's name (at least 2 characters).";
  else if (customerName.length > 80) errors.customerName = "Keep the name under 80 characters.";

  const phone = normalizeIndianMobile(values.phone);
  if (!phone) errors.phone = "Enter a 10-digit Indian mobile number, e.g. 98450 12345.";

  const email = trimmedOrNull(values.email);
  if (email !== null && !EMAIL_PATTERN.test(email))
    errors.email = "Enter a valid email address or leave it empty.";

  const city = values.city.trim();
  if (city.length < 2) errors.city = "Enter the city or town.";

  if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(values.category)) {
    errors.category = "Choose what the customer is interested in.";
  }
  if (!includes(LEAD_SOURCES, values.source)) errors.source = "Choose where this lead came from.";

  const estimatedValue = trimmedOrNull(values.estimatedValue.replace(/,/g, ""));
  if (estimatedValue !== null && !MONEY_PATTERN.test(estimatedValue)) {
    errors.estimatedValue = "Enter an amount in rupees, e.g. 185000 or 185000.50.";
  }

  if (!DATE_PATTERN.test(values.nextFollowUpDate)) {
    errors.nextFollowUpDate = "Every open lead needs a follow-up date.";
  } else if (values.nextFollowUpDate < today) {
    errors.nextFollowUpDate = "The follow-up date cannot be in the past.";
  }

  const notes = trimmedOrNull(values.notes);
  if (notes !== null && notes.length > 1000) errors.notes = "Keep notes under 1,000 characters.";

  if (Object.keys(errors).length > 0) return { ok: false, errors };

  return {
    ok: true,
    value: {
      customerName,
      phone: phone as string,
      email,
      city,
      category: values.category,
      source: values.source as NewLeadInput["source"],
      estimatedValue,
      nextFollowUpAt: toIso(values.nextFollowUpDate),
      assignedTo: trimmedOrNull(values.assignedTo),
      requirementsComplete: values.requirementsComplete,
      notes,
    },
  };
}

export interface StatusFormValues {
  status: string;
  lostReason: string;
  nextFollowUpDate: string;
  note: string;
}
export type StatusFormField = keyof StatusFormValues;

/** Mirrors the DB rules: lost needs a reason; an open lead needs a follow-up date. */
export function validateStatusChange(
  values: StatusFormValues,
  current: LeadStatus,
  today: string,
  toIso: (date: string) => string,
): ValidationResult<StatusChangeInput, StatusFormField> {
  const errors: FieldErrors<StatusFormField> = {};

  if (!includes(LEAD_STATUSES, values.status)) {
    errors.status = "Choose a status.";
    return { ok: false, errors };
  }
  const status = values.status;
  if (status === current) errors.status = "Choose a different status from the current one.";
  else if (status === "won") {
    errors.status = "A lead is marked won automatically when one of its quotations is accepted.";
  } else if (!LEAD_TRANSITIONS[current].includes(status)) {
    errors.status = "That status change is not allowed from the current status.";
  }

  const lostReason = trimmedOrNull(values.lostReason);
  if (status === "lost" && (lostReason === null || lostReason.length < 3)) {
    errors.lostReason = "Explain why the lead was lost — it improves future follow-ups.";
  }

  let nextFollowUpAt: string | null = null;
  if (isOpen(status)) {
    if (!DATE_PATTERN.test(values.nextFollowUpDate)) {
      errors.nextFollowUpDate = "Open leads need a next follow-up date.";
    } else if (values.nextFollowUpDate < today) {
      errors.nextFollowUpDate = "The follow-up date cannot be in the past.";
    } else {
      nextFollowUpAt = toIso(values.nextFollowUpDate);
    }
  }

  if (Object.keys(errors).length > 0) return { ok: false, errors };
  return {
    ok: true,
    value: {
      status,
      lostReason: status === "lost" ? lostReason : null,
      nextFollowUpAt,
      note: trimmedOrNull(values.note),
    },
  };
}

export interface ActivityFormValues {
  type: string;
  summary: string;
  outcome: string;
  nextFollowUpDate: string;
}
export type ActivityFormField = keyof ActivityFormValues;

export function validateActivity(
  values: ActivityFormValues,
  today: string,
  toIso: (date: string) => string,
): ValidationResult<ActivityInput, ActivityFormField> {
  const errors: FieldErrors<ActivityFormField> = {};
  if (!includes(ACTIVITY_TYPES, values.type)) errors.type = "Choose the activity type.";
  const summary = values.summary.trim();
  if (summary.length < 3) errors.summary = "Describe what happened (at least 3 characters).";
  else if (summary.length > 500) errors.summary = "Keep the summary under 500 characters.";

  let nextFollowUpAt: string | null = null;
  if (values.nextFollowUpDate !== "") {
    if (!DATE_PATTERN.test(values.nextFollowUpDate))
      errors.nextFollowUpDate = "Enter a valid date.";
    else if (values.nextFollowUpDate < today)
      errors.nextFollowUpDate = "The follow-up date cannot be in the past.";
    else nextFollowUpAt = toIso(values.nextFollowUpDate);
  }

  if (Object.keys(errors).length > 0) return { ok: false, errors };
  return {
    ok: true,
    value: {
      type: values.type as ActivityInput["type"],
      summary,
      outcome: trimmedOrNull(values.outcome),
      nextFollowUpAt,
    },
  };
}
