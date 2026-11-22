"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";

import { PageHeader } from "@/components/app/page-header";
import { AccessDenied } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { FormField } from "@/components/forms/form-field";
import { Button } from "@/components/ui/button";
import { Input, Select, Textarea } from "@/components/ui/input";
import { assetsApi, type AssetListItem } from "@/features/fieldservice/api";
import { quotationsApi, type CustomerOption } from "@/features/quotations/api";
import { CustomerPicker } from "@/features/quotations/components/pickers";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { ApiError } from "@/lib/api/errors";
import { formatDate } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { ticketsApi, type TicketCategory, type TicketPriority } from "../api";
import {
  CATEGORY_LABELS,
  PRIORITIES,
  PRIORITY_LABELS,
  toTicketInput,
  validateTicket,
  type TicketFormErrors,
  type TicketFormValues,
} from "../query";

const crumbs = [
  { label: "Dashboard", href: "/app" },
  { label: "Service tickets", href: "/app/tickets" },
  { label: "New" },
];

export function NewTicketPage() {
  const { user } = useSession();
  if (!can(user, "ticket:create")) {
    return (
      <>
        <PageHeader title="New ticket" breadcrumbs={crumbs} />
        <AccessDenied description="Tickets are raised by customers, sales executives and admins." />
      </>
    );
  }
  return <TicketForm />;
}

