import { ApiError } from "@/lib/api/errors";

export interface LoginInput {
  email: string;
  password: string;
}

export type LoginErrors = Partial<Record<keyof LoginInput, string>>;

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** Basic checks before calling the API; the server validates again. */
export function validateLogin(input: LoginInput): LoginErrors {
  const errors: LoginErrors = {};
  const email = input.email.trim();
  if (!email) errors.email = "Enter your email address.";
  else if (!EMAIL.test(email)) errors.email = "Enter a valid email address.";
  if (!input.password) errors.password = "Enter your password.";
  return errors;
}

/** One message per failure type; never reveals whether the email exists. */
export function loginErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "INVALID_CREDENTIALS") return "Incorrect email or password.";
    if (error.status === 429)
      return error.detail ?? "Too many sign-in attempts. Please wait and try again.";
    if (error.code === "NETWORK_ERROR")
      return "Could not reach the server. Check your connection and try again.";
    if (error.code === "CSRF_FAILED")
      return "Your browser blocked this request. Reload the page and try again.";
    if (error.status >= 500) return "The server had a problem. Please try again in a moment.";
    return error.detail ?? error.title;
  }
  return "Something went wrong. Please try again.";
}
