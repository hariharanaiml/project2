import { CheckCircle2, ExternalLink, HelpCircle, Sparkles } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { RoadmapResource } from "@/types/roadmap";

export function getSafeExternalUrl(rawUrl: string | null | undefined): string | null {
  if (!rawUrl) return null;
  try {
    const parsed = new URL(rawUrl.trim());
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

export function getResourceVerificationMeta(resource: RoadmapResource): {
  status: "verified" | "suggested" | "unverified";
  label: string;
  variant: "success" | "default" | "warning";
} {
  // Never label a resource verified unless explicitly confirmed by backend
  if (resource.verification_status === "verified" || (resource.is_verified && resource.verification_status !== "suggested" && resource.verification_status !== "unverified")) {
    return { status: "verified", label: "Verified", variant: "success" };
  }
  if (resource.verification_status === "suggested") {
    return { status: "suggested", label: "Suggested", variant: "default" };
  }
  return { status: "unverified", label: "Unverified", variant: "warning" };
}

export function ResourceCard({ resource }: { resource: RoadmapResource }) {
  const meta = getResourceVerificationMeta(resource);
  const safeUrl = getSafeExternalUrl(resource.url);

  return (
    <div className="flex flex-col justify-between space-y-2 rounded-xl border border-white/5 bg-secondary/30 p-3.5 text-xs">
      <div className="space-y-1.5">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <span className="font-semibold text-foreground leading-snug">{resource.title}</span>
          <div className="flex items-center gap-1.5 shrink-0">
            <Badge variant={meta.variant} className="gap-1 text-[10px]">
              {meta.status === "verified" ? (
                <CheckCircle2 className="h-2.5 w-2.5" />
              ) : meta.status === "suggested" ? (
                <Sparkles className="h-2.5 w-2.5" />
              ) : (
                <HelpCircle className="h-2.5 w-2.5" />
              )}
              {meta.label}
            </Badge>
            <Badge variant="outline" className="text-[10px] capitalize">
              {resource.resource_type.replace(/_/g, " ")}
            </Badge>
          </div>
        </div>

        <p className="text-[11px] leading-relaxed text-muted-foreground">{resource.description}</p>
      </div>

      <div className="pt-1">
        {safeUrl ? (
          <a
            href={safeUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 text-[11px] font-medium text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded"
          >
            Open {resource.resource_type === "documentation" ? "Documentation" : "Resource"}
            <ExternalLink className="h-3 w-3" />
          </a>
        ) : (
          <span className="text-[11px] italic text-muted-foreground">
            {resource.url ? "External URL unavailable (invalid link format)" : "No external URL provided"}
          </span>
        )}
      </div>
    </div>
  );
}
