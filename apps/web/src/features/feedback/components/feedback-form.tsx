"use client";

import { useId, useState } from "react";

import { useToast } from "@/components/feedback/toaster";
import { Button } from "@/components/ui/button";
import { Label, Textarea } from "@/components/ui/input";
import { ApiError } from "@/lib/api/errors";
import { cn } from "@/lib/utils";

import { feedbackApi, type Feedback, type FeedbackSubject } from "../api";
import {
  MAX_COMMENT,
  RATING_WORDS,
  feedbackProblem,
  stars,
  toFeedbackInput,
} from "../feedback-model";

/** A 1-5 star rating (native radio buttons, so it works with the keyboard and screen
 * readers) with an optional comment. */
export function FeedbackForm({
  subjectType,
  subjectId,
  onDone,
}: {
  subjectType: FeedbackSubject;
  subjectId: string;
  onDone: (feedback: Feedback) => void;
}) {
  const toast = useToast();
  const id = useId();
  const [rating, setRating] = useState<number | null>(null);
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const submit = async () => {
    const problem = feedbackProblem(rating, comment);
    if (problem || rating === null) {
      setError(problem);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const saved = await feedbackApi.submit(
        toFeedbackInput(subjectType, subjectId, rating, comment),
      );
      toast.success("Thank you for your feedback");
      onDone(saved);
    } catch (e) {
      setError(
        e instanceof ApiError || e instanceof Error
          ? e.message
          : "Your feedback could not be sent.",
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <form
      className="space-y-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <fieldset>
        <legend className="text-sm font-medium">How did we do?</legend>
        <div
          className="mt-2 flex gap-1"
          role="radiogroup"
          aria-describedby={error ? `${id}-error` : undefined}
        >
          {[1, 2, 3, 4, 5].map((value) => (
            <label
              key={value}
              className={cn(
                "flex cursor-pointer items-center rounded-md border px-2 py-1 text-sm focus-within:ring-2 focus-within:ring-ring",
                rating !== null && value <= rating ? "border-warning bg-warning-subtle" : "bg-card",
              )}
            >
              <input
                type="radio"
                name={`${id}-rating`}
                value={value}
                checked={rating === value}
                onChange={() => setRating(value)}
                className="sr-only"
              />
              <span aria-hidden>★</span>
              <span className="sr-only">
                {value} {value === 1 ? "star" : "stars"}: {RATING_WORDS[value]}
              </span>
            </label>
          ))}
          {rating !== null ? (
            <span className="ml-2 self-center text-xs text-muted-foreground">
              {RATING_WORDS[rating]}
            </span>
          ) : null}
        </div>
      </fieldset>
      <div className="space-y-1">
        <Label htmlFor={`${id}-comment`}>Comment (optional)</Label>
        <Textarea
          id={`${id}-comment`}
          rows={2}
          maxLength={MAX_COMMENT}
          value={comment}
          onChange={(e) => setComment(e.target.value)}
          placeholder="Anything we should know?"
        />
      </div>
      {error ? (
        <p id={`${id}-error`} role="alert" className="text-sm text-danger">
          {error}
        </p>
      ) : null}
      <Button type="submit" size="sm" disabled={saving}>
        {saving ? "Sending…" : "Send feedback"}
      </Button>
    </form>
  );
}

export function FeedbackSummary({ feedback }: { feedback: Feedback }) {
  return (
    <div className="text-sm">
      <p>
        <span aria-hidden className="text-warning">
          {stars(feedback.rating)}
        </span>{" "}
        <span className="font-medium">
          {feedback.rating} / 5 · {RATING_WORDS[feedback.rating]}
        </span>
      </p>
      {feedback.comment ? <p className="mt-1 text-muted-foreground">“{feedback.comment}”</p> : null}
    </div>
  );
}
