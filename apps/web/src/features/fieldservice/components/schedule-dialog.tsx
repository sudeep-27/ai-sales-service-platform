"use client";

import { useMemo, useState } from "react";

import { FormField } from "@/components/forms/form-field";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Checkbox, Input, Label, Select, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api/errors";
import { todayInputValue } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { useNow } from "@/lib/use-now";

import { visitsApi, type BookingInput, type VisitDetail } from "../api";
import {
  DURATION_OPTIONS,
  formFromWindow,
  toWindow,
  validateSchedule,
  type ScheduleFormErrors,
  type ScheduleFormValues,
} from "../query";

const DAY_MS = 86_400_000;

type Props =
  | {
      mode: "book";
      title: string;
      /** Installations need the address; service and maintenance visits default to the product's site. */
      address: "required" | "optional";
      addressLabel?: string;
      defaults: { siteAddress: string | null; contactPhone: string | null };
      submit: (input: BookingInput) => Promise<unknown>;
      onClose: () => void;
      onSaved: () => void;
    }
  | {
      mode: "reschedule";
      visit: VisitDetail;
      onClose: () => void;
      onSaved: () => void;
    };

/**
 * Book or move a visit (installation, service or maintenance). Technician availability is
 * shown for the chosen window, but the server decides: it refuses any overlapping booking,
 * even a simultaneous one.
 */
