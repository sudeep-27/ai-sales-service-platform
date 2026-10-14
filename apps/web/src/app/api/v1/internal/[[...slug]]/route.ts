/**
 * Internal job endpoints exist only on the backend and are called by the scheduler
 * with a secret. This route shadows the /api/v1/* rewrite so they are never
 * reachable through the public frontend origin.
 */
function notFound(): Response {
  return Response.json(
    { type: "about:blank", title: "Not Found", status: 404, code: "NOT_FOUND", errors: [] },
    { status: 404, headers: { "content-type": "application/problem+json" } },
  );
}

export const GET = notFound;
export const POST = notFound;
export const PUT = notFound;
export const PATCH = notFound;
export const DELETE = notFound;
