"use client";

import Link from "next/link";
import { ArrowLeft, Printer } from "lucide-react";

import { BrandMark } from "@/components/app/brand";
import { EmptyState, ErrorState } from "@/components/feedback/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate, formatMoney } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { quotationsApi, type QuotationDetail } from "../api";
import { trimDecimal } from "../form-model";
import { displayStatus, quotationLabel } from "../query";

const EXACT = { exact: true } as const;

/**
 * A print-friendly quotation. "Print / Save as PDF" uses the browser's print dialog, so no
 * PDF library runs on the server; the app shell hides itself when printing.
 */
export function QuotationPrint({ id }: { id: string }) {
  const quotation = useAsync(() => quotationsApi.get(id), [id]);
  if (quotation.status === "error" && !quotation.data) {
    return <ErrorState description={quotation.error?.message} onRetry={quotation.reload} />;
  }
  if (!quotation.data) return <Skeleton className="h-[40rem]" />;
  const q = quotation.data;
  if (q.items.length === 0) return <EmptyState title="Nothing to print" />;
  return <PrintableQuotation quotation={q} />;
}

function PrintableQuotation({ quotation: q }: { quotation: QuotationDetail }) {
  const status = displayStatus(q.status, q.is_expired);
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Button variant="ghost" asChild>
          <Link href={`/app/quotations/${q.id}`}>
            <ArrowLeft aria-hidden />
            Back to the quotation
          </Link>
        </Button>
        <Button onClick={() => window.print()}>
          <Printer aria-hidden />
          Print / Save as PDF
        </Button>
      </div>
      {status === "draft" || status === "pending_approval" || status === "approved" ? (
        <p className="mb-4 rounded-md bg-warning-subtle px-3 py-2 text-sm print:hidden">
          This quotation has not been sent yet; the printout is marked DRAFT.
        </p>
      ) : null}

      <article className="mx-auto max-w-3xl rounded-lg border bg-card p-8 text-sm print:max-w-none print:rounded-none print:border-0 print:p-0">
        <header className="flex items-start justify-between gap-6 border-b pb-6">
          <div className="flex items-center gap-3">
            <BrandMark className="size-10" />
            <div>
              <p className="text-lg font-semibold">Voltline</p>
              <p className="text-xs text-muted-foreground">
                Solar · CCTV · Water purifiers — sales, installation and service
              </p>
            </div>
          </div>
          <div className="text-right">
            <p className="text-xl font-semibold tracking-tight">
              {status === "draft" || status === "pending_approval" || status === "approved"
                ? "DRAFT QUOTATION"
                : "QUOTATION"}
            </p>
            <p className="font-mono">{quotationLabel(q.quotation_number, q.revision)}</p>
            <p className="text-xs text-muted-foreground">
              Date: {formatDate(q.sent_at ?? q.created_at)}
            </p>
            <p className="text-xs text-muted-foreground">
              Valid until: {formatDate(q.valid_until)}
            </p>
          </div>
        </header>

        <section className="grid gap-4 border-b py-6 sm:grid-cols-2">
          <div>
            <p className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">
              Prepared for
            </p>
            <p className="mt-1 font-medium">{q.customer.full_name}</p>
            {q.customer.company_name ? <p>{q.customer.company_name}</p> : null}
            {q.customer.phone ? <p>{q.customer.phone}</p> : null}
            {q.customer.email ? <p>{q.customer.email}</p> : null}
            {q.customer.gstin ? <p>GSTIN: {q.customer.gstin}</p> : null}
          </div>
          {q.created_by_name ? (
            <div className="sm:text-right">
              <p className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">
                Your contact
              </p>
              <p className="mt-1 font-medium">{q.created_by_name}</p>
            </div>
          ) : null}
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
              <th scope="col" className="py-2 pr-2 text-right font-medium">
                Rate
              </th>
              <th scope="col" className="py-2 pr-2 text-right font-medium">
                Discount
              </th>
              <th scope="col" className="py-2 pr-2 text-right font-medium">
                GST
              </th>
              <th scope="col" className="py-2 text-right font-medium">
                Amount
              </th>
            </tr>
          </thead>
          <tbody>
            {q.items.map((item) => (
              <tr key={item.line_no} className="border-b align-top">
                <td className="py-2 pr-2">{item.line_no}</td>
                <td className="py-2 pr-2">
                  {item.description_snapshot}
                  <span className="block font-mono text-xs text-muted-foreground">
                    {item.sku_snapshot}
                  </span>
                </td>
                <td className="tabular py-2 pr-2 text-right">{trimDecimal(item.quantity)}</td>
                <td className="tabular py-2 pr-2 text-right">
                  {formatMoney(item.unit_price, EXACT)}
                </td>
                <td className="tabular py-2 pr-2 text-right">
                  {item.discount_amount === "0.00" ? "—" : `${trimDecimal(item.discount_percent)}%`}
                </td>
                <td className="tabular py-2 pr-2 text-right">
                  {formatMoney(item.tax_amount, EXACT)} ({trimDecimal(item.tax_rate)}%)
                </td>
                <td className="tabular py-2 text-right">{formatMoney(item.line_total, EXACT)}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <dl className="mt-4 ml-auto max-w-xs space-y-1">
          <div className="flex justify-between">
            <dt>Subtotal</dt>
            <dd className="tabular">{formatMoney(q.subtotal, EXACT)}</dd>
          </div>
          {q.discount_total !== "0.00" ? (
            <div className="flex justify-between">
              <dt>Discount</dt>
              <dd className="tabular">−{formatMoney(q.discount_total, EXACT)}</dd>
            </div>
          ) : null}
          <div className="flex justify-between">
            <dt>GST</dt>
            <dd className="tabular">{formatMoney(q.tax_total, EXACT)}</dd>
          </div>
          <div className="flex justify-between border-t pt-1 text-base font-semibold">
            <dt>Total ({q.currency})</dt>
            <dd className="tabular">{formatMoney(q.grand_total, EXACT)}</dd>
          </div>
        </dl>

        {q.notes ? (
          <section className="mt-6">
            <p className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">
              Notes
            </p>
            <p className="mt-1 whitespace-pre-line">{q.notes}</p>
          </section>
        ) : null}

        <section className="mt-6 text-xs text-muted-foreground">
          <p>
            Prices are valid until {formatDate(q.valid_until)}. Installation dates are confirmed
            after acceptance.
          </p>
          <p>This quotation is not a tax invoice.</p>
        </section>

        <footer className="mt-12 grid grid-cols-2 gap-8 text-xs">
          <div className="border-t pt-2">Customer signature</div>
          <div className="border-t pt-2 text-right">For Voltline</div>
        </footer>
      </article>
    </>
  );
}
