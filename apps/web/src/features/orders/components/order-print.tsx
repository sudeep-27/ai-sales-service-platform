"use client";

import Link from "next/link";
import { ArrowLeft, Printer } from "lucide-react";

import { BrandMark } from "@/components/app/brand";
import { ErrorState } from "@/components/feedback/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate, formatMoney } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { ordersApi, type OrderDetail } from "../api";
import { PAYMENT_METHOD_LABELS } from "../query";

const EXACT = { exact: true } as const;

/** Order statement: what was ordered, what has been paid, what is still due. Not a tax invoice. */
export function OrderPrint({ id }: { id: string }) {
  const order = useAsync(() => ordersApi.get(id), [id]);
  if (order.status === "error" && !order.data) {
    return <ErrorState description={order.error?.message} onRetry={order.reload} />;
  }
  if (!order.data) return <Skeleton className="h-[40rem]" />;
  return <Statement order={order.data} />;
}

function Statement({ order: o }: { order: OrderDetail }) {
  const received = o.payments.filter((p) => p.status === "recorded");
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Button variant="ghost" asChild>
          <Link href={`/app/orders/${o.id}`}>
            <ArrowLeft aria-hidden />
            Back to the order
          </Link>
        </Button>
        <Button onClick={() => window.print()}>
          <Printer aria-hidden />
          Print / Save as PDF
        </Button>
      </div>

      <article className="mx-auto max-w-3xl rounded-lg border bg-card p-8 text-sm print:max-w-none print:rounded-none print:border-0 print:p-0">
        <header className="flex items-start justify-between gap-6 border-b pb-6">
          <div className="flex items-center gap-3">
            <BrandMark className="size-10" />
            <div>
              <p className="text-lg font-semibold">Voltline</p>
              <p className="text-xs text-muted-foreground">Solar · CCTV · Water purifiers</p>
            </div>
          </div>
          <div className="text-right">
            <p className="text-xl font-semibold tracking-tight">
              {o.status === "cancelled" ? "CANCELLED ORDER" : "ORDER STATEMENT"}
            </p>
            <p className="font-mono">{o.order_number}</p>
            <p className="text-xs text-muted-foreground">Ordered: {formatDate(o.created_at)}</p>
            {o.quotation_number ? (
              <p className="text-xs text-muted-foreground">Quotation: {o.quotation_number}</p>
            ) : null}
          </div>
        </header>

        <section className="border-b py-6">
          <p className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">
            Customer
          </p>
          <p className="mt-1 font-medium">{o.customer.full_name}</p>
          {o.customer.company_name ? <p>{o.customer.company_name}</p> : null}
          {o.customer.phone ? <p>{o.customer.phone}</p> : null}
          {o.customer.gstin ? <p>GSTIN: {o.customer.gstin}</p> : null}
        </section>

        <table className="mt-6 w-full">
          <thead>
            <tr className="border-b text-left text-xs text-muted-foreground">
              <th scope="col" className="py-2 pr-2 font-medium">
                #
              </th>
              <th scope="col" className="py-2 pr-2 font-medium">
                Description
              </th>
              <th scope="col" className="py-2 pr-2 text-right font-medium">
                Qty
              </th>
              <th scope="col" className="py-2 text-right font-medium">
                Amount (incl. GST)
              </th>
            </tr>
          </thead>
          <tbody>
            {o.items.map((item) => (
              <tr key={item.line_no} className="border-b align-top">
                <td className="py-2 pr-2">{item.line_no}</td>
                <td className="py-2 pr-2">
                  {item.description_snapshot}
                  <span className="block font-mono text-xs text-muted-foreground">
                    {item.sku_snapshot}
                  </span>
                </td>
                <td className="tabular py-2 pr-2 text-right">{Number(item.quantity).toString()}</td>
                <td className="tabular py-2 text-right">{formatMoney(item.line_total, EXACT)}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <dl className="mt-4 ml-auto max-w-xs space-y-1">
          <div className="flex justify-between">
            <dt>Order total</dt>
            <dd className="tabular">{formatMoney(o.grand_total, EXACT)}</dd>
          </div>
          <div className="flex justify-between">
            <dt>Paid</dt>
            <dd className="tabular">{formatMoney(o.amount_paid, EXACT)}</dd>
          </div>
          <div className="flex justify-between border-t pt-1 text-base font-semibold">
            <dt>Balance due</dt>
            <dd className="tabular">{formatMoney(o.balance_due, EXACT)}</dd>
          </div>
        </dl>

        <section className="mt-8">
          <p className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">
            Payments received
          </p>
          {received.length === 0 ? (
            <p className="mt-1">None yet.</p>
          ) : (
            <table className="mt-2 w-full">
              <tbody>
                {received.map((p) => (
                  <tr key={p.id} className="border-b">
                    <td className="py-1.5 pr-2 font-mono text-xs">{p.payment_number}</td>
                    <td className="py-1.5 pr-2">{formatDate(p.received_at)}</td>
                    <td className="py-1.5 pr-2">
                      {PAYMENT_METHOD_LABELS[p.method]}
                      {p.reference ? ` · ${p.reference}` : ""}
                    </td>
                    <td className="tabular py-1.5 text-right">{formatMoney(p.amount, EXACT)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>

        <p className="mt-8 text-xs text-muted-foreground">This statement is not a tax invoice.</p>
      </article>
    </>
  );
}
