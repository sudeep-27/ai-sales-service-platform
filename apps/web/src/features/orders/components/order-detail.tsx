"use client";

import { useState } from "react";
import Link from "next/link";
import { Ban, CircleCheck, IndianRupee, PackageCheck, Printer, Undo2 } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { StatusBadge } from "@/components/domain/status-badge";
import { AccessDenied, EmptyState, ErrorState } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { FormField } from "@/components/forms/form-field";
import { ReasonDialog } from "@/components/forms/reason-dialog";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input, Select } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { OrderInstallationCard } from "@/features/fieldservice/components/order-installation";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { ApiError } from "@/lib/api/errors";
import { formatDate, formatDateTime, formatMoney, todayInputValue } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { useNow } from "@/lib/use-now";

import { ordersApi, type OrderDetail, type Payment, type PaymentMethod } from "../api";
import {
  PAYMENT_METHOD_LABELS,
  newIdempotencyKey,
  toPaymentInput,
  validatePayment,
  type PaymentFormErrors,
  type PaymentFormValues,
} from "../query";

const EXACT = { exact: true } as const;

const crumbs = (last: string) => [
  { label: "Dashboard", href: "/app" },
  { label: "Orders", href: "/app/orders" },
  { label: last },
];

function trim(value: string): string {
  return value.includes(".") ? value.replace(/0+$/, "").replace(/\.$/, "") : value;
}

