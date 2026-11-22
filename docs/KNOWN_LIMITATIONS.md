# Known limitations

An honest list of what the system does not do yet, or does only partly. Started in Prompt 8.2; completed in 8.4 with the results of the engineering checks.

## Web app

| Area | Limitation |
|---|---|
| Account settings | There is no account page: users cannot change their name or password in the app. The API has password-reset endpoints (`/auth/password/forgot`, `/auth/password/reset`) but no web pages for them, and the sign-in page has no "Forgot password" link. |
| User management | Admins can list, add, re-role and deactivate users through the API (`/users`), but there is no web page for it; demo users come from the seed script. |
| Charts | In-house accessible bar/column charts (ADR-041), not Chart.js: no zooming, tooltips or line charts. Every chart has an equivalent table for screen readers. |
| Notifications | Fetched when a page loads and on a timer; there is no push (WebSocket) delivery. |

## Testing

| Area | Limitation |
|---|---|
| End-to-end tests | Run against the Next.js dev server, not a production build, in Chromium only. They pass on the developer machine (22 tests); the CI workflow (`.github/workflows/e2e.yml`) is written but has not run yet, because nothing has been pushed to GitHub. |
