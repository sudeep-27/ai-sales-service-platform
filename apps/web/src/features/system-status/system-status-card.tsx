import { StatusBadge } from "@/components/domain/status-badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError } from "@/lib/api/errors";
import { getReadiness } from "@/lib/api/health";
import type { ReadinessResponse } from "@/lib/api/types";

type Result = { ok: true; data: ReadinessResponse } | { ok: false; error: ApiError };

async function loadReadiness(): Promise<Result> {
  try {
    return { ok: true, data: await getReadiness() };
  } catch (error) {
    if (error instanceof ApiError) {
      return { ok: false, error };
    }
    throw error; // unexpected: let the route error boundary handle it
  }
}

/** Server component: shows live backend + database status through the real API. */
export async function SystemStatusCard() {
  const result = await loadReadiness();

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between gap-3">
          <CardTitle>System status</CardTitle>
          <StatusBadge status={result.ok ? result.data.status : "error"} />
        </div>
        <CardDescription>
          Live check of the API and database behind this deployment.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {result.ok ? (
          <dl className="grid grid-cols-[auto_1fr_auto] items-center gap-x-4 gap-y-3 text-sm">
            <dt className="text-muted-foreground">Database</dt>
            <dd className="tabular text-muted-foreground">
              {result.data.checks.database.latency_ms !== null
                ? `${result.data.checks.database.latency_ms} ms`
                : (result.data.checks.database.detail ?? "")}
            </dd>
            <dd>
              <StatusBadge status={result.data.checks.database.status} />
            </dd>
            <dt className="text-muted-foreground">Migrations</dt>
            <dd className="font-mono text-xs text-muted-foreground">
              {result.data.checks.migrations.current_revision ??
                result.data.checks.migrations.detail ??
                "—"}
            </dd>
            <dd>
              <StatusBadge status={result.data.checks.migrations.status} />
            </dd>
          </dl>
        ) : (
          <div role="alert" className="space-y-1 text-sm">
            <p className="font-medium text-danger">The API could not be reached.</p>
            <p className="text-muted-foreground">{result.error.message}</p>
            {result.error.requestId ? (
              <p className="font-mono text-xs text-muted-foreground">
                Request ID: {result.error.requestId}
              </p>
            ) : null}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
