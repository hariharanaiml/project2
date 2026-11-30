import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, getApiBaseUrl } from "@/lib/api";
import { fetchLiveness, fetchReadiness, type HealthStatus } from "@/lib/health";

type LoadState = "idle" | "loading" | "success" | "error";

export function SystemPage() {
  const [liveness, setLiveness] = useState<HealthStatus | null>(null);
  const [readiness, setReadiness] = useState<HealthStatus | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setState("loading");
    setError(null);
    try {
      const live = await fetchLiveness();
      setLiveness(live);
      try {
        const ready = await fetchReadiness();
        setReadiness(ready);
      } catch (readyError) {
        if (readyError instanceof ApiError && readyError.body) {
          try {
            setReadiness(JSON.parse(readyError.body) as HealthStatus);
          } catch {
            setReadiness(null);
          }
        }
      }
      setState("success");
    } catch (err) {
      setState("error");
      setError(err instanceof Error ? err.message : "Unable to reach the API");
    }
  }

  useEffect(() => {
    void load();
  }, []);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">System status</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Live checks against the FastAPI process. No placeholder payloads.
          </p>
        </div>
        <Button onClick={() => void load()} disabled={state === "loading"}>
          {state === "loading" ? "Checking…" : "Refresh"}
        </Button>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>API client</CardTitle>
          <CardDescription>Requests go through the shared client in src/lib/api.ts.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p>
            Base URL:{" "}
            <code className="rounded bg-secondary px-1.5 py-0.5">{getApiBaseUrl() || "(same origin / Vite proxy)"}</code>
          </p>
          {error ? <p className="text-destructive">{error}</p> : null}
        </CardContent>
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        <StatusCard title="Liveness" hint="GET /health" data={liveness} />
        <StatusCard title="Readiness" hint="GET /api/v1/health/ready" data={readiness} />
      </div>
    </div>
  );
}

function StatusCard({ title, hint, data }: { title: string; hint: string; data: HealthStatus | null }) {
  const ok = data?.status === "ok";
  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between space-y-0">
        <div>
          <CardTitle>{title}</CardTitle>
          <CardDescription>{hint}</CardDescription>
        </div>
        <Badge variant={ok ? "success" : "warning"}>{data?.status ?? "unknown"}</Badge>
      </CardHeader>
      <CardContent className="space-y-1 text-sm text-muted-foreground">
        <p>Service: {data?.service ?? "—"}</p>
        <p>Environment: {data?.environment ?? "—"}</p>
        {data?.database ? <p>Database: {data.database}</p> : null}
      </CardContent>
    </Card>
  );
}
