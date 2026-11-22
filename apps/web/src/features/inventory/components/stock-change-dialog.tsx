"use client";

import { useState } from "react";

import { FormField } from "@/components/forms/form-field";
import { useToast } from "@/components/feedback/toaster";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input, Select } from "@/components/ui/input";
import { ApiError } from "@/lib/api/errors";
import type { StockLocation } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";

import { adjustStock, receiveStock } from "../api";
import { validateStockChange, type StockChangeDraft } from "../query";

export interface StockTarget {
  productId: string;
  name: string;
  sku: string;
  /** Available units per location id, to show what can be removed. */
  availableByLocation: Record<string, number>;
}

interface StockChangeDialogProps {
  kind: "receipt" | "adjustment";
  target: StockTarget;
  locations: StockLocation[];
  onClose: () => void;
  onSaved: () => void;
}

export function StockChangeDialog({
  kind,
  target,
  locations,
  onClose,
  onSaved,
}: StockChangeDialogProps) {
  const toast = useToast();
  const [draft, setDraft] = useState<StockChangeDraft>({
    locationId: locations[0]?.id ?? "",
    quantity: "",
    reason: "",
  });
  const [errors, setErrors] = useState<Partial<Record<keyof StockChangeDraft, string>>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const available = target.availableByLocation[draft.locationId] ?? 0;

  const save = async () => {
    const found = validateStockChange(kind, draft);
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length > 0) return;
    setSaving(true);
    const change = {
      product_id: target.productId,
      location_id: draft.locationId,
      quantity: Number(draft.quantity.trim()),
      reason: draft.reason.trim() || null,
    };
    try {
      await (kind === "receipt" ? receiveStock(change) : adjustStock(change));
      toast.success(
        kind === "receipt" ? "Stock received" : "Stock adjusted",
        `${target.sku} updated.`,
      );
      onSaved();
    } catch (error) {
      setFormError(
        error instanceof ApiError
          ? (error.detail ?? error.title)
          : "The change could not be saved.",
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => (open ? undefined : onClose())}
      title={kind === "receipt" ? "Receive stock" : "Adjust stock"}
      description={`${target.name} · ${target.sku}`}
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={save} disabled={saving}>
            {saving ? "Saving…" : kind === "receipt" ? "Receive" : "Save adjustment"}
          </Button>
        </>
      }
    >
      <div className="grid gap-4">
        {formError ? (
          <p role="alert" className="rounded-md bg-danger-subtle px-3 py-2 text-sm text-danger">
            {formError}
          </p>
        ) : null}
        <FormField label="Location" required error={errors.locationId}>
          {(control) => (
            <Select
              {...control}
              value={draft.locationId}
              onChange={(e) => setDraft({ ...draft, locationId: e.target.value })}
            >
              {locations.map((location) => (
                <option key={location.id} value={location.id}>
                  {location.name}
                  {location.type === "van" ? " (van)" : ""}
                </option>
              ))}
            </Select>
          )}
        </FormField>
        <FormField
          label={kind === "receipt" ? "Units received" : "Change in units"}
          required
          error={errors.quantity}
          hint={
            kind === "adjustment"
              ? `Use a negative number to remove. ${formatNumber(available)} unreserved here.`
              : undefined
          }
        >
          {(control) => (
            <Input
              {...control}
              inputMode="numeric"
              value={draft.quantity}
              onChange={(e) => setDraft({ ...draft, quantity: e.target.value })}
            />
          )}
        </FormField>
        <FormField
          label="Reason"
          required={kind === "adjustment"}
          error={errors.reason}
          hint={
            kind === "receipt"
              ? "e.g. supplier invoice number"
              : "e.g. damaged in transit, stock count"
          }
        >
          {(control) => (
            <Input
              {...control}
              maxLength={300}
              value={draft.reason}
              onChange={(e) => setDraft({ ...draft, reason: e.target.value })}
            />
          )}
        </FormField>
      </div>
    </Dialog>
  );
}
