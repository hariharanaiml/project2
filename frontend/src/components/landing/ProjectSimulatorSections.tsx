import { useState } from "react";
import { AlertCircle, CheckCircle2, Code2, GitBranch, Sliders, Wrench } from "lucide-react";

import { BroadsheetSection, EvidenceStateTag } from "@/components/landing/BroadsheetPrimitives";
import { cn } from "@/lib/utils";

const PROJECT_MILESTONES = [
  {
    code: "M1",
    title: "Relational Schema & Connection Pooling",
    status: "Verified Rubric",
    detail: "SQLAlchemy 2.0 async engine, transactional rollbacks, indexed foreign keys.",
  },
  {
    code: "M2",
    title: "JWT Auth + Role Guardrails",
    status: "In Review",
    detail: "Argon2 password hashing, stateless refresh boundary, 422 Pydantic validation.",
  },
  {
    code: "M3",
    title: "Pytest Integration Suite & CI Check",
    status: "Pending",
    detail: "Fixture isolation for negative edge cases and contract assertions.",
  },
];

interface SimulatorToggle {
  id: string;
  label: string;
  category: string;
  readinessDelta: number;
  projectImpactDelta: number;
  resolvedGap: string;
}

const SIMULATOR_ACTIONS: SimulatorToggle[] = [
  {
    id: "sql-exam",
    label: "Complete PostgreSQL Indexing Assessment (4.1 / 5.0)",
    category: "Assessment Verification",
    readinessDelta: 9,
    projectImpactDelta: 0,
    resolvedGap: "PostgreSQL & Indexing",
  },
  {
    id: "security-milestone",
    label: "Pass Service Authentication Project Milestone",
    category: "Project Evidence",
    readinessDelta: 7,
    projectImpactDelta: 14,
    resolvedGap: "Authentication & Security",
  },
  {
    id: "docker-baseline",
    label: "Complete Container Packaging Lab & Diagnostic",
    category: "Unknown → Verified",
    readinessDelta: 8,
    projectImpactDelta: 6,
    resolvedGap: "Container Orchestration",
  },
];

