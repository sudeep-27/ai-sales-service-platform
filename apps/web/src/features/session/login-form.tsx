"use client";

import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { CircleAlert, LogIn } from "lucide-react";

import { FormField } from "@/components/forms/form-field";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { login } from "@/lib/api/auth";
import { ApiError } from "@/lib/api/errors";

import { loginErrorMessage, validateLogin, type LoginErrors } from "./login-validation";
import { safeNextPath } from "./redirect";
import { useSessionState } from "./session-provider";

export function LoginForm() {
  const { state, refresh } = useSessionState();
  const router = useRouter();
  const searchParams = useSearchParams();
  const next = safeNextPath(searchParams.get("next"));
  const signedOut = searchParams.get("signed_out") === "1";
  const expired = searchParams.get("expired") === "1";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errors, setErrors] = useState<LoginErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Already signed in (e.g. opened /login in a second tab): go straight to the app.
  useEffect(() => {
    if (state.status === "authenticated") router.replace(next);
  }, [state.status, next, router]);

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const found = validateLogin({ email, password });
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length > 0) return;
    setSubmitting(true);
    try {
      await login(email.trim(), password);
      await refresh();
      router.replace(next);
    } catch (error) {
      setPassword("");
      if (error instanceof ApiError && error.status === 422 && error.fieldErrors.length > 0) {
        const fields = error.fieldErrorMap();
        setErrors({ email: fields.email, password: fields.password });
      } else {
        setFormError(loginErrorMessage(error));
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      {signedOut && !formError ? (
        <p role="status" className="rounded-md bg-secondary px-3 py-2 text-sm">
          You have been signed out.
        </p>
      ) : null}
      {expired && !signedOut && !formError ? (
        <p role="status" className="rounded-md bg-secondary px-3 py-2 text-sm">
          Your session has ended. Please sign in again to continue where you left off.
        </p>
      ) : null}
      {formError ? (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-md bg-danger-subtle px-3 py-2 text-sm text-danger"
        >
          <CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
          <span>{formError}</span>
        </div>
      ) : null}
      <FormField label="Email" required error={errors.email}>
        {(control) => (
          <Input
            {...control}
            type="email"
            autoComplete="username"
            inputMode="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            maxLength={254}
          />
        )}
      </FormField>
      <FormField label="Password" required error={errors.password}>
        {(control) => (
          <Input
            {...control}
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            maxLength={128}
          />
        )}
      </FormField>
      <Button type="submit" className="w-full" disabled={submitting}>
        <LogIn aria-hidden />
        {submitting ? "Signing in…" : "Sign in"}
      </Button>
    </form>
  );
}
