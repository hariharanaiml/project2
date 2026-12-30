import { useState } from "react";
import { ArrowRight, CheckSquare, RefreshCw, ShieldAlert } from "lucide-react";

import { BroadsheetSection, EvidenceStateTag } from "@/components/landing/BroadsheetPrimitives";
import { EVIDENCE_STATE_SPECS, ROADMAP_PHASES_SAMPLE } from "@/components/landing/landingData";
import { cn } from "@/lib/utils";

export function SkillPassportSection() {
  const [promoteSql, setPromoteSql] = useState(false);

  return (
    <BroadsheetSection
      id="skill-passport"
      sectionNumber="03"
      sectionCode="SKILL PASSPORT"
      heading="Evidence-Based Skill Passport Without False Precision"
      lead="Every skill record declares how competency was established. Verified assessments and project rubrics elevate trust, candidate repository signals remain provisional, and unassessed gaps stay explicitly blank."
      surface="cream"
      isSample
    >
      <div className="space-y-8">
        {/* Five-Tier Ledger Specification */}
        <div className="border-2 border-[#111418] bg-[#FFFFFF]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b-2 border-[#111418] bg-[#EFECE3] px-5 py-3">
            <h3 className="font-editorial text-lg font-bold text-[#111418]">
              Evidence Verification Ledger (5 Canonical States)
            </h3>
            <span className="font-mono text-xs font-medium text-[#2B323C]">
              MISSING EVIDENCE ≠ ZERO PROFICIENCY
            </span>
          </div>

          <div className="divide-y divide-[#C7BFB0]">
            {EVIDENCE_STATE_SPECS.map((item) => (
              <div
                key={item.tier}
                className="grid gap-4 p-4 sm:grid-cols-[90px_220px_1fr_140px] sm:items-center sm:px-5"
              >
                <div className="font-mono text-xs font-bold text-[#0F4C81]">{item.code}</div>

                <div>
                  <EvidenceStateTag tier={item.tier} />
                  <p className="mt-1.5 text-sm font-semibold text-[#111418]">{item.exampleSkill}</p>
                </div>

                <div>
                  <p className="text-sm font-medium text-[#111418]">{item.trustBasis}</p>
                  <p className="mt-0.5 text-xs text-[#2B323C]">{item.treatmentNote}</p>
                </div>

                <div className="sm:text-right">
                  {item.tier === "unknown" ? (
                    <span className="inline-block border border-dashed border-[#434B56] px-2.5 py-1 font-mono text-sm font-bold text-[#111418]">
                      — / 5.0
                    </span>
                  ) : (
                    <span className="font-mono text-base font-bold text-[#111418] tabular-nums">
                      {item.scoreDisplay}
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Interactive Promotion Contrast Demonstration */}
        <div className="grid gap-6 border-2 border-[#111418] bg-[#FFFFFF] p-5 lg:grid-cols-[1.1fr_0.9fr] lg:items-center">
          <div>
            <h3 className="font-editorial text-xl font-bold text-[#111418]">
              Inspect How Verification Changes a Skill Record
            </h3>
            <p className="mt-2 max-w-[60ch] text-sm leading-relaxed text-[#2B323C]">
              Toggle a graded SQL assessment result to see PostgreSQL move from provisional GitHub
              candidate signal to Assessment-Verified—while untouched Container Orchestration remains
              strictly <strong>Unknown</strong>.
            </p>
            <button
              type="button"
              onClick={() => setPromoteSql((prev) => !prev)}
              className="mt-4 inline-flex min-h-[44px] items-center gap-2 border-2 border-[#111418] bg-[#0F4C81] px-4 py-2 text-sm font-semibold text-[#FFFFFF] transition-colors hover:bg-[#0A365C] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F4C81]"
            >
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              {promoteSql ? "Revert to Candidate Signal" : "Apply Passing SQL Assessment (4.1 / 5.0)"}
            </button>
          </div>

          <div className="grid gap-3 border border-[#111418] bg-[#F7F4EC] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border border-[#111418] bg-[#FFFFFF] p-3">
              <div>
                <p className="text-sm font-semibold text-[#111418]">PostgreSQL &amp; Indexing</p>
                <p className="font-mono text-xs text-[#2B323C] tabular-nums">
                  {promoteSql ? "4.1 / 5.0 · Graded Exam" : "2.3 / 5.0* · Repo Migrations"}
                </p>
              </div>
              <EvidenceStateTag tier={promoteSql ? "assessment_verified" : "github_candidate"} />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border border-dashed border-[#434B56] bg-[#FFFFFF] p-3">
              <div>
                <p className="text-sm font-semibold text-[#111418]">Container Orchestration</p>
                <p className="font-mono text-xs text-[#2B323C]">
                  — · Never defaulted to 0.0%
                </p>
              </div>
              <EvidenceStateTag tier="unknown" />
            </div>
          </div>
        </div>
      </div>
    </BroadsheetSection>
  );
}

export function AdaptiveRoadmapSection() {
  const [weeklyHours, setWeeklyHours] = useState<8 | 15>(15);
  const [sqlVerified, setSqlVerified] = useState<boolean>(false);

  const totalHours = ROADMAP_PHASES_SAMPLE.reduce((sum, phase) => {
    return (
      sum +
      phase.tasks.reduce((tSum, task) => {
        if (sqlVerified && task.adaptiveDoneWhenAssessed) return tSum;
        return tSum + task.hours;
      }, 0)
    );
  }, 0);

  const estimatedWeeks = Math.max(1, Math.ceil(totalHours / weeklyHours));

  return (
    <BroadsheetSection
      id="learning-roadmap"
      sectionNumber="04"
      sectionCode="ADAPTIVE SYLLABUS"
      heading="Time-Budgeted Learning Roadmaps That Adapt to Verified Evidence"
      lead="Weekly capacity and weighted skill gaps generate ordered learning phases. When new assessment results arrive, mastered tasks resolve automatically and effort reallocates to open gaps."
      surface="paper"
      isSample
    >
      {/* Syllabus Controls Bar */}
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4 border-2 border-[#111418] bg-[#FFFFFF] p-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="mr-1 font-mono text-xs font-bold text-[#111418]">WEEKLY BUDGET:</span>
          {([8, 15] as const).map((hrs) => (
            <button
              key={hrs}
              type="button"
              aria-pressed={weeklyHours === hrs}
              onClick={() => setWeeklyHours(hrs)}
              className={cn(
                "min-h-[44px] border border-[#111418] px-4 py-2 font-mono text-xs font-semibold transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F4C81]",
                weeklyHours === hrs
                  ? "bg-[#0F2744] text-[#FFFFFF]"
                  : "bg-[#F7F4EC] text-[#111418] hover:bg-[#EFECE3]",
              )}
            >
              {hrs} hrs / week
            </button>
          ))}

          <button
            type="button"
            aria-pressed={sqlVerified}
            onClick={() => setSqlVerified((prev) => !prev)}
            className={cn(
              "min-h-[44px] border border-[#111418] px-4 py-2 text-xs font-semibold transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F4C81]",
              sqlVerified
                ? "bg-[#14532D] text-[#FFFFFF]"
                : "bg-[#FFFFFF] text-[#111418] hover:bg-[#EFECE3]",
            )}
          >
            {sqlVerified ? "SQL Assessment Verified ✓" : "Simulate New SQL Assessment"}
          </button>
        </div>

        <div className="flex items-center gap-4 font-mono text-xs tabular-nums">
          <span className="text-[#2B323C]">
            REMAINING WORKLOAD: <strong className="text-[#111418]">{totalHours} hrs</strong>
          </span>
          <span className="border border-[#111418] bg-[#EFECE3] px-3 py-1.5 font-bold text-[#0F4C81]">
            EST. HORIZON: {estimatedWeeks} WEEKS
          </span>
        </div>
      </div>

      {/* Ordered Academic Timeline / Syllabus Schedule */}
      <div className="space-y-4">
        {ROADMAP_PHASES_SAMPLE.map((phase) => {
          const activeHours = phase.tasks.reduce(
            (sum, t) => sum + (sqlVerified && t.adaptiveDoneWhenAssessed ? 0 : t.hours),
            0,
          );
          const phaseWeeks = Math.max(1, Math.ceil(activeHours / weeklyHours));

          return (
            <div key={phase.phaseCode} className="border-2 border-[#111418] bg-[#FFFFFF]">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#111418] bg-[#EFECE3] px-5 py-3">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="bg-[#111418] px-2.5 py-1 font-mono text-xs font-bold text-[#FFFFFF]">
                    {phase.phaseCode}
                  </span>
                  <h3 className="font-editorial text-lg font-bold text-[#111418]">{phase.title}</h3>
                </div>
                <div className="flex flex-wrap items-center gap-3 font-mono text-xs tabular-nums text-[#2B323C]">
                  <span>{phase.focusSkill}</span>
                  <span className="border border-[#111418] bg-[#FFFFFF] px-2.5 py-1 font-semibold text-[#111418]">
                    {activeHours} hrs · ~{phaseWeeks} wk
                  </span>
                </div>
              </div>

              <div className="divide-y divide-[#C7BFB0]">
                {phase.tasks.map((task) => {
                  const adaptedDone = Boolean(sqlVerified && task.adaptiveDoneWhenAssessed);
                  return (
                    <div
                      key={task.title}
                      className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5"
                    >
                      <div className="flex items-start gap-3">
                        {adaptedDone ? (
                          <CheckSquare
                            className="mt-0.5 h-4 w-4 shrink-0 text-[#14532D]"
                            aria-hidden="true"
                          />
                        ) : (
                          <ArrowRight
                            className="mt-0.5 h-4 w-4 shrink-0 text-[#0F4C81]"
                            aria-hidden="true"
                          />
                        )}
                        <div>
                          <p
                            className={cn(
                              "text-sm font-semibold",
                              adaptedDone ? "text-[#14532D] line-through" : "text-[#111418]",
                            )}
                          >
                            {task.title}
                          </p>
                          {adaptedDone && (
                            <p className="mt-0.5 text-xs font-medium text-[#14532D]">
                              Resolved automatically after verified assessment evidence updated skill gap.
                            </p>
                          )}
                        </div>
                      </div>

                      <div className="flex items-center gap-2 font-mono text-xs tabular-nums">
                        <span
                          className={cn(
                            "border px-2 py-1 font-semibold",
                            adaptedDone
                              ? "border-[#14532D] bg-[#DCFCE7] text-[#14532D]"
                              : "border-[#C7BFB0] bg-[#F7F4EC] text-[#111418]",
                          )}
                        >
                          {adaptedDone ? "Adapted: Complete" : task.priority}
                        </span>
                        <span className="text-[#2B323C]">{task.hours}h</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>

      <div className="mt-4 flex items-center gap-2 text-xs font-medium text-[#2B323C]">
        <ShieldAlert className="h-4 w-4 text-[#0F4C81]" aria-hidden="true" />
        <span>
          Syllabus adaptation updates remaining open tasks while keeping completed student evidence intact.
        </span>
      </div>
    </BroadsheetSection>
  );
}
