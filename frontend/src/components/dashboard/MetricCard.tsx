import type { LucideIcon } from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";

interface MetricCardProps {
  label: string;
  value: string;
  detail: string;
  icon: LucideIcon;
  tone?: "indigo" | "blue" | "emerald" | "amber";
  loading?: boolean;
}

const tones = {
  indigo: "bg-indigo-50 text-indigo-700",
  blue: "bg-blue-50 text-blue-700",
  emerald: "bg-emerald-50 text-emerald-700",
  amber: "bg-amber-50 text-amber-800",
};

export function MetricCard({ label, value, detail, icon: Icon, tone = "indigo", loading = false }: MetricCardProps) {
  return (
    <Card className="h-full">
      <CardContent className="flex h-full items-start justify-between gap-4 p-5">
        <div className="min-w-0">
          <p className="text-sm font-medium text-muted-foreground">{label}</p>
          {loading ? (
            <div className="mt-3 h-8 w-20 animate-pulse rounded-md bg-secondary" aria-label={`Loading ${label.toLowerCase()}`} />
          ) : (
            <p className="mt-2 text-3xl font-semibold tracking-tight text-foreground">{value}</p>
          )}
          <p className="mt-2 text-xs leading-5 text-muted-foreground">{detail}</p>
        </div>
        <div className={`flex size-10 shrink-0 items-center justify-center rounded-xl ${tones[tone]}`}>
          <Icon className="size-5" aria-hidden="true" />
        </div>
      </CardContent>
    </Card>
  );
}
