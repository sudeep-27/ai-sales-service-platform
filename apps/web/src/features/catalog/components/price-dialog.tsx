"use client";

import { useState } from "react";

import { FormField } from "@/components/forms/form-field";
import { useToast } from "@/components/feedback/toaster";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api/errors";
import type { ProductDetail } from "@/lib/api/types";
import { formatMoney } from "@/lib/format";

import { updatePrice } from "../api";

const MONEY = /^\d{1,10}(?:\.\d{1,2})?$/;
const TAX = /^\d{1,3}(?:\.\d{1,2})?$/;

interface PriceDialogProps {
  product: ProductDetail;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSaved: () => void;
}

/** Changes price and tax; every change is kept in the price history. */
export function PriceDialog({ product, open, onOpenChange, onSaved }: PriceDialogProps) {
  const toast = useToast();
  const [price, setPrice] = useState(product.current_price);
  const [tax, setTax] = useState(product.tax_rate);
  const [errors, setErrors] = useState<{ price?: string; tax?: string; form?: string }>({});
  const [saving, setSaving] = useState(false);

  const save = async () => {
    const found: typeof errors = {};
    if (!MONEY.test(price.trim())) found.price = "Enter a price in rupees, e.g. 14500 or 14500.50.";
    if (!TAX.test(tax.trim()) || Number(tax) > 100) found.tax = "Enter a rate between 0 and 100.";
    setErrors(found);
    if (found.price || found.tax) return;
    setSaving(true);
    try {
      await updatePrice(product.id, {
        current_price: price.trim(),
        tax_rate: tax.trim(),
        version: product.version,
      });
      toast.success("Price updated", "Existing quotations keep the price they were sent with.");
      onOpenChange(false);
      onSaved();
    } catch (error) {
      if (error instanceof ApiError && error.code === "VERSION_CONFLICT") {
        setErrors({
          form: "Someone else changed this product. Close this dialog and reload the page.",
        });
      } else {
        setErrors({
          form: error instanceof Error ? error.message : "The price could not be saved.",
        });
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Change price"
      description={`Current price ${formatMoney(product.current_price)} + ${product.tax_rate}% tax.`}
      footer={
        <>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button onClick={save} disabled={saving}>
            {saving ? "Saving…" : "Save price"}
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <FormField label="Price (₹, excl. tax)" required error={errors.price}>
          {(control) => (
            <Input
              {...control}
              inputMode="decimal"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
            />
          )}
        </FormField>
        <FormField label="Tax rate (%)" required error={errors.tax}>
          {(control) => (
            <Input
              {...control}
              inputMode="decimal"
              value={tax}
              onChange={(e) => setTax(e.target.value)}
            />
          )}
        </FormField>
      </div>
      {errors.form ? (
        <p role="alert" className="text-sm font-medium text-danger">
          {errors.form}
        </p>
      ) : null}
    </Dialog>
  );
}
