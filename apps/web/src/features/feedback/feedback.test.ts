import { describe, expect, it } from "vitest";

import {
  MAX_COMMENT,
  RATING_WORDS,
  feedbackProblem,
  stars,
  toFeedbackInput,
} from "./feedback-model";

describe("feedback form", () => {
  it("needs a rating and a comment of reasonable length", () => {
    expect(feedbackProblem(null, "")).toBe("Choose a rating from 1 to 5 stars.");
    expect(feedbackProblem(4, "x".repeat(MAX_COMMENT + 1))).toMatch(/under 1000/);
    expect(feedbackProblem(5, "")).toBeNull();
  });

  it("sends the comment only when there is one", () => {
    expect(toFeedbackInput("ticket", "t1", 5, "  ")).toEqual({
      subject_type: "ticket",
      subject_id: "t1",
      rating: 5,
    });
    expect(toFeedbackInput("installation", "v1", 2, " Late ")).toEqual({
      subject_type: "installation",
      subject_id: "v1",
      rating: 2,
      comment: "Late",
    });
  });

  it("shows stars and words", () => {
    expect(stars(3)).toBe("★★★☆☆");
    expect(RATING_WORDS[1]).toBe("Very poor");
  });
});