export function ProjectIntelligenceSection() {
  return (
    <BroadsheetSection
      id="project-intelligence"
      sectionNumber="05"
      sectionCode="PROJECT LABS"
      heading="Project Intelligence & Mentor Guidance Connected to Evidence"
      lead="Move beyond generic portfolio checklists. Select role-aligned engineering builds, follow milestone architecture rubrics, resolve debugging blockers with structured guidance, and inspect GitHub repository signals as candidate evidence."
      surface="white"
      isSample
    >
      <div className="grid gap-6 lg:grid-cols-2">
        {/* Left Pane: Project Brief, Stack & Architecture Milestones */}
        <div className="border-2 border-[#111418] bg-[#F7F4EC]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b-2 border-[#111418] bg-[#EFECE3] px-5 py-3">
            <div className="flex items-center gap-2">
              <Code2 className="h-4 w-4 text-[#0F4C81]" aria-hidden="true" />
              <h3 className="font-editorial text-lg font-bold text-[#111418]">
                Aligned Build: Multi-Tenant Telemetry Service
              </h3>
            </div>
            <span className="border border-[#111418] bg-[#FFFFFF] px-2.5 py-0.5 font-mono text-xs font-semibold text-[#0F4C81]">
              Target: Backend Developer
            </span>
          </div>

          <div className="p-5">
            <p className="text-sm leading-relaxed text-[#2B323C]">
              Chosen directly to address weighted gaps in <strong>PostgreSQL Indexing</strong> and{" "}
              <strong>Authentication &amp; Security</strong> without duplicating mastered Python basics.
            </p>

            {/* Recommended Stack */}
            <div className="mt-4 flex flex-wrap gap-2">
              {["Python 3.12", "FastAPI", "PostgreSQL 16", "Alembic", "Docker Compose", "Pytest"].map(
                (tech) => (
                  <span
                    key={tech}
                    className="border border-[#111418] bg-[#FFFFFF] px-2.5 py-1 font-mono text-xs font-medium text-[#111418]"
                  >
                    {tech}
                  </span>
                ),
              )}
            </div>

            {/* Architecture Milestones */}
            <div className="mt-6 border border-[#111418] bg-[#FFFFFF]">
              <div className="border-b border-[#111418] bg-[#EFECE3] px-4 py-2 font-mono text-xs font-bold text-[#111418]">
                ARCHITECTURE &amp; MILESTONE PLAN
              </div>
              <div className="divide-y divide-[#C7BFB0]">
                {PROJECT_MILESTONES.map((ms) => (
                  <div key={ms.code} className="flex items-start justify-between gap-3 p-3.5">
                    <div className="flex items-start gap-3">
                      <span className="mt-0.5 bg-[#0F2744] px-2 py-0.5 font-mono text-xs font-bold text-[#FFFFFF]">
                        {ms.code}
                      </span>
                      <div>
                        <p className="text-sm font-semibold text-[#111418]">{ms.title}</p>
                        <p className="mt-0.5 text-xs text-[#2B323C]">{ms.detail}</p>
                      </div>
                    </div>
                    <span className="shrink-0 font-mono text-xs font-semibold text-[#0F4C81]">
                      {ms.status}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* Right Pane: Mentor Debugging Guidance + GitHub Candidate Analysis */}
        <div className="flex flex-col justify-between gap-6">
          <div className="border-2 border-[#111418] bg-[#FFFFFF] p-5">
            <div className="flex items-center gap-2 border-b border-[#C7BFB0] pb-3">
              <Wrench className="h-4 w-4 text-[#0F4C81]" aria-hidden="true" />
              <h3 className="font-editorial text-lg font-bold text-[#111418]">
                AI Project Mentor — Implementation &amp; Debugging Guidance
              </h3>
            </div>
            <div className="mt-4 space-y-3 text-sm leading-relaxed text-[#2B323C]">
              <p className="border-l-4 border-[#0F4C81] bg-[#F7F4EC] p-3 text-[#111418]">
                <strong>Architecture Check (M2):</strong> Your token validation dependency currently queries
                the database twice per request. Cache user claims cleanly in request state and isolate SQL
                reads into the service boundary before writing Pytest fixtures.
              </p>
              <p className="text-xs font-medium text-[#2B323C]">
                Mentor guidance explains trade-offs and debugging steps without altering mastery scores
                until objective checks pass.
              </p>
            </div>
          </div>

          <div className="border-2 border-[#111418] bg-[#FFFFFF] p-5">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#C7BFB0] pb-3">
              <div className="flex items-center gap-2">
                <GitBranch className="h-4 w-4 text-[#111418]" aria-hidden="true" />
                <h3 className="font-editorial text-lg font-bold text-[#111418]">
                  GitHub Repository Signal Inspection
                </h3>
              </div>
              <EvidenceStateTag tier="github_candidate" customLabel="Candidate Signal Only" />
            </div>

            <dl className="mt-4 grid gap-3 sm:grid-cols-2 font-mono text-xs">
              <div className="border border-[#C7BFB0] bg-[#F7F4EC] p-3">
                <dt className="text-[#2B323C]">DETECTED ARTIFACTS</dt>
                <dd className="mt-1 font-semibold text-[#111418]">
                  14 migrations · 9 API routes · 11 unit tests
                </dd>
              </div>
              <div className="border border-[#C7BFB0] bg-[#F7F4EC] p-3">
                <dt className="text-[#2B323C]">VERIFICATION BOUNDARY</dt>
                <dd className="mt-1 font-semibold text-[#0F4C81]">
                  Marked candidate until rubric or exam check
                </dd>
              </div>
            </dl>
          </div>
        </div>
      </div>
    </BroadsheetSection>
  );
}

export function ReadinessSimulatorSection() {
  const [selectedIds, setSelectedIds] = useState<string[]>(["sql-exam"]);

  const toggleAction = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  };

  const baseReadiness = 62;
  const baseProjectImpact = 18;
  const extraReadiness = SIMULATOR_ACTIONS.filter((a) => selectedIds.includes(a.id)).reduce(
    (sum, a) => sum + a.readinessDelta,
    0,
  );
  const extraProjectImpact = SIMULATOR_ACTIONS.filter((a) => selectedIds.includes(a.id)).reduce(
    (sum, a) => sum + a.projectImpactDelta,
    0,
  );

  const projectedReadiness = Math.min(96, baseReadiness + extraReadiness);
  const projectedProjectImpact = baseProjectImpact + extraProjectImpact;
  const remainingGaps = SIMULATOR_ACTIONS.filter((a) => !selectedIds.includes(a.id)).map(
    (a) => a.resolvedGap,
  );

  return (
    <BroadsheetSection
      id="readiness-simulator"
      sectionNumber="06"
      sectionCode="READINESS SIMULATOR"
      heading="Transparent Career Readiness Simulator"
      lead="Inspect what drives readiness today and model how specific verified milestones or assessment gains improve your alignment—with full formula clarity."
      surface="cream"
      isSample
    >
      <div className="grid gap-6 lg:grid-cols-[1.05fr_0.95fr]">
        {/* Interactive Task Toggle Controls */}
        <div className="border-2 border-[#111418] bg-[#FFFFFF]">
          <div className="flex items-center gap-2 border-b-2 border-[#111418] bg-[#EFECE3] px-5 py-3">
            <Sliders className="h-4 w-4 text-[#0F4C81]" aria-hidden="true" />
            <h3 className="font-editorial text-lg font-bold text-[#111418]">
              Select Learning &amp; Verification Scenarios
            </h3>
          </div>

          <div className="divide-y divide-[#C7BFB0]">
            {SIMULATOR_ACTIONS.map((action) => {
              const checked = selectedIds.includes(action.id);
              return (
                <button
                  key={action.id}
                  type="button"
                  role="switch"
                  aria-checked={checked}
                  onClick={() => toggleAction(action.id)}
                  className={cn(
                    "flex min-h-[56px] w-full items-start justify-between gap-4 px-5 py-4 text-left transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#0F4C81]",
                    checked ? "bg-[#F0F7FF]" : "bg-[#FFFFFF] hover:bg-[#F7F4EC]",
                  )}
                >
                  <div className="flex items-start gap-3">
                    <span
                      aria-hidden="true"
                      className={cn(
                        "mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center border-2 border-[#111418] text-xs font-bold",
                        checked ? "bg-[#0F4C81] text-[#FFFFFF]" : "bg-[#FFFFFF] text-[#111418]",
                      )}
                    >
                      {checked ? "✓" : ""}
                    </span>
                    <div>
                      <p className="text-sm font-semibold text-[#111418]">{action.label}</p>
                      <p className="mt-0.5 font-mono text-xs text-[#2B323C]">{action.category}</p>
                    </div>
                  </div>
                  <span className="shrink-0 font-mono text-xs font-bold text-[#14532D] tabular-nums">
                    +{action.readinessDelta}%
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Live Simulated Output Compartment */}
        <div className="flex flex-col justify-between border-2 border-[#111418] bg-[#FFFFFF]">
          <div>
            <div className="border-b-2 border-[#111418] bg-[#0F2744] px-5 py-3 text-[#FFFFFF]">
              <h3 className="font-editorial text-lg font-bold">
                Projected Alignment Summary (Backend Developer)
              </h3>
            </div>

            <div className="grid grid-cols-2 border-b border-[#111418]">
              <div className="border-r border-[#C7BFB0] p-4">
                <p className="font-mono text-xs font-medium text-[#2B323C]">CURRENT READINESS</p>
                <p className="mt-1 font-editorial text-3xl font-bold text-[#111418] tabular-nums">
                  {baseReadiness}%
                </p>
              </div>
              <div className="bg-[#F0F7FF] p-4">
                <p className="font-mono text-xs font-medium text-[#0F4C81]">PROJECTED READINESS</p>
                <p className="mt-1 font-editorial text-3xl font-bold text-[#0F4C81] tabular-nums">
                  {projectedReadiness}%
                </p>
                <p className="mt-0.5 font-mono text-xs font-semibold text-[#14532D] tabular-nums">
                  +{extraReadiness}% modeled gain
                </p>
              </div>
            </div>

            <div className="grid gap-4 p-5 sm:grid-cols-2">
              <div className="border border-[#C7BFB0] bg-[#F7F4EC] p-3.5">
                <p className="font-mono text-xs font-bold text-[#111418]">PROJECT EVIDENCE IMPACT</p>
                <p className="mt-1 font-editorial text-2xl font-bold text-[#111418] tabular-nums">
                  {projectedProjectImpact}% weight
                </p>
                <p className="mt-1 text-xs text-[#2B323C]">
                  Contribution of verified builds + GitHub milestones to coverage.
                </p>
              </div>

              <div className="border border-[#C7BFB0] bg-[#F7F4EC] p-3.5">
                <p className="font-mono text-xs font-bold text-[#111418]">SKILLS NEEDING WORK</p>
                {remainingGaps.length === 0 ? (
                  <p className="mt-2 flex items-center gap-1.5 text-sm font-semibold text-[#14532D]">
                    <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                    All modeled gaps addressed
                  </p>
                ) : (
                  <ul className="mt-1.5 space-y-1 text-xs font-medium text-[#111418]">
                    {remainingGaps.map((gap) => (
                      <li key={gap}>• {gap}</li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </div>

          {/* Mandatory Transparency Guardrail */}
          <div className="flex items-start gap-2.5 border-t-2 border-[#111418] bg-[#FEF3C7] px-5 py-3.5 text-xs leading-relaxed text-[#7C2D12]">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#7C2D12]" aria-hidden="true" />
            <p>
              <strong>Transparency Notice:</strong> This score is a platform-specific technical skill
              and evidence readiness indicator calculated from rubric gaps—it is{" "}
              <strong>NOT an employment probability, hiring forecast, or job placement guarantee</strong>.
            </p>
          </div>
        </div>
      </div>
    </BroadsheetSection>
  );
}
