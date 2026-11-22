"use client";

import { useEffect, useId, useState } from "react";
import { Search } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { searchProducts } from "@/features/catalog/api";
import type { ProductListItem } from "@/lib/api/types";
import { formatMoney } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { quotationsApi, type CustomerOption } from "../api";

const DEBOUNCE_MS = 300;

function useDebounced(value: string, ms: number): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), ms);
    return () => window.clearTimeout(timer);
  }, [value, ms]);
  return debounced;
}

interface SearchListProps<T> {
  label: string;
  placeholder: string;
  hint: string;
  load: (q: string) => Promise<T[]>;
  minLength: number;
  getKey: (item: T) => string;
  render: (item: T) => React.ReactNode;
  onPick: (item: T) => void;
  invalid?: boolean;
  describedBy?: string;
}

/** A search box with a short result list; each result is a real button (keyboard friendly). */
function SearchList<T>({
  label,
  placeholder,
  hint,
  load,
  minLength,
  getKey,
  render,
  onPick,
  invalid,
  describedBy,
}: SearchListProps<T>) {
  const id = useId();
  const [text, setText] = useState("");
  const q = useDebounced(text.trim(), DEBOUNCE_MS);
  const results = useAsync(() => (q.length >= minLength ? load(q) : Promise.resolve([])), [q]);
  const items = results.data ?? [];

  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      <div className="relative">
        <Search
          aria-hidden
          className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
        />
        <Input
          id={id}
          type="search"
          className="pl-8"
          placeholder={placeholder}
          value={text}
          aria-invalid={invalid ? true : undefined}
          aria-describedby={[`${id}-hint`, describedBy].filter(Boolean).join(" ")}
          onChange={(e) => setText(e.target.value)}
        />
      </div>
      <p id={`${id}-hint`} className="text-xs text-muted-foreground">
        {hint}
      </p>
      {q.length >= minLength ? (
        <div aria-live="polite" className="rounded-md border bg-card">
          {results.status === "loading" && items.length === 0 ? (
            <p className="px-3 py-2 text-sm text-muted-foreground">Searching…</p>
          ) : results.status === "error" ? (
            <p role="alert" className="px-3 py-2 text-sm text-danger">
              Search failed: {results.error?.message}
            </p>
          ) : items.length === 0 ? (
            <p className="px-3 py-2 text-sm text-muted-foreground">No matches.</p>
          ) : (
            <ul className="max-h-64 divide-y overflow-y-auto">
              {items.map((item) => (
                <li key={getKey(item)}>
                  <button
                    type="button"
                    onClick={() => {
                      onPick(item);
                      setText("");
                    }}
                    className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm hover:bg-accent focus-visible:bg-accent focus-visible:outline-none"
                  >
                    {render(item)}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
    </div>
  );
}

export function CustomerPicker({
  value,
  onChange,
  locked,
  error,
}: {
  value: CustomerOption | null;
  onChange: (customer: CustomerOption | null) => void;
  locked: boolean;
  error?: string;
}) {
  const errorId = useId();
  if (value) {
    return (
      <div className="space-y-2">
        <p className="text-sm font-medium">Customer</p>
        <div className="flex items-start justify-between gap-3 rounded-md border bg-secondary/40 px-3 py-2">
          <div className="min-w-0 text-sm">
            <p className="font-medium">{value.full_name}</p>
            <p className="text-xs text-muted-foreground">
              {[value.company_name, value.phone, value.email].filter(Boolean).join(" · ") ||
                "No contact details"}
            </p>
          </div>
          {locked ? null : (
            <Button type="button" variant="ghost" size="sm" onClick={() => onChange(null)}>
              Change
            </Button>
          )}
        </div>
        {locked ? (
          <p className="text-xs text-muted-foreground">
            The customer cannot change once a quotation exists. Create a new quotation instead.
          </p>
        ) : null}
      </div>
    );
  }
  return (
    <div>
      <SearchList<CustomerOption>
        label="Customer"
        placeholder="Name, phone or email…"
        hint="Type at least 2 characters. New customers are added from Leads → New lead."
        minLength={2}
        load={(q) => quotationsApi.searchCustomers(q)}
        getKey={(c) => c.id}
        render={(c) => (
          <>
            <span className="font-medium">{c.full_name}</span>
            <span className="text-xs text-muted-foreground">{c.phone ?? c.email ?? ""}</span>
          </>
        )}
        onPick={onChange}
        invalid={Boolean(error)}
        describedBy={error ? errorId : undefined}
      />
      {error ? (
        <p id={errorId} className="mt-1 text-xs font-medium text-danger">
          {error}
        </p>
      ) : null}
    </div>
  );
}

export function ProductPicker({
  onPick,
  disabled,
}: {
  onPick: (product: ProductListItem) => void;
  disabled: boolean;
}) {
  if (disabled) {
    return (
      <p className="text-sm text-muted-foreground">
        This quotation already has the maximum number of lines.
      </p>
    );
  }
  return (
    <SearchList<ProductListItem>
      label="Add a product"
      placeholder="Product name, SKU or brand…"
      hint="Catalogue prices are shown for reference; the quotation uses the server's price at the moment it is saved."
      minLength={2}
      load={async (q) => (await searchProducts(q)).items}
      getKey={(p) => p.id}
      render={(p) => (
        <>
          <span className="min-w-0">
            <span className="block truncate font-medium">{p.name}</span>
            <span className="font-mono text-xs text-muted-foreground">{p.sku}</span>
          </span>
          <span className="tabular shrink-0 text-xs text-muted-foreground">
            {formatMoney(p.current_price)} + tax
          </span>
        </>
      )}
      onPick={onPick}
    />
  );
}
