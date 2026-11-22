/**
 * Where to send the user after signing in. Only same-site app paths are accepted, so a
 * crafted link such as /login?next=https://evil.example cannot redirect elsewhere.
 */
export const DEFAULT_AFTER_LOGIN = "/app";

export function safeNextPath(next: string | null | undefined): string {
  if (!next) return DEFAULT_AFTER_LOGIN;
  // Must be an absolute path inside the app: "/app" or "/app/...", no scheme, no "//".
  if (!/^\/app(?:[/?#]|$)/.test(next)) return DEFAULT_AFTER_LOGIN;
  if (next.includes("\\") || next.includes("//") || /[\u0000-\u001f]/.test(next))
    return DEFAULT_AFTER_LOGIN;
  return next.slice(0, 500);
}

export function loginUrl(currentPath: string): string {
  const next = safeNextPath(currentPath);
  return next === DEFAULT_AFTER_LOGIN ? "/login" : `/login?next=${encodeURIComponent(next)}`;
}
