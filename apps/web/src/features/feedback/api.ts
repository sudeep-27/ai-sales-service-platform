/** Customer feedback on finished installations and service tickets (PRD W8). */
import { apiRequest } from "@/lib/api/client";

export type FeedbackSubject = "installation" | "ticket";

export interface Feedback {
  id: string;
  subject_type: FeedbackSubject;
  subject_id: string;
  reference: string;
  rating: number;
  comment: string | null;
  follow_up_required: boolean;
  created_at: string;
}

export interface PendingFeedback {
  subject_type: FeedbackSubject;
  subject_id: string;
  reference: string;
  title: string;
  finished_at: string;
  link: string;
}

export interface FeedbackInput {
  subject_type: FeedbackSubject;
  subject_id: string;
  rating: number;
  comment?: string;
}

export const feedbackApi = {
  submit: (input: FeedbackInput) =>
    apiRequest<Feedback>("/api/v1/feedback", { method: "POST", json: input }),
  pending: () => apiRequest<PendingFeedback[]>("/api/v1/feedback/pending"),
  /** The rating of one job, or null when it has not been rated (404). */
  forSubject: async (type: FeedbackSubject, id: string): Promise<Feedback | null> =>
    apiRequest<Feedback>(`/api/v1/feedback/${type}/${encodeURIComponent(id)}`, {
      allowStatuses: [404],
    }).then((body) => (body && "rating" in body ? body : null)),
};
