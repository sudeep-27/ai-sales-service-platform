"use client";

import { useState } from "react";

import { FormField } from "@/components/forms/form-field";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/input";

/** Confirm a consequential action that needs a short written reason (kept in the record). */
export function ReasonDialog({
  title,
  description,
  confirmLabel,
  hint,
  onClose,
  onConfirm,
  keepLabel = "Keep it",
  tone = "destructive",
  fieldLabel = "Reason",
}: {
  title: string;
  description: string;
  confirmLabel: string;
  hint: string;
  onClose: () => void;
  onConfirm: (reason: string) => Promise<void>;
  keepLabel?: string;
  tone?: "destructive" | "default";
  fieldLabel?: string;
}) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | undefined>(undefined);
  const [saving, setSaving] = useState(false);
  const submit = async () => {
    const trimmed = reason.trim();
    if (trimmed.length < 3) {
      setError(`Please write a few words (at least 3 characters).`);
      return;
    }
    setError(undefined);
    setSaving(true);
    try {
      await onConfirm(trimmed);
    } catch (e) {
      setSaving(false);
      setError(e instanceof Error ? e.message : "That did not work. Please try again.");
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => (open ? undefined : onClose())}
      title={title}
      description={description}
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            {keepLabel}
          </Button>
          <Button variant={tone} disabled={saving} onClick={submit}>
            {saving ? "Saving…" : confirmLabel}
          </Button>
        </>
      }
    >
      <FormField label={fieldLabel} required error={error} hint={hint}>
        {(control) => (
          <Textarea
            {...control}
            rows={3}
            maxLength={500}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        )}
      </FormField>
    </Dialog>
  );
}
