"use client";

import { useState } from "react";
import { LoaderCircle } from "lucide-react";

import { useToast } from "@/components/feedback/toaster";
import { FormField } from "@/components/forms/form-field";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input, Select, Textarea } from "@/components/ui/input";
import { fromDateInputValue, todayInputValue, toDateInputValue } from "@/lib/format";
import { useNow } from "@/lib/use-now";

import { useLeadsRepository } from "../leads-provider";
import { LEAD_STATUSES, LEAD_STATUS_LABELS, LEAD_TRANSITIONS, isOpen, type Lead } from "../types";
import {
  type FieldErrors,
  type StatusFormField,
  type StatusFormValues,
  validateStatusChange,
} from "../validation";

interface StatusDialogProps {
  lead: Lead;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function StatusDialog({ lead, open, onOpenChange }: StatusDialogProps) {
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Change lead status"
      description={`${lead.customerName} is currently “${LEAD_STATUS_LABELS[lead.status]}”.`}
    >
      {/* Remount the form each time the dialog opens so it starts fresh. */}
      {open ? <StatusForm lead={lead} onDone={() => onOpenChange(false)} /> : null}
    </Dialog>
  );
}

function StatusForm({ lead, onDone }: { lead: Lead; onDone: () => void }) {
  const repository = useLeadsRepository();
  const toast = useToast();
  const today = todayInputValue(useNow());
  const [values, setValues] = useState<StatusFormValues>({
    status: "",
    lostReason: "",
    nextFollowUpDate:
      toDateInputValue(lead.nextFollowUpAt) >= today ? toDateInputValue(lead.nextFollowUpAt) : "",
    note: "",
  });
  const [errors, setErrors] = useState<FieldErrors<StatusFormField>>({});
  const [saving, setSaving] = useState(false);
  const set = (field: StatusFormField, value: string) => {
    setValues((prev) => ({ ...prev, [field]: value }));
    setErrors((prev) => ({ ...prev, [field]: undefined }));
  };

  const target = values.status;
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const result = validateStatusChange(values, lead.status, today, fromDateInputValue);
    if (!result.ok) {
      setErrors(result.errors);
      return;
    }
    setSaving(true);
    try {
      await repository.changeStatus(lead.id, result.value);
      toast.success(
        "Status updated",
        `${lead.customerName} → ${LEAD_STATUS_LABELS[result.value.status]}`,
      );
      onDone();
    } catch (error) {
      toast.error(
        "Could not update the status",
        error instanceof Error ? error.message : undefined,
      );
      setSaving(false);
    }
  };

  return (
    <form noValidate onSubmit={submit} className="space-y-4">
      <FormField label="New status" required error={errors.status}>
        {(field) => (
          <Select {...field} value={values.status} onChange={(e) => set("status", e.target.value)}>
            <option value="">Choose a status…</option>
            {LEAD_TRANSITIONS[lead.status].map((s) => (
              <option key={s} value={s}>
                {LEAD_STATUS_LABELS[s]}
              </option>
            ))}
          </Select>
        )}
      </FormField>

      {target === "lost" ? (
        <FormField label="Why was it lost?" required error={errors.lostReason}>
          {(field) => (
            <Input
              {...field}
              placeholder="e.g. Chose a cheaper competitor"
              value={values.lostReason}
              onChange={(e) => set("lostReason", e.target.value)}
            />
          )}
        </FormField>
      ) : null}

      {target !== "" &&
      (LEAD_STATUSES as readonly string[]).includes(target) &&
      isOpen(target as Lead["status"]) ? (
        <FormField label="Next follow-up" required error={errors.nextFollowUpDate}>
          {(field) => (
            <Input
              {...field}
              type="date"
              min={today}
              value={values.nextFollowUpDate}
              onChange={(e) => set("nextFollowUpDate", e.target.value)}
            />
          )}
        </FormField>
      ) : null}

      <FormField label="Note" error={errors.note}>
        {(field) => (
          <Textarea
            {...field}
            rows={2}
            value={values.note}
            onChange={(e) => set("note", e.target.value)}
          />
        )}
      </FormField>

      {target === "lost" ? (
        <p className="rounded-md bg-secondary px-3 py-2 text-xs text-muted-foreground">
          Closing a lead clears its follow-up date and stops new activity from being logged. You can
          reopen it later.
        </p>
      ) : (
        <p className="text-xs text-muted-foreground">
          “Won” is not in this list: a lead is won automatically when the customer accepts one of
          its quotations.
        </p>
      )}

      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <Button type="button" variant="outline" onClick={onDone}>
          Cancel
        </Button>
        <Button
          type="submit"
          variant={target === "lost" ? "destructive" : "default"}
          disabled={saving}
        >
          {saving ? <LoaderCircle aria-hidden className="animate-spin" /> : null}
          {target === "lost" ? "Mark as lost" : "Update status"}
        </Button>
      </div>
    </form>
  );
}
