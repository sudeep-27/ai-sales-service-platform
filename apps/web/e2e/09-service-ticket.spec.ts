import { expect, test } from "@playwright/test";

import { dialog, overview, signIn, unique } from "./support";

test.describe("service ticket lifecycle", () => {
  test("customer raises, admin assigns, technician resolves, customer rates, reports update", async ({
    page,
  }) => {
    await signIn(page, "admin");
    const before = await overview(page);

    // The customer raises the ticket in the portal.
    await signIn(page, "customer");
    await page.goto("/app/tickets/new");
    const subject = `CCTV camera offline ${unique()}`;
    await page.getByLabel("What kind of problem?").selectOption({ label: "Not working" });
    await page.getByLabel("Short title").fill(subject);
    await page
      .getByLabel("What is happening?")
      .fill("The gate camera shows no picture since last night.");
    await page.getByRole("button", { name: "Send", exact: true }).click();
    await expect(page).toHaveURL(/\/app\/tickets\/[0-9a-f-]{36}$/);
    const ticketUrl = new URL(page.url()).pathname;

    // The admin assigns a technician.
    await signIn(page, "admin");
    await page.goto(ticketUrl);
    await page.getByRole("button", { name: "Assign", exact: true }).click();
    await dialog(page).getByLabel("Technician").selectOption({ label: "Imran Pasha" });
    await dialog(page).getByRole("button", { name: "Assign", exact: true }).click();
    await expect(page.getByText("Imran Pasha").first()).toBeVisible();

    // The technician starts and resolves it.
    await signIn(page, "tech");
    await page.goto(ticketUrl);
    await page.getByRole("button", { name: "Start work" }).click();
    await expect(page.getByRole("button", { name: "Resolve", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Resolve", exact: true }).click();
    await dialog(page)
      .getByLabel("What was done")
      .fill("Replaced the camera's power adapter and tested the picture.");
    await dialog(page).getByRole("button", { name: "Resolve", exact: true }).click();
    await expect(dialog(page)).toHaveCount(0);
    await expect(page.getByText(/^Resolved /).first()).toBeVisible();

    // The customer rates the job.
    await signIn(page, "customer");
    await page.goto(ticketUrl);
    const feedback = page.locator("section", {
      has: page.getByRole("heading", { name: "Your feedback" }),
    });
    // The stars are labels around visually hidden radios: click the star, as a person would.
    await feedback.locator("label").filter({ hasText: "4 stars: Good" }).click();
    await expect(feedback.getByLabel("4 stars: Good")).toBeChecked();
    const comment = `Fixed the same day ${unique()}`;
    await feedback.getByLabel("Comment (optional)").fill(comment);
    await feedback.getByRole("button", { name: "Send feedback" }).click();
    await expect(page.getByText("Thank you for your feedback").first()).toBeVisible();
    await expect(feedback.getByRole("button", { name: "Send feedback" })).toHaveCount(0);

    // The reports count the rating and show the comment.
    await signIn(page, "admin");
    const after = await overview(page);
    expect(after.feedback.responses).toBe(before.feedback.responses + 1);
    expect(after.feedback.rated_jobs).toBe(before.feedback.rated_jobs + 1);
    await page.goto("/app/reports");
    await expect(page.getByText(comment)).toBeVisible();
  });
});
