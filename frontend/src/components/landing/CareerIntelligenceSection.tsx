import { useState } from "react";
import { Scale } from "lucide-react";

import { BroadsheetSection, EvidenceStateTag } from "@/components/landing/BroadsheetPrimitives";
import { SAMPLE_CAREER_ROLES } from "@/components/landing/landingData";
import { cn } from "@/lib/utils";

export function CareerIntelligenceSection() {
  const [selectedId, setSelectedId] = useState<string>(SAMPLE_CAREER_ROLES[0].id);

  const activeRole =
    SAMPLE_CAREER_ROLES.find((role) => role.id === selectedId) ?? SAMPLE_CAREER_ROLES[0];

  return (
    <BroadsheetSection
      id="career-intelligence"
      sectionNumber="02"
      sectionCode="CAREER MATCHING"
      heading="Adaptive Career Intelligence for Transparent Role Discovery"
      lead="Discover suitable technology roles, audit required skill levels side by side, isolate weighted competency gaps, and inspect the exact deterministic reasoning behind every recommendation."
      surface="white"
      isSample
    >
      <div className="grid gap-6 lg:grid-cols-[300px_1fr] lg:items-start">
        {/* Compartmentalized Role Syllabus Index — all 6 canonical backend roles */}
        <div className="min-w-0 border-2 border-[#111418] bg-[#F7F4EC]">
          <div className="border-b-2 border-[#111418] bg-[#EFECE3] px-4 py-3">
            <h3 className="font-mono text-xs font-bold tracking-wider text-[#111418] uppercase">
              6 Canonical Career Tracks
            </h3>
          </div>
          <div role="tablist" aria-label="Compare six career roles" className="divide-y divide-[#C7BFB0]">
            {SAMPLE_CAREER_ROLES.map((role, index) => {
              const selected = role.id === activeRole.id;
              return (
                <button
                  key={role.id}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  onClick={() => setSelectedId(role.id)}
                  className={cn(
                    "flex min-h-[52px] w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#0F4C81]",
                    selected
                      ? "bg-[#0F2744] text-[#FFFFFF]"
                      : "bg-[#FFFFFF] text-[#111418] hover:bg-[#EFECE3]",
                  )}
                >
                  <div>
                    <span
                      className={cn(
                        "block font-mono text-xs tabular-nums",
                        selected ? "text-[#93C5FD]" : "text-[#2B323C]",
                      )}
                    >
                      0{index + 1} · {role.category}
                    </span>
                    <span className="block text-sm font-semibold">{role.title}</span>
                  </div>
                  <span
                    className={cn(
                      "font-mono text-sm font-bold tabular-nums",
                      selected ? "text-[#FFFFFF]" : "text-[#0F4C81]",
                    )}
                  >
                    {role.matchScore}%
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Structured Skill Comparison Ledger & Recommendation Rationale */}
        <div className="min-w-0 border-2 border-[#111418] bg-[#FFFFFF]">
          <div className="flex flex-wrap items-center justify-between gap-4 border-b-2 border-[#111418] bg-[#EFECE3] px-5 py-4">
            <div>
              <h3 className="font-editorial text-xl font-bold text-[#111418]">
                {activeRole.title} — Competency Comparison
              </h3>
              <p className="mt-1 text-sm text-[#2B323C]">{activeRole.category}</p>
            </div>
            <div className="flex flex-wrap gap-3 font-mono text-xs tabular-nums">
              <span className="border border-[#111418] bg-[#FFFFFF] px-3 py-1.5 font-semibold text-[#111418]">
                Match: {activeRole.matchScore}%
              </span>
              <span className="border border-[#111418] bg-[#FFFFFF] px-3 py-1.5 font-semibold text-[#0F4C81]">
                Coverage: {activeRole.evidenceCoverage}%
              </span>
            </div>
          </div>

          {/* Transparent Match Weight Breakdown */}
          <div className="grid border-b border-[#111418] bg-[#F7F4EC] sm:grid-cols-3">
            <div className="border-b border-[#C7BFB0] p-4 sm:border-b-0 sm:border-r">
              <p className="font-mono text-xs font-medium text-[#2B323C]">SKILL ALIGNMENT (75%)</p>
              <p className="mt-1 font-editorial text-xl font-bold text-[#111418] tabular-nums">
                {activeRole.skillAlignment} / 100
              </p>
            </div>
            <div className="border-b border-[#C7BFB0] p-4 sm:border-b-0 sm:border-r">
              <p className="font-mono text-xs font-medium text-[#2B323C]">INTEREST OVERLAP (15%)</p>
              <p className="mt-1 font-editorial text-xl font-bold text-[#111418] tabular-nums">
                {activeRole.interestAlignment} / 100
              </p>
            </div>
            <div className="p-4">
              <p className="font-mono text-xs font-medium text-[#2B323C]">GOAL ALIGNMENT (10%)</p>
              <p className="mt-1 font-editorial text-xl font-bold text-[#111418] tabular-nums">
                {activeRole.trajectoryBonus} / 100
              </p>
            </div>
          </div>

          {/* Responsive Comparison Table */}
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-[#111418] bg-[#FFFFFF] font-mono text-xs font-semibold text-[#111418]">
                  <th scope="col" className="px-4 py-3">
                    Skill &amp; Category
                  </th>
                  <th scope="col" className="px-4 py-3 tabular-nums">
                    Required
                  </th>
                  <th scope="col" className="px-4 py-3 tabular-nums">
                    Student
                  </th>
                  <th scope="col" className="px-4 py-3">
                    Evidence State
                  </th>
                  <th scope="col" className="px-4 py-3 tabular-nums">
                    Gap Status
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#C7BFB0] text-sm">
                {activeRole.requirements.map((row) => {
                  const gap =
                    row.currentLevel === null
                      ? null
                      : Math.max(0, Number((row.requiredLevel - row.currentLevel).toFixed(1)));
                  return (
                    <tr key={row.skill} className="align-top">
                      <td className="px-4 py-3">
                        <p className="font-semibold text-[#111418]">{row.skill}</p>
                        <p className="mt-0.5 text-xs text-[#2B323C]">{row.note}</p>
                      </td>
                      <td className="px-4 py-3 font-mono text-sm font-semibold text-[#111418] tabular-nums">
                        {row.requiredLevel.toFixed(1)}
                      </td>
                      <td className="px-4 py-3 font-mono text-sm font-semibold text-[#111418] tabular-nums">
                        {row.currentLevel !== null ? row.currentLevel.toFixed(1) : "—"}
                      </td>
                      <td className="px-4 py-3">
                        <EvidenceStateTag tier={row.evidenceTier} />
                      </td>
                      <td className="px-4 py-3 font-mono text-xs font-semibold tabular-nums">
                        {gap === null ? (
                          <span className="inline-block border border-dashed border-[#434B56] px-2 py-1 text-[#111418]">
                            Needs Diagnostic
                          </span>
                        ) : gap === 0 ? (
                          <span className="inline-block border border-[#14532D] bg-[#DCFCE7] px-2 py-1 text-[#14532D]">
                            Met (+{(row.currentLevel! - row.requiredLevel).toFixed(1)})
                          </span>
                        ) : (
                          <span className="inline-block border border-[#B91C1C] bg-[#FEE2E2] px-2 py-1 text-[#991B1B]">
                            -{gap.toFixed(1)} (Wt {row.weight.toFixed(2)})
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Why Recommended Rationale Panel */}
          <div className="flex items-start gap-3 border-t-2 border-[#111418] bg-[#F7F4EC] px-5 py-4">
            <Scale className="mt-0.5 h-5 w-5 shrink-0 text-[#0F4C81]" aria-hidden="true" />
            <div>
              <h4 className="font-mono text-xs font-bold tracking-wider text-[#111418] uppercase">
                Why This Role Is Recommended
              </h4>
              <p className="mt-1 max-w-[60ch] text-sm leading-relaxed text-[#2B323C]">
                {activeRole.whyRecommended} Match scores measure alignment with documented skills and
                interests—never employment probability.
              </p>
            </div>
          </div>
        </div>
      </div>
    </BroadsheetSection>
  );
}
