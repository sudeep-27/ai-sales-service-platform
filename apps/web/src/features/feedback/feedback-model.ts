/** Pure helpers for the feedback form (tested in feedback.test.ts). */
import type { FeedbackInput, FeedbackSubject } from "./api";

export const MAX_COMMENT = 1000;

export const RATING_WORDS: Record<number, string> = {
  1: "Very poor",
  2: "Poor",
  3: "Okay",
  4: "Good",
  5: "Excellent",
};

export function feedbackProblem(rating: number | null, comment: string): string | null {
  if (rating === null) return "Choose a rating from 1 to 5 stars.";
  if (comment.trim().length > MAX_COMMENT)
    return `Keep the comment under ${MAX_COMMENT} characters.`;
  return null;
}

export function toFeedbackInput(
  subjectType: FeedbackSubject,
  subjectId: string,
  rating: number,
  comment: string,
): FeedbackInput {
  const text = comment.trim();
  return {
    subject_type: subjectType,
    subject_id: subjectId,
    rating,
    ...(text ? { comment: text } : {}),
  };
}

export function stars(rating: number): string {
  return "★".repeat(rating) + "☆".repeat(5 - rating);
}