function TicketForm() {
  const { user } = useSession();
  const staff = user.role !== "customer";
  const toast = useToast();
  const router = useRouter();
  const preset = useSearchParams().get("asset") ?? "";
  const [customer, setCustomer] = useState<CustomerOption | null>(null);
  const [values, setValues] = useState<TicketFormValues>({
    customerId: "",
    assetId: preset,
    category: "",
    subject: "",
    description: "",
    priority: "",
    channel: "phone",
  });
  const [errors, setErrors] = useState<TicketFormErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const set = (patch: Partial<TicketFormValues>) => setValues((v) => ({ ...v, ...patch }));

  // Staff opening the form from a product page: fill in its customer.
  const presetAsset = useAsync(
    () => (staff && preset ? assetsApi.get(preset) : Promise.resolve(null)),
    [staff, preset],
  );
  useEffect(() => {
    const asset = presetAsset.data;
    if (!asset || customer) return;
    let cancelled = false;
    quotationsApi.getCustomer(asset.customer_id).then(
      (found) => {
        if (cancelled) return;
        setCustomer(found);
        setValues((v) => ({ ...v, customerId: found.id }));
      },
      () => undefined, // the picker stays empty; staff can search instead
    );
    return () => {
      cancelled = true;
    };
  }, [presetAsset.data, customer]);

  const products = useAsync<AssetListItem[]>(async () => {
    if (staff)
      return values.customerId ? (await assetsApi.forCustomer(values.customerId)).items : [];
    return (await assetsApi.list({ q: "", warranty: "any", page: 1, pageSize: 100 })).items;
  }, [staff, values.customerId]);

  const save = async () => {
    const found = validateTicket(values, staff);
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length > 0) return;
    setSaving(true);
    try {
      const ticket = await ticketsApi.create(toTicketInput(values, staff));
      toast.success(
        `Ticket ${ticket.ticket_number} raised`,
        staff ? "The admins have been notified." : "We have been notified and will be in touch.",
      );
      router.push(`/app/tickets/${ticket.id}`);
    } catch (error) {
      setSaving(false);
      if (error instanceof ApiError && error.code === "ASSET_NOT_FOUND")
        setErrors({ assetId: error.message });
      else setFormError(error instanceof Error ? error.message : "The ticket could not be raised.");
    }
  };

  return (
    <>
      <PageHeader
        title={staff ? "New service ticket" : "Report a problem"}
        description={
          staff
            ? "Log a complaint for a customer. The warranty is checked and the deadline set automatically."
            : "Tell us what is wrong. We check the warranty on your product and reply as soon as we can."
        }
        breadcrumbs={crumbs}
      />
      <form
        className="max-w-2xl space-y-5 rounded-lg border bg-card p-5"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
        noValidate
      >
        {staff ? (
          <CustomerPicker
            value={customer}
            locked={false}
            error={errors.customerId}
            onChange={(picked) => {
              setCustomer(picked);
              set({ customerId: picked?.id ?? "", assetId: "" });
            }}
          />
        ) : null}

        <FormField
          label="Which product?"
          error={errors.assetId}
          hint={
            products.status === "error" && products.data === undefined
              ? "Your products could not be loaded right now; the ticket can still be raised without one."
              : products.data && products.data.length === 0
                ? staff && !values.customerId
                  ? "Choose the customer first."
                  : "No installed products on record; the ticket can still be raised."
                : "Choosing the product lets us check its warranty."
          }
        >
          {(control) => (
            <Select
              {...control}
              value={values.assetId}
              onChange={(e) => set({ assetId: e.target.value })}
            >
              <option value="">Not about a specific product</option>
              {(products.data ?? []).map((a) => (
                <option key={a.id} value={a.id}>
                  {a.product_name} · installed {formatDate(a.installed_on)}
                  {a.warranty_state === "active" ? " · under warranty" : ""}
                </option>
              ))}
            </Select>
          )}
        </FormField>

        <FormField label="What kind of problem?" required error={errors.category}>
          {(control) => (
            <Select
              {...control}
              value={values.category}
              onChange={(e) => set({ category: e.target.value as TicketCategory | "" })}
            >
              <option value="">Choose…</option>
              {(Object.keys(CATEGORY_LABELS) as TicketCategory[]).map((c) => (
                <option key={c} value={c}>
                  {CATEGORY_LABELS[c]}
                </option>
              ))}
            </Select>
          )}
        </FormField>
        {values.category === "safety" ? (
          <p
            role="alert"
            className="rounded-md border border-danger/30 bg-danger-subtle px-3 py-2 text-sm"
          >
            If there are sparks, smoke or a burning smell, switch the system off at the main switch
            and keep away from it.
          </p>
        ) : null}

        <FormField label="Short title" required error={errors.subject}>
          {(control) => (
            <Input
              {...control}
              maxLength={150}
              value={values.subject}
              onChange={(e) => set({ subject: e.target.value })}
            />
          )}
        </FormField>
        <FormField
          label="What is happening?"
          required
          error={errors.description}
          hint="Since when, any error code on the display, and anything you already tried."
        >
          {(control) => (
            <Textarea
              {...control}
              rows={5}
              maxLength={4000}
              value={values.description}
              onChange={(e) => set({ description: e.target.value })}
            />
          )}
        </FormField>

        {staff ? (
          <div className="grid gap-4 sm:grid-cols-2">
            <FormField label="How did they contact us?" required>
              {(control) => (
                <Select
                  {...control}
                  value={values.channel}
                  onChange={(e) => set({ channel: e.target.value as TicketFormValues["channel"] })}
                >
                  <option value="phone">Phone call</option>
                  <option value="email">Email</option>
                  <option value="staff">In person / site visit</option>
                </Select>
              )}
            </FormField>
            <FormField label="Priority" hint="Leave on automatic to use the category's priority.">
              {(control) => (
                <Select
                  {...control}
                  value={values.priority}
                  onChange={(e) => set({ priority: e.target.value as TicketPriority | "" })}
                >
                  <option value="">Automatic</option>
                  {PRIORITIES.map((p) => (
                    <option key={p} value={p}>
                      {PRIORITY_LABELS[p]}
                    </option>
                  ))}
                </Select>
              )}
            </FormField>
          </div>
        ) : null}

        {formError ? (
          <p role="alert" className="text-sm font-medium text-danger">
            {formError}
          </p>
        ) : null}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={saving}>
            {saving ? "Sending…" : staff ? "Raise ticket" : "Send"}
          </Button>
          <Button type="button" variant="outline" asChild>
            <Link href="/app/tickets">Cancel</Link>
          </Button>
        </div>
      </form>
    </>
  );
}
