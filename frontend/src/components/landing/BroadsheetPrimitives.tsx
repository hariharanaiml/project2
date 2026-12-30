import type { ReactNode } from "react";
import { Check, Compass, FileQuestion, GitBranch, Layers } from "lucide-react";

import type { EvidenceTier } from "@/components/landing/landingData";
import { cn } from "@/lib/utils";

interface BroadsheetSectionProps {
  id: string;
  sectionNumber: string;
  sectionCode: string;
  heading: string;
  lead?: string;
  surface?: "paper" | "cream" | "white" | "navy";
  isSample?: boolean;
  children: ReactNode;
}

export function BroadsheetSection({
  id,
  sectionNumber,
  sectionCode,
  heading,
  lead,
  surface = "paper",
  isSample = false,
  children,
}: BroadsheetSectionProps) {
  const isDark = surface === "navy";

  const surfaceClasses = {
    paper: "bg-[#F7F4EC] text-[#111418]",
    cream: "bg-[#EFECE3] text-[#111418]",
    white: "bg-[#FFFFFF] text-[#111418]",
    navy: "bg-[#0F2744] text-[#FFFFFF]",
  }[surface];

  const borderRule = isDark ? "border-[#2B4C75]" : "border-[#111418]";
  const subtleRule = isDark ? "border-[#2B4C75]" : "border-[#C7BFB0]";
  const secondaryText = isDark ? "text-[#E2EAF4]" : "text-[#2B323C]";

  return (
    <section
      id={id}
      aria-labelledby={`${id}-heading`}
      className={cn("border-b-2 transition-colors", surfaceClasses, borderRule)}
    >
      <div className="mx-auto max-w-[1280px] px-4 py-14 sm:px-6 lg:px-10 lg:py-20">
        <div className="grid gap-8 lg:grid-cols-[140px_1fr] lg:gap-10">
          {/* Numbered Registrar Index Rail — inline structural column, never a pill above the heading */}
          <div className={cn("min-w-0 border-t-2 pt-3 lg:border-t-0 lg:border-r lg:pr-6", subtleRule)}>
            <div className="flex items-baseline justify-between gap-2 lg:block">
              <span
                className={cn(
                  "block font-mono text-2xl font-semibold tracking-tight tabular-nums sm:text-3xl",
                  isDark ? "text-[#93C5FD]" : "text-[#0F4C81]",
                )}
              >
                {sectionNumber}
              </span>
              <span
                className={cn(
                  "mt-1 block font-mono text-xs font-medium tracking-wider uppercase",
                  secondaryText,
                )}
              >
                {sectionCode}
              </span>
            </div>
            {isSample && (
              <p
                className={cn(
                  "mt-3 inline-block border px-2 py-1 font-mono text-xs leading-snug",
                  isDark
                    ? "border-[#93C5FD] bg-[#16365C] text-[#FFFFFF]"
                    : "border-[#C7BFB0] bg-[#FFFFFF] text-[#111418]",
                )}
              >
                Illustrative Sample
              </p>
            )}
          </div>

          {/* Editorial Content Column */}
          <div className="min-w-0">
            <div className={cn("border-b pb-6", subtleRule)}>
              <h2
                id={`${id}-heading`}
                className={cn(
                  "font-editorial text-2xl font-semibold tracking-[-0.02em] sm:text-3xl lg:text-[2.25rem] lg:leading-[1.15]",
                  isDark ? "text-[#FFFFFF]" : "text-[#111418]",
                )}
              >
                {heading}
              </h2>
              {lead && (
                <p
                  className={cn(
                    "mt-3 max-w-[58ch] text-base leading-relaxed sm:text-[1.0625rem]",
                    secondaryText,
                  )}
                >
                  {lead}
                </p>
              )}
            </div>

            <div className="min-w-0 pt-8">{children}</div>
          </div>
        </div>
      </div>
    </section>
  );
}

const EVIDENCE_STYLES: Record<
  EvidenceTier,
  {
    label: string;
    container: string;
    Icon: typeof Check;
  }
> = {
  assessment_verified: {
    label: "Assessment-Verified",
    container: "border border-solid border-[#14532D] bg-[#DCFCE7] text-[#14532D]",
    Icon: Check,
  },
  project_verified: {
    label: "Project-Verified",
    container: "border border-solid border-[#0F4C81] bg-[#DBEAFE] text-[#0A365C]",
    Icon: Layers,
  },
  github_candidate: {
    label: "GitHub Candidate",
    container: "border border-dashed border-[#1E3A5F] bg-[#EDF2F7] text-[#111418]",
    Icon: GitBranch,
  },
  self_reported: {
    label: "Self-Reported Baseline",
    container: "border border-solid border-[#92400E] bg-[#FEF3C7] text-[#7C2D12]",
    Icon: Compass,
  },
  unknown: {
    label: "Unknown — Not Assessed",
    container: "border border-dashed border-[#434B56] bg-transparent text-[#111418]",
    Icon: FileQuestion,
  },
};

export function EvidenceStateTag({
  tier,
  customLabel,
  className,
}: {
  tier: EvidenceTier;
  customLabel?: string;
  className?: string;
}) {
  const config = EVIDENCE_STYLES[tier];
  const Icon = config.Icon;

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-sm px-2.5 py-1 text-xs font-semibold tracking-tight",
        config.container,
        className,
      )}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{customLabel ?? config.label}</span>
    </span>
  );
}
