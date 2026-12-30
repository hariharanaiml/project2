import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowDownRight, ArrowRight, CheckCircle2, FileText } from "lucide-react";

import { EvidenceStateTag } from "@/components/landing/BroadsheetPrimitives";
import { SAMPLE_CAREER_ROLES } from "@/components/landing/landingData";
import { useAuth } from "@/context/AuthContext";
import { cn } from "@/lib/utils";

const HERO_PREVIEW_IDS = ["backend-developer", "data-engineer", "ai-ml-engineer"] as const;

export function HeroSection() {
  const { isAuthenticated } = useAuth();
  const [selectedRoleId, setSelectedRoleId] = useState<string>("backend-developer");

  const activeRole =
    SAMPLE_CAREER_ROLES.find((r) => r.id === selectedRoleId) ?? SAMPLE_CAREER_ROLES[0];

  const previewRoles = SAMPLE_CAREER_ROLES.filter((r) =>
    HERO_PREVIEW_IDS.includes(r.id as (typeof HERO_PREVIEW_IDS)[number]),
  );

  return (
    <section
      id="hero"
      aria-labelledby="hero-heading"
      className="border-b-2 border-[#111418] bg-[#F7F4EC] text-[#111418]"
    >
      <div className="mx-auto max-w-[1280px] px-4 py-12 sm:px-6 lg:px-10 lg:py-16">
        {/* Top Academic Broadsheet Folio Line */}
        <div className="mb-8 flex flex-wrap items-center justify-between gap-3 border-b border-[#111418] pb-3 font-mono text-xs font-medium text-[#2B323C]">
          <span>SECTION 01 · CAREER INTELLIGENCE &amp; READINESS RECORD</span>
          <span>CATALOG REF: 6 TECH ROLES · 25 SKILLS · 48 GRADED QUESTIONS</span>
        </div>

        <div className="grid gap-10 lg:grid-cols-[1.08fr_0.92fr] lg:items-start lg:gap-12">
          {/* Editorial Thesis & Direct Conversion Path */}
          <div className="flex min-w-0 flex-col justify-between">
            <div>
              <h1
                id="hero-heading"
                className="font-editorial text-4xl font-bold leading-[1.08] tracking-[-0.025em] text-[#111418] sm:text-5xl lg:text-[3.35rem]"
              >
                Build Skills. Prove Readiness. Shape Your Career.
              </h1>

              <p className="mt-5 max-w-[56ch] text-base leading-relaxed text-[#2B323C] sm:text-lg">
                CareerOS AI transforms your skills, assessments, projects, and learning progress into an
                evidence-based career development journey.
              </p>

              <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:items-center">
                <Link
                  id="hero-primary-cta"
                  to={isAuthenticated ? "/dashboard" : "/register"}
                  className="inline-flex min-h-[48px] items-center justify-center gap-2 border-2 border-[#111418] bg-[#0F4C81] px-6 py-3 text-base font-semibold text-[#FFFFFF] transition-colors hover:bg-[#0A365C] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F4C81]"
                >
                  Start Your Career Journey
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </Link>
                <a
                  href="#career-intelligence"
                  className="inline-flex min-h-[48px] items-center justify-center gap-2 border-2 border-[#111418] bg-[#FFFFFF] px-6 py-3 text-base font-semibold text-[#111418] transition-colors hover:bg-[#EFECE3] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F4C81]"
                >
                  Explore How It Works
                  <ArrowDownRight className="h-4 w-4" aria-hidden="true" />
                </a>
              </div>
            </div>

            {/* Catalog Ledger Strip — structured 4-cell institutional record (never 3-card grid) */}
            <dl className="mt-10 grid grid-cols-2 border border-[#111418] bg-[#FFFFFF] sm:grid-cols-4">
              <div className="border-b border-r border-[#C7BFB0] p-4 sm:border-b-0">
                <dt className="font-mono text-xs font-medium text-[#2B323C]">CAREER TRACKS</dt>
                <dd className="mt-1 font-editorial text-2xl font-bold text-[#111418] tabular-nums">
                  6 Roles
                </dd>
              </div>
              <div className="border-b border-[#C7BFB0] p-4 sm:border-b-0 sm:border-r">
                <dt className="font-mono text-xs font-medium text-[#2B323C]">COMPETENCIES</dt>
                <dd className="mt-1 font-editorial text-2xl font-bold text-[#111418] tabular-nums">
                  25 Skills
                </dd>
              </div>
              <div className="border-r border-[#C7BFB0] p-4">
                <dt className="font-mono text-xs font-medium text-[#2B323C]">ITEM BANK</dt>
                <dd className="mt-1 font-editorial text-2xl font-bold text-[#111418] tabular-nums">
                  48 Graded
                </dd>
              </div>
              <div className="p-4">
                <dt className="font-mono text-xs font-medium text-[#2B323C]">SCORING RULE</dt>
                <dd className="mt-1 font-editorial text-2xl font-bold text-[#0F4C81] tabular-nums">
                  1.0–5.0
                </dd>
              </div>
            </dl>
          </div>

          {/* Interactive Career Intelligence & Skill Evidence Transcript Preview */}
          <aside
            aria-label="Interactive career intelligence preview"
            className="min-w-0 border-2 border-[#111418] bg-[#FFFFFF]"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b-2 border-[#111418] bg-[#EFECE3] px-4 py-3">
              <div className="flex items-center gap-2">
                <FileText className="h-4 w-4 text-[#0F4C81]" aria-hidden="true" />
                <span className="font-mono text-xs font-semibold text-[#111418]">
                  TRANSCRIPT &amp; EVIDENCE DOSSIER
                </span>
              </div>
              <span className="border border-[#111418] bg-[#FFFFFF] px-2 py-0.5 font-mono text-xs font-medium text-[#111418]">
                Illustrative Sample
              </span>
            </div>

            {/* Interactive Role Toggle Bar */}
            <div
              role="tablist"
              aria-label="Inspect target role dossier"
              className="grid grid-cols-3 border-b border-[#111418]"
            >
              {previewRoles.map((role) => {
                const selected = role.id === activeRole.id;
                return (
                  <button
                    key={role.id}
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    onClick={() => setSelectedRoleId(role.id)}
                    className={cn(
                      "min-h-[44px] border-r border-[#C7BFB0] px-2 py-2.5 text-center text-xs font-semibold transition-colors last:border-r-0 sm:text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#0F4C81]",
                      selected
                        ? "bg-[#0F2744] text-[#FFFFFF]"
                        : "bg-[#FFFFFF] text-[#111418] hover:bg-[#EFECE3]",
                    )}
                  >
                    {role.title}
                  </button>
                );
              })}
            </div>

            {/* Alignment Summary Strip */}
            <div className="grid grid-cols-2 border-b border-[#111418] bg-[#F7F4EC]">
              <div className="border-r border-[#C7BFB0] p-4">
                <p className="font-mono text-xs font-medium text-[#2B323C]">ROLE ALIGNMENT</p>
                <p className="mt-1 font-editorial text-3xl font-bold text-[#111418] tabular-nums">
                  {activeRole.matchScore}%
                </p>
                <p className="mt-0.5 text-xs text-[#2B323C]">Skill &amp; trajectory weighted</p>
              </div>
              <div className="p-4">
                <p className="font-mono text-xs font-medium text-[#2B323C]">EVIDENCE COVERAGE</p>
                <p className="mt-1 font-editorial text-3xl font-bold text-[#0F4C81] tabular-nums">
                  {activeRole.evidenceCoverage}%
                </p>
                <p className="mt-0.5 text-xs text-[#2B323C]">Verified vs missing rubric share</p>
              </div>
            </div>

            {/* Competency Rows Showing Strict Verified vs Unknown Treatment */}
            <div className="divide-y divide-[#C7BFB0]">
              {activeRole.requirements.slice(0, 4).map((req) => (
                <div
                  key={req.skill}
                  className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"
                >
                  <div>
                    <p className="text-sm font-semibold text-[#111418]">{req.skill}</p>
                    <p className="font-mono text-xs text-[#2B323C] tabular-nums">
                      Target {req.requiredLevel.toFixed(1)} · Student{" "}
                      {req.currentLevel !== null ? `${req.currentLevel.toFixed(1)} / 5.0` : "—"}
                    </p>
                  </div>
                  <EvidenceStateTag tier={req.evidenceTier} />
                </div>
              ))}
            </div>

            <div className="flex items-start gap-2 border-t border-[#111418] bg-[#EFECE3] px-4 py-3 text-xs leading-relaxed text-[#111418]">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#14532D]" aria-hidden="true" />
              <span>
                Scores reflect documented evidence only. Unassessed skills remain explicitly{" "}
                <strong>Unknown</strong>—never coerced to zero.
              </span>
            </div>
          </aside>
        </div>
      </div>
    </section>
  );
}