export function OrderDetailPage({ id }: { id: string }) {
  const { user } = useSession();
  const order = useAsync(() => ordersApi.get(id), [id]);
  if (!can(user, "order:read")) {
    return (
      <>
        <PageHeader title="Order" breadcrumbs={crumbs("Order")} />
        <AccessDenied description="Orders are available to admins, sales executives and customers." />
      </>
    );
  }
  if (order.status === "error" && !order.data) {
    const notFound = order.error instanceof ApiError && order.error.status === 404;
    return (
      <>
        <PageHeader title={notFound ? "Order not found" : "Order"} breadcrumbs={crumbs("Order")} />
        {notFound ? (
          <EmptyState
            title="This order is not available"
            description="It does not exist or belongs to someone else."
            action={
              <Button asChild variant="outline" size="sm">
                <Link href="/app/orders">Back to orders</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState description={order.error?.message} onRetry={order.reload} />
        )}
      </>
    );
  }
  if (!order.data) {
    return (
      <div className="space-y-4" aria-busy="true" aria-label="Loading order">
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-64" />
      </div>
    );
  }
  return <OrderView order={order.data} onChanged={order.reload} />;
}

function OrderView({ order: o, onChanged }: { order: OrderDetail; onChanged: () => void }) {
  const { user } = useSession();
  const toast = useToast();
  const isCustomer = user.role === "customer";
  const has = (action: OrderDetail["actions"][number]) => o.actions.includes(action);
  const [paymentKey, setPaymentKey] = useState<string | null>(null);
  const [voiding, setVoiding] = useState<Payment | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [busy, setBusy] = useState(false);

  const reserve = async () => {
    setBusy(true);
    try {
      await ordersApi.reserveStock(o.id);
      toast.success("Stock reserved", "The order is confirmed.");
    } catch (error) {
      toast.error(
        "Stock could not be reserved",
        error instanceof ApiError && error.code === "STOCK_UNAVAILABLE"
          ? "There is still not enough stock for every item. Receive stock in Inventory first."
          : error instanceof Error
            ? error.message
            : undefined,
      );
    } finally {
      setBusy(false);
      onChanged();
    }
  };

  const close = async () => {
    setBusy(true);
    try {
      await ordersApi.close(o.id);
      toast.success("Order closed", "Installed and fully paid.");
    } catch (error) {
      toast.error(
        "The order could not be closed",
        error instanceof Error ? error.message : undefined,
      );
    } finally {
      setBusy(false);
      onChanged();
    }
  };

  const showCancelHint =
    !isCustomer && can(user, "order:cancel") && !has("cancel") && o.status !== "cancelled";

  return (
    <>
      <PageHeader
        title={o.order_number}
        breadcrumbs={crumbs(o.order_number)}
        meta={
          <span className="flex gap-2">
            <StatusBadge status={o.status} />
            {o.status !== "cancelled" ? <StatusBadge status={o.payment_status} /> : null}
          </span>
        }
        description={`${o.customer.full_name} · ordered ${formatDate(o.created_at)}`}
        actions={
          <>
            <Button variant="outline" asChild>
              <Link href={`/app/orders/${o.id}/print`}>
                <Printer aria-hidden />
                Print statement
              </Link>
            </Button>
            {has("reserve_stock") ? (
              <Button variant="outline" disabled={busy} onClick={reserve}>
                <PackageCheck aria-hidden />
                Try to reserve stock
              </Button>
            ) : null}
            {has("cancel") ? (
              <Button variant="ghost" onClick={() => setCancelling(true)}>
                <Ban aria-hidden />
                Cancel order
              </Button>
            ) : null}
            {has("close") ? (
              <Button variant="outline" disabled={busy} onClick={close}>
                <CircleCheck aria-hidden />
                Close order
              </Button>
            ) : null}
            {has("record_payment") ? (
              <Button onClick={() => setPaymentKey(newIdempotencyKey())}>
                <IndianRupee aria-hidden />
                Record payment
              </Button>
            ) : null}
          </>
        }
      />

      <OrderNotice order={o} isCustomer={isCustomer} />
      {showCancelHint ? (
        <p className="mb-6 text-sm text-muted-foreground">
          To cancel this order, first void its payments (refunds are handled outside the system).
        </p>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-6">
          <section aria-labelledby="items-heading" className="rounded-lg border bg-card">
            <h2 id="items-heading" className="border-b px-5 py-3 text-sm font-semibold">
              Items
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[40rem] text-sm">
                <caption className="sr-only">Order items</caption>
                <thead>
                  <tr className="border-b text-left text-xs text-muted-foreground">
                    <th scope="col" className="px-5 py-2 font-medium">
                      Product
                    </th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">
                      Qty
                    </th>
                    {!isCustomer ? (
                      <th scope="col" className="py-2 pr-3 font-medium">
                        Stock
                      </th>
                    ) : null}
                    <th scope="col" className="py-2 pr-3 text-right font-medium">
                      Unit price
                    </th>
                    <th scope="col" className="py-2 pr-5 text-right font-medium">
                      Amount (incl. tax)
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {o.items.map((item) => (
                    <tr key={item.line_no} className="border-b align-top last:border-b-0">
                      <td className="px-5 py-2">
                        <p className="font-medium">{item.description_snapshot}</p>
                        <p className="font-mono text-xs text-muted-foreground">
                          {item.sku_snapshot}
                        </p>
                      </td>
                      <td className="tabular py-2 pr-3 text-right">{trim(item.quantity)}</td>
                      {!isCustomer ? (
                        <td className="py-2 pr-3 text-xs">
                          {!item.stocked
                            ? "Not a stock item"
                            : item.reserved_units
                              ? `${item.reserved_units} reserved`
                              : o.status === "cancelled"
                                ? "Released"
                                : "Waiting for stock"}
                        </td>
                      ) : null}
                      <td className="tabular py-2 pr-3 text-right">
                        {formatMoney(item.unit_price, EXACT)}
                      </td>
                      <td className="tabular py-2 pr-5 text-right font-medium">
                        {formatMoney(item.line_total, EXACT)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <dl className="ml-auto max-w-xs space-y-1.5 border-t px-5 py-4 text-sm">
              <Row label="Subtotal" value={formatMoney(o.subtotal, EXACT)} />
              {o.discount_total !== "0.00" ? (
                <Row label="Discount" value={`−${formatMoney(o.discount_total, EXACT)}`} />
              ) : null}
              <Row label="Tax (GST)" value={formatMoney(o.tax_total, EXACT)} />
              <Row label="Total" value={formatMoney(o.grand_total, EXACT)} strong />
              <Row label="Paid" value={formatMoney(o.amount_paid, EXACT)} />
              <div className="flex justify-between border-t pt-2 text-base font-semibold">
                <dt>Balance due</dt>
                <dd className="tabular">{formatMoney(o.balance_due, EXACT)}</dd>
              </div>
            </dl>
          </section>

          <OrderInstallationCard
            orderId={o.id}
            orderNumber={o.order_number}
            orderVersion={o.version}
            onChanged={onChanged}
          />

          <section aria-labelledby="payments-heading" className="rounded-lg border bg-card">
            <h2 id="payments-heading" className="border-b px-5 py-3 text-sm font-semibold">
              Payments
            </h2>
            {o.payments.length === 0 ? (
              <p className="px-5 py-4 text-sm text-muted-foreground">No payments recorded yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[40rem] text-sm">
                  <caption className="sr-only">Payments for this order</caption>
                  <thead>
                    <tr className="border-b text-left text-xs text-muted-foreground">
                      <th scope="col" className="px-5 py-2 font-medium">
                        Payment
                      </th>
                      <th scope="col" className="py-2 pr-3 font-medium">
                        Received
                      </th>
                      <th scope="col" className="py-2 pr-3 font-medium">
                        Method
                      </th>
                      <th scope="col" className="py-2 pr-3 text-right font-medium">
                        Amount
                      </th>
                      <th scope="col" className="py-2 pr-3 font-medium">
                        Status
                      </th>
                      {has("void_payment") ? (
                        <th scope="col" className="py-2 pr-5">
                          <span className="sr-only">Actions</span>
                        </th>
                      ) : null}
                    </tr>
                  </thead>
                  <tbody>
                    {o.payments.map((p) => (
                      <tr key={p.id} className="border-b align-top last:border-b-0">
                        <td className="px-5 py-2">
                          <p className="font-mono text-xs">{p.payment_number}</p>
                          {p.reference ? (
                            <p className="text-xs text-muted-foreground">Ref: {p.reference}</p>
                          ) : null}
                          {!isCustomer && p.recorded_by_name ? (
                            <p className="text-xs text-muted-foreground">by {p.recorded_by_name}</p>
                          ) : null}
                        </td>
                        <td className="py-2 pr-3">{formatDateTime(p.received_at)}</td>
                        <td className="py-2 pr-3">{PAYMENT_METHOD_LABELS[p.method]}</td>
                        <td
                          className={`tabular py-2 pr-3 text-right ${p.status === "voided" ? "text-muted-foreground line-through" : ""}`}
                        >
                          {formatMoney(p.amount, EXACT)}
                        </td>
                        <td className="py-2 pr-3">
                          <StatusBadge status={p.status} />
                          {p.status === "voided" ? (
                            <p className="mt-1 text-xs text-muted-foreground">
                              {p.void_reason}
                              {p.voided_by_name
                                ? ` (${p.voided_by_name}, ${formatDate(p.voided_at)})`
                                : ""}
                            </p>
                          ) : null}
                        </td>
                        {has("void_payment") ? (
                          <td className="py-2 pr-5 text-right">
                            {p.status === "recorded" ? (
                              <Button variant="ghost" size="sm" onClick={() => setVoiding(p)}>
                                <Undo2 aria-hidden />
                                Void
                              </Button>
                            ) : null}
                          </td>
                        ) : null}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <p className="border-t px-5 py-3 text-xs text-muted-foreground">
              {isCustomer
                ? "Payments appear here once our team has received and checked them."
                : "Record a payment only after the money is received and checked. Never enter card numbers or bank passwords."}
            </p>
          </section>
        </div>

        <aside className="space-y-6">
          <section
            aria-labelledby="customer-heading"
            className="rounded-lg border bg-card p-5 text-sm"
          >
            <h2 id="customer-heading" className="text-sm font-semibold">
              Customer
            </h2>
            <p className="mt-2 font-medium">{o.customer.full_name}</p>
            {o.customer.company_name ? <p>{o.customer.company_name}</p> : null}
            {o.customer.phone ? <p className="font-mono text-xs">{o.customer.phone}</p> : null}
            {o.customer.email ? <p className="text-xs break-all">{o.customer.email}</p> : null}
          </section>
          <section aria-labelledby="facts-heading" className="rounded-lg border bg-card p-5">
            <h2 id="facts-heading" className="text-sm font-semibold">
              Details
            </h2>
            <dl className="mt-3 space-y-2 text-sm">
              {o.quotation_id ? (
                <Fact label="Quotation">
                  <Link
                    href={`/app/quotations/${o.quotation_id}`}
                    className="font-mono hover:text-primary hover:underline"
                  >
                    {o.quotation_number}
                    {o.quotation_revision && o.quotation_revision > 1
                      ? ` rev ${o.quotation_revision}`
                      : ""}
                  </Link>
                </Fact>
              ) : null}
              {!isCustomer && o.lead_id ? (
                <Fact label="Lead">
                  <Link
                    href={`/app/leads/${o.lead_id}`}
                    className="font-mono hover:text-primary hover:underline"
                  >
                    {o.lead_number ?? "Open lead"}
                  </Link>
                </Fact>
              ) : null}
              <Fact label="Ordered">{formatDateTime(o.created_at)}</Fact>
              {!isCustomer && o.created_by_name ? (
                <Fact label="Accepted by">{o.created_by_name}</Fact>
              ) : null}
            </dl>
          </section>
        </aside>
      </div>

      {paymentKey ? (
        <RecordPaymentDialog
          key={paymentKey}
          order={o}
          idempotencyKey={paymentKey}
          onClose={() => setPaymentKey(null)}
          onSaved={() => {
            setPaymentKey(null);
            onChanged();
          }}
        />
      ) : null}
      {voiding ? (
        <ReasonDialog
          title={`Void payment ${voiding.payment_number}?`}
          description={`${formatMoney(voiding.amount, EXACT)} will be taken off the paid amount. The payment stays in the history as voided.`}
          confirmLabel="Void payment"
          hint="For example: cheque bounced, recorded twice, wrong order."
          onClose={() => setVoiding(null)}
          onConfirm={async (reason) => {
            await ordersApi.voidPayment(voiding.id, reason);
            toast.success("Payment voided");
            setVoiding(null);
            onChanged();
          }}
        />
      ) : null}
      {cancelling ? (
        <ReasonDialog
          title={`Cancel order ${o.order_number}?`}
          description="Reserved stock is released and the customer is told. This cannot be undone."
          confirmLabel="Cancel order"
          hint="For example: customer withdrew, site not ready."
          onClose={() => setCancelling(false)}
          onConfirm={async (reason) => {
            await ordersApi.cancel(o.id, reason);
            toast.success("Order cancelled");
            setCancelling(false);
            onChanged();
          }}
        />
      ) : null}
    </>
  );
}

function OrderNotice({ order: o, isCustomer }: { order: OrderDetail; isCustomer: boolean }) {
  if (o.status === "cancelled") {
    return (
      <div className="mb-6 rounded-lg border border-danger/30 bg-danger-subtle px-4 py-3 text-sm">
        Cancelled {formatDate(o.cancelled_at)}
        {o.cancelled_by_name ? ` by ${o.cancelled_by_name}` : ""}: {o.cancel_reason}
      </div>
    );
  }
  if (o.status === "awaiting_stock") {
    return (
      <div className="mb-6 rounded-lg border border-warning/30 bg-warning-subtle px-4 py-3 text-sm">
        Waiting for stock: some items were not available when the quotation was accepted, so nothing
        has been reserved yet. Once stock arrives, use “Try to reserve stock”.
      </div>
    );
  }
  if (o.status === "installed" || o.status === "closed") {
    return (
      <div className="mb-6 rounded-lg border border-success/30 bg-success-subtle px-4 py-3 text-sm">
        Installed.{" "}
        {isCustomer
          ? ""
          : o.status === "closed"
            ? "This order is closed. "
            : o.payment_status === "paid"
              ? "Fully paid, so the order can be closed. "
              : "Close the order once the balance is paid. "}
        <Link href="/app/assets" className="font-medium underline">
          {isCustomer
            ? "See your products and warranties"
            : "See the installed products and warranties"}
        </Link>
      </div>
    );
  }
  if (o.payment_status === "paid") {
    return (
      <div className="mb-6 rounded-lg border border-success/30 bg-success-subtle px-4 py-3 text-sm">
        Fully paid. Thank you!
      </div>
    );
  }
  return null;
}

function RecordPaymentDialog({
  order,
  idempotencyKey,
  onClose,
  onSaved,
}: {
  order: OrderDetail;
  idempotencyKey: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const today = todayInputValue(useNow());
  const [values, setValues] = useState<PaymentFormValues>({
    amount: "",
    method: "",
    reference: "",
    receivedOn: today,
  });
  const [errors, setErrors] = useState<PaymentFormErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const set = (patch: Partial<PaymentFormValues>) => setValues((v) => ({ ...v, ...patch }));

  const save = async () => {
    const found = validatePayment(values, order.balance_due, today);
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length > 0) return;
    setSaving(true);
    try {
      const payment = await ordersApi.recordPayment(
        order.id,
        toPaymentInput(values, today),
        idempotencyKey,
      );
      toast.success(
        `Payment ${payment.payment_number} recorded`,
        "The customer has been notified.",
      );
      onSaved();
    } catch (error) {
      setSaving(false);
      if (error instanceof ApiError) {
        if (error.code === "OVERPAYMENT") setErrors({ amount: error.message });
        else if (error.code === "PAYMENT_DATE_IN_FUTURE") setErrors({ receivedOn: error.message });
        else setFormError(error.message);
      } else {
        setFormError(error instanceof Error ? error.message : "The payment could not be recorded.");
      }
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => (open ? undefined : onClose())}
      title={`Record a payment for ${order.order_number}`}
      description={`Balance due ${formatMoney(order.balance_due, EXACT)}. Only record money that has been received and checked.`}
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={save} disabled={saving}>
            {saving ? "Recording…" : "Record payment"}
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <FormField label="Amount (₹)" required error={errors.amount}>
          {(control) => (
            <div className="space-y-1">
              <Input
                {...control}
                inputMode="decimal"
                value={values.amount}
                onChange={(e) => set({ amount: e.target.value })}
              />
              <button
                type="button"
                className="text-xs text-primary hover:underline"
                onClick={() => set({ amount: order.balance_due })}
              >
                Use the full balance ({formatMoney(order.balance_due, EXACT)})
              </button>
            </div>
          )}
        </FormField>
        <FormField label="Method" required error={errors.method}>
          {(control) => (
            <Select
              {...control}
              value={values.method}
              onChange={(e) => set({ method: e.target.value as PaymentMethod | "" })}
            >
              <option value="">Choose…</option>
              {Object.entries(PAYMENT_METHOD_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          )}
        </FormField>
        <FormField label="Date received" required error={errors.receivedOn}>
          {(control) => (
            <Input
              {...control}
              type="date"
              max={today}
              value={values.receivedOn}
              onChange={(e) => set({ receivedOn: e.target.value })}
            />
          )}
        </FormField>
        <FormField
          label="Reference"
          error={errors.reference}
          hint="UPI or bank reference, cheque number. Never a card number."
        >
          {(control) => (
            <Input
              {...control}
              maxLength={120}
              value={values.reference}
              onChange={(e) => set({ reference: e.target.value })}
            />
          )}
        </FormField>
      </div>
      {formError ? (
        <p role="alert" className="text-sm font-medium text-danger">
          {formError}
        </p>
      ) : null}
    </Dialog>
  );
}

function Row({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className={`flex justify-between ${strong ? "font-medium" : ""}`}>
      <dt className={strong ? undefined : "text-muted-foreground"}>{label}</dt>
      <dd className="tabular">{value}</dd>
    </div>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right">{children}</dd>
    </div>
  );
}