export function ScheduleDialog(props: Props) {
  const now = useNow();
  const [values, setValues] = useState<ScheduleFormValues>(() =>
    props.mode === "reschedule"
      ? {
          ...formFromWindow(props.visit.scheduled_start, props.visit.scheduled_end),
          technicianIds: props.visit.technicians.map((t) => t.id),
          siteAddress: props.visit.site_address,
          contactPhone: "",
          instructions: "",
        }
      : {
          date: todayInputValue(new Date(now.getTime() + DAY_MS)),
          time: "10:00",
          durationMinutes: 180,
          technicianIds: [],
          siteAddress: props.defaults.siteAddress ?? "",
          contactPhone: props.defaults.contactPhone ?? "",
          instructions: "",
        },
  );
  const [errors, setErrors] = useState<ScheduleFormErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const set = (patch: Partial<ScheduleFormValues>) => setValues((v) => ({ ...v, ...patch }));

  const slot = useMemo(
    () => toWindow(values.date, values.time, values.durationMinutes),
    [values.date, values.time, values.durationMinutes],
  );
  const excludeVisit = props.mode === "reschedule" ? props.visit.id : undefined;
  const technicians = useAsync(
    () => visitsApi.technicians(slot ? { ...slot, excludeVisit } : undefined),
    [slot?.start ?? null, slot?.end ?? null, excludeVisit ?? null],
  );

  const toggle = (id: string, on: boolean) =>
    set({
      technicianIds: on
        ? [...values.technicianIds, id]
        : values.technicianIds.filter((t) => t !== id),
    });

  const save = async () => {
    const found = validateSchedule(values, now, props.mode, {
      addressRequired: props.mode === "book" && props.address === "required",
    });
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length > 0 || !slot) return;
    setSaving(true);
    try {
      if (props.mode === "book") {
        await props.submit({
          scheduled_start: slot.start,
          scheduled_end: slot.end,
          technician_ids: values.technicianIds,
          site_address: values.siteAddress.trim() || null,
          contact_phone: values.contactPhone.trim() || null,
          instructions: values.instructions.trim() || null,
        });
      } else {
        await visitsApi.reschedule(props.visit.id, {
          version: props.visit.version,
          scheduled_start: slot.start,
          scheduled_end: slot.end,
          technician_ids: values.technicianIds,
        });
      }
      props.onSaved();
    } catch (error) {
      setSaving(false);
      if (error instanceof ApiError) {
        if (error.code === "TECHNICIAN_UNAVAILABLE" || error.code === "INVALID_TECHNICIAN") {
          setErrors({ technicianIds: error.message });
          technicians.reload();
        } else if (error.code.startsWith("VISIT_TOO") || error.code === "VISIT_IN_PAST") {
          setErrors({ time: error.message });
        } else if (error.code === "SITE_ADDRESS_REQUIRED") {
          setErrors({ siteAddress: error.message });
        } else {
          setFormError(error.message);
        }
      } else {
        setFormError(error instanceof Error ? error.message : "The visit could not be saved.");
      }
    }
  };

  const title =
    props.mode === "book" ? props.title : `Move visit ${props.visit.appointment_number}`;
  const addressRequired = props.mode === "book" && props.address === "required";

  return (
    <Dialog
      open
      onOpenChange={(open) => (open ? undefined : props.onClose())}
      title={title}
      description="Times are Indian Standard Time. The customer and the technicians are notified."
      className="max-w-2xl"
      footer={
        <>
          <Button variant="outline" onClick={props.onClose}>
            Cancel
          </Button>
          <Button onClick={save} disabled={saving}>
            {saving ? "Saving…" : props.mode === "book" ? "Book visit" : "Save new time"}
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-3">
        <FormField label="Day" required error={errors.date}>
          {(control) => (
            <Input
              {...control}
              type="date"
              min={todayInputValue(now)}
              value={values.date}
              onChange={(e) => set({ date: e.target.value })}
            />
          )}
        </FormField>
        <FormField label="Start time" required error={errors.time}>
          {(control) => (
            <Input
              {...control}
              type="time"
              step={900}
              value={values.time}
              onChange={(e) => set({ time: e.target.value })}
            />
          )}
        </FormField>
        <FormField label="Length" required error={errors.durationMinutes}>
          {(control) => (
            <Select
              {...control}
              value={String(values.durationMinutes)}
              onChange={(e) => set({ durationMinutes: Number(e.target.value) })}
            >
              {DURATION_OPTIONS.map((d) => (
                <option key={d.minutes} value={d.minutes}>
                  {d.label}
                </option>
              ))}
            </Select>
          )}
        </FormField>
      </div>

      <fieldset
        className="space-y-2"
        aria-describedby={errors.technicianIds ? "crew-error" : undefined}
      >
        <legend className="text-sm font-medium">
          Technicians{" "}
          <span className="text-danger" aria-hidden>
            *
          </span>
        </legend>
        {technicians.data === undefined ? (
          technicians.status === "error" ? (
            <p className="text-sm text-danger">
              Could not load technicians. {technicians.error?.message}
            </p>
          ) : (
            <Skeleton className="h-16" />
          )
        ) : technicians.data.length === 0 ? (
          <p className="text-sm text-muted-foreground">No active technician accounts yet.</p>
        ) : (
          <ul className="grid gap-2 sm:grid-cols-2">
            {technicians.data.map((t) => {
              const id = `crew-${t.id}`;
              return (
                <li
                  key={t.id}
                  className="flex items-center justify-between gap-2 rounded-md border px-3 py-2"
                >
                  <span className="flex items-center gap-2">
                    <Checkbox
                      id={id}
                      checked={values.technicianIds.includes(t.id)}
                      onChange={(e) => toggle(t.id, e.target.checked)}
                    />
                    <Label htmlFor={id} className="font-normal">
                      {t.full_name}
                    </Label>
                  </span>
                  {t.busy === true ? (
                    <Badge variant="warning">Booked then</Badge>
                  ) : t.busy === false ? (
                    <Badge variant="success">Free</Badge>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
        {errors.technicianIds ? (
          <p id="crew-error" className="text-xs font-medium text-danger">
            {errors.technicianIds}
          </p>
        ) : null}
      </fieldset>

      {props.mode === "book" ? (
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField
            label={props.addressLabel ?? "Installation address"}
            required={addressRequired}
            error={errors.siteAddress}
            hint={
              addressRequired
                ? undefined
                : "Leave blank to use the address where the product is installed."
            }
            className="sm:col-span-2"
          >
            {(control) => (
              <Textarea
                {...control}
                rows={2}
                maxLength={300}
                value={values.siteAddress}
                onChange={(e) => set({ siteAddress: e.target.value })}
              />
            )}
          </FormField>
          <FormField
            label="Contact phone on site"
            error={errors.contactPhone}
            hint="If different from the customer's number."
          >
            {(control) => (
              <Input
                {...control}
                inputMode="tel"
                autoComplete="off"
                value={values.contactPhone}
                onChange={(e) => set({ contactPhone: e.target.value })}
              />
            )}
          </FormField>
          <FormField
            label="Notes for the crew"
            error={errors.instructions}
            hint="Not shown to the customer."
          >
            {(control) => (
              <Textarea
                {...control}
                rows={2}
                maxLength={1000}
                value={values.instructions}
                onChange={(e) => set({ instructions: e.target.value })}
              />
            )}
          </FormField>
        </div>
      ) : null}

      {formError ? (
        <p role="alert" className="text-sm font-medium text-danger">
          {formError}
        </p>
      ) : null}
    </Dialog>
  );
}
