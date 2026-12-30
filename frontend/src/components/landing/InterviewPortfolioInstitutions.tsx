import { Link } from "react-router-dom";
import { ArrowRight, CheckCircle2, ClipboardList, FolderCheck, GraduationCap, MessageSquareText } from "lucide-react";

import { BroadsheetSection, EvidenceStateTag } from "@/components/landing/BroadsheetPrimitives";
import { useAuth } from "@/context/AuthContext";

const INTERVIEW_RUBRIC = [
  {
    criterion: "Gap-Targeted Concept Accuracy",
    score: "3.5 / 5.0",
    feedback: "Correctly diagnosed composite index column order; missed partial index predicate filtering.",
  },
  {
    criterion: "Project Architecture Defense",
    score: "4.2 / 5.0",
    feedback: "Articulated why transactional rollbacks sit inside FastAPI service layer rather than routers.",
  },
  {
    criterion: "Trade-Off & Failure Reasoning",
    score: "2.8 / 5.0",
    feedback: "Review retry idempotency keys under concurrent database deadlocks before capstone.",
  },
];

const INSTITUTION_METRICS = [
  {
    code: "COHORT-01",
    dimension: "Skill Readiness Distribution",
    explanation: "Inspect percentage of students clearing role benchmark thresholds across verified exams vs unverified baselines.",
  },
  {
    code: "COHORT-02",
    dimension: "Systemic Competency Gaps",
    explanation: "Surface recurring module bottlenecks (e.g., SQL indexing, integration testing, container security) to refine lab syllabi.",
  },
  {
    code: "COHORT-03",
    dimension: "Evidence-Backed Progression",
    explanation: "Audit weekly learning hours logged alongside verified assessment retakes and completed milestone rubrics.",
  },
  {
    code: "COHORT-04",
    dimension: "Cohort-Level Improvement",
    explanation: "Compare entry baseline profiles against mid-semester and capstone evidence coverage without inflated vanity metrics.",
  },
];

export function MockInterviewsSection() {
  return (
    <BroadsheetSection
      id="mock-interviews"
      sectionNumber="07"
      sectionCode="ORAL EXAMINATION"
      heading="Adaptive Mock Interviews Grounded in Your Gaps and Projects"
      lead="Generic flashcard prompts miss real engineering judgment. Questions adapt directly to a student's unresolved skill gaps and submitted project architecture, scored against an explicit rubric."
      surface="white"
      isSample
    >
      <div className="grid gap-6 lg:grid-cols-[0.95fr_1.05fr]">
        {/* Gap & Project Prompt Derivation */}
        <div className="border-2 border-[#111418] bg-[#F7F4EC] p-5">
          <div className="flex items-center gap-2 border-b border-[#111418] pb-3">
            <MessageSquareText className="h-4 w-4 text-[#0F4C81]" aria-hidden="true" />
            <h3 className="font-editorial text-lg font-bold text-[#111418]">
              Generated Examination Prompt
            </h3>
          </div>

          <div className="mt-4 space-y-4">
            <div className="flex flex-wrap gap-2 font-mono text-xs">
              <span className="border border-[#111418] bg-[#FFFFFF] px-2.5 py-1 font-semibold text-[#111418]">
                Role: Backend Developer
              </span>
              <span className="border border-[#92400E] bg-[#FEF3C7] px-2.5 py-1 font-semibold text-[#7C2D12]">
                Triggered by Gap: PostgreSQL Indexing
              </span>
            </div>

            <blockquote className="border-l-4 border-[#0F4C81] bg-[#FFFFFF] p-4 text-sm leading-relaxed text-[#111418]">
              &ldquo;In your <strong>Multi-Tenant Telemetry Service</strong> repository, the events
              table filters by <code className="font-mono text-xs">student_id</code> and{" "}
              <code className="font-mono text-xs">created_at</code>. Why does index column ordering
              alter scan cost under high tenant skew, and how would you verify it in staging?&rdquo;
            </blockquote>

            <p className="text-xs font-medium text-[#2B323C]">
              Follow-up drills link straight back to roadmap Phase 01 tasks when explanation gaps appear.
            </p>
          </div>
        </div>

        {/* Structured Evaluation & Feedback Table */}
        <div className="border-2 border-[#111418] bg-[#FFFFFF]">
          <div className="flex items-center justify-between border-b-2 border-[#111418] bg-[#EFECE3] px-5 py-3">
            <h3 className="font-editorial text-lg font-bold text-[#111418]">
              Structured Rubric Evaluation &amp; Actionable Feedback
            </h3>
            <span className="font-mono text-xs font-bold text-[#0F4C81]">RUBRIC 1–5</span>
          </div>

          <div className="divide-y divide-[#C7BFB0]">
            {INTERVIEW_RUBRIC.map((row) => (
              <div key={row.criterion} className="p-4 sm:px-5">
                <div className="flex items-baseline justify-between gap-3">
                  <p className="text-sm font-bold text-[#111418]">{row.criterion}</p>
                  <span className="font-mono text-sm font-bold text-[#0F4C81] tabular-nums">
                    {row.score}
                  </span>
                </div>
                <p className="mt-1 text-sm leading-relaxed text-[#2B323C]">{row.feedback}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </BroadsheetSection>
  );
}

export function EvidencePortfolioSection() {
  return (
    <BroadsheetSection
      id="evidence-portfolio"
      sectionNumber="08"
      sectionCode="EVIDENCE PORTFOLIO"
      heading="Career Evidence Portfolio Built From Verified Artifacts"
      lead="Assemble every verified skill, assessment score, engineering project milestone, repository trace, learning milestone, and transparent readiness breakdown into one structured, shareable student dossier."
      surface="paper"
      isSample
    >
      <div className="border-2 border-[#111418] bg-[#FFFFFF]">
        {/* Official Dossier Header */}
        <div className="flex flex-wrap items-center justify-between gap-4 border-b-2 border-[#111418] bg-[#EFECE3] px-6 py-4">
          <div className="flex items-center gap-3">
            <FolderCheck className="h-5 w-5 text-[#0F4C81]" aria-hidden="true" />
            <div>
              <h3 className="font-editorial text-xl font-bold text-[#111418]">
                Student Competency &amp; Evidence Transcript
              </h3>
              <p className="font-mono text-xs text-[#2B323C]">
                TRACK: BACKEND DEVELOPER · B.TECH COMPUTER SCIENCE · ILLUSTRATIVE RECORD
              </p>
            </div>
          </div>

          <div className="border border-[#111418] bg-[#FFFFFF] px-3 py-1.5 font-mono text-xs font-bold text-[#111418] tabular-nums">
            ALIGNMENT: 79% · COVERAGE: 75%
          </div>
        </div>

        {/* 6 Required Portfolio Components Organized in a 2-Column Registrar Spread */}
        <div className="grid divide-y divide-[#111418] lg:grid-cols-2 lg:divide-x lg:divide-y-0">
          <div className="divide-y divide-[#C7BFB0]">
            <div className="p-5">
              <p className="font-mono text-xs font-bold text-[#0F4C81]">01 · VERIFIED SKILLS</p>
              <div className="mt-3 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-sm font-semibold text-[#111418]">Python Core (4.2 / 5.0)</span>
                  <EvidenceStateTag tier="assessment_verified" />
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-sm font-semibold text-[#111418]">REST API Design (3.6 / 5.0)</span>
                  <EvidenceStateTag tier="project_verified" />
                </div>
              </div>
            </div>

            <div className="p-5">
              <p className="font-mono text-xs font-bold text-[#0F4C81]">02 · ASSESSMENT RESULTS</p>
              <p className="mt-2 text-sm font-semibold text-[#111418]">
                Backend Developer Diagnostic — 7 / 8 Difficulty-Weighted Questions Passed
              </p>
              <p className="mt-1 text-xs text-[#2B323C]">
                Graded securely server-side with weighted proficiency update and audit timestamp.
              </p>
            </div>

            <div className="p-5">
              <p className="font-mono text-xs font-bold text-[#0F4C81]">03 · ENGINEERING PROJECTS</p>
              <p className="mt-2 text-sm font-semibold text-[#111418]">
                Multi-Tenant Telemetry Service (Milestones M1–M2 Complete)
              </p>
              <p className="mt-1 text-xs text-[#2B323C]">
                Includes relational indexing report, migration scripts, and mentor review checkpoints.
              </p>
            </div>
          </div>

          <div className="divide-y divide-[#C7BFB0]">
            <div className="p-5">
              <p className="font-mono text-xs font-bold text-[#0F4C81]">04 · GITHUB REPOSITORY EVIDENCE</p>
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-semibold text-[#111418]">
                  14 Alembic Migrations · 11 Integration Tests
                </p>
                <EvidenceStateTag tier="github_candidate" />
              </div>
              <p className="mt-1 text-xs text-[#2B323C]">
                Repository activity is surfaced transparently alongside verification boundaries.
              </p>
            </div>

            <div className="p-5">
              <p className="font-mono text-xs font-bold text-[#0F4C81]">05 · LEARNING PROGRESS</p>
              <p className="mt-2 text-sm font-semibold text-[#111418]">
                30 / 45 Planned Roadmap Hours Logged · Phase 01 Adapted Complete
              </p>
              <p className="mt-1 text-xs text-[#2B323C]">
                Tracks active 15 hrs/week commitment, task completions, and syllabus adaptations.
              </p>
            </div>

            <div className="p-5">
              <p className="font-mono text-xs font-bold text-[#0F4C81]">06 · CAREER READINESS SUMMARY</p>
              <p className="mt-2 text-sm font-semibold text-[#111418]">
                Backend Alignment: 79% · Open Gap: Container Orchestration (Unknown)
              </p>
              <p className="mt-1 text-xs text-[#2B323C]">
                Documents current readiness and next milestone without making employment guarantees.
              </p>
            </div>
          </div>
        </div>
      </div>
    </BroadsheetSection>
  );
}

export function InstitutionsSection() {
  return (
    <BroadsheetSection
      id="institutions"
      sectionNumber="09"
      sectionCode="FOR INSTITUTIONS"
      heading="Built for Instructors, Advisors, and Campus Career Centers"
      lead="Evaluate how student cohorts progress from self-reported interest to verified engineering capability—without opaque black-box scoring or inflated employability claims."
      surface="navy"
    >
      <div className="grid gap-8 lg:grid-cols-[0.95fr_1.05fr] lg:items-start">
        <div className="space-y-5">
          <div className="border border-[#2B4C75] bg-[#16365C] p-5">
            <div className="flex items-center gap-2.5">
              <GraduationCap className="h-5 w-5 text-[#93C5FD]" aria-hidden="true" />
              <h3 className="font-editorial text-xl font-bold text-[#FFFFFF]">
                Curriculum &amp; Advising Accountability
              </h3>
            </div>
            <p className="mt-3 text-sm leading-relaxed text-[#E2EAF4]">
              Department chairs, bootcamp instructors, and university career offices can inspect why a
              student ranks higher for a Backend track than Cloud Ops—grounded in exact skill weights,
              assessment evidence, and documented weekly study progress.
            </p>
            <ul className="mt-4 space-y-2 text-sm text-[#FFFFFF]">
              <li className="flex items-start gap-2">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#93C5FD]" aria-hidden="true" />
                <span>Separates unverified student self-estimates from graded assessment proof.</span>
              </li>
              <li className="flex items-start gap-2">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#93C5FD]" aria-hidden="true" />
                <span>Maps cohort gaps cleanly across 25 core technical competencies and 6 tracks.</span>
              </li>
              <li className="flex items-start gap-2">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#93C5FD]" aria-hidden="true" />
                <span>Never substitutes LLM commentary for deterministic grading or gap math.</span>
              </li>
            </ul>
          </div>

          <p className="font-mono text-xs leading-relaxed text-[#E2EAF4]">
            Note: CareerOS AI does not display fabricated institutional logos, customer testimonials, or
            unverified placement rates. Cohort analytics capabilities align strictly with verified evidence workflows.
          </p>
        </div>

        {/* Structured Cohort Evaluation Matrix */}
        <div className="border border-[#2B4C75] bg-[#0B1E35]">
          <div className="flex items-center gap-2 border-b border-[#2B4C75] bg-[#16365C] px-5 py-3">
            <ClipboardList className="h-4 w-4 text-[#93C5FD]" aria-hidden="true" />
            <h3 className="font-mono text-xs font-bold tracking-wider text-[#FFFFFF] uppercase">
              Cohort Evaluation Dimensions
            </h3>
          </div>
          <div className="divide-y divide-[#2B4C75]">
            {INSTITUTION_METRICS.map((item) => (
              <div key={item.code} className="grid gap-2 p-4 sm:grid-cols-[110px_1fr] sm:px-5">
                <span className="font-mono text-xs font-bold text-[#93C5FD]">{item.code}</span>
                <div>
                  <h4 className="text-sm font-bold text-[#FFFFFF]">{item.dimension}</h4>
                  <p className="mt-1 text-sm leading-relaxed text-[#E2EAF4]">{item.explanation}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </BroadsheetSection>
  );
}

export function FinalCtaAndFooter() {
  const { isAuthenticated } = useAuth();

  return (
    <>
      {/* Section 10 — Final CTA */}
      <BroadsheetSection
        id="get-started"
        sectionNumber="10"
        sectionCode="BEGIN RECORD"
        heading="Your Career Journey Should Be Backed by Evidence."
        lead="Create your student or advisor account, benchmark current competencies against six structured technology careers, and generate an adaptive roadmap grounded in verifiable progress."
        surface="paper"
      >
        <div className="flex flex-col gap-4 border-2 border-[#111418] bg-[#FFFFFF] p-6 sm:flex-row sm:items-center sm:justify-between sm:p-8">
          <div className="max-w-[54ch]">
            <p className="font-editorial text-xl font-bold text-[#111418]">
              Start your verified skill passport and adaptive learning plan today.
            </p>
            <p className="mt-1.5 text-sm text-[#2B323C]">
              Direct access to role requirements, graded technical diagnostics, skill gap priorities, and
              weekly milestone roadmaps.
            </p>
          </div>

          <div className="flex flex-col gap-3 sm:flex-row sm:shrink-0">
            <Link
              to={isAuthenticated ? "/dashboard" : "/register"}
              className="inline-flex min-h-[48px] items-center justify-center gap-2 border-2 border-[#111418] bg-[#0F4C81] px-6 py-3 text-base font-semibold text-[#FFFFFF] transition-colors hover:bg-[#0A365C] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F4C81]"
            >
              Start Your Career Journey
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            <Link
              to={isAuthenticated ? "/careers" : "/login"}
              className="inline-flex min-h-[48px] items-center justify-center border-2 border-[#111418] bg-[#F7F4EC] px-5 py-3 text-base font-semibold text-[#111418] transition-colors hover:bg-[#EFECE3] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F4C81]"
            >
              {isAuthenticated ? "Explore Career Roles" : "Sign In"}
            </Link>
          </div>
        </div>
      </BroadsheetSection>

      {/* Academic Broadsheet Footer */}
      <footer className="bg-[#EFECE3] text-[#111418]">
        <div className="mx-auto grid max-w-[1280px] gap-8 px-4 py-12 sm:px-6 md:grid-cols-[1.3fr_1fr_1fr_1fr] lg:px-10">
          <div>
            <p className="font-editorial text-xl font-bold text-[#111418]">CareerOS AI</p>
            <p className="mt-2 max-w-[36ch] text-sm leading-relaxed text-[#2B323C]">
              Adaptive Career Intelligence &amp; Employability Platform built around deterministic
              evidence, structured role benchmarks, and adaptive roadmaps.
            </p>
          </div>

          <div>
            <h3 className="font-mono text-xs font-bold tracking-wider text-[#111418] uppercase">
              Sections
            </h3>
            <ul className="mt-3 space-y-2 text-sm">
              <li>
                <a href="#career-intelligence" className="text-[#111418] underline-offset-4 hover:text-[#0F4C81] hover:underline">
                  Career Intelligence
                </a>
              </li>
              <li>
                <a href="#skill-passport" className="text-[#111418] underline-offset-4 hover:text-[#0F4C81] hover:underline">
                  Evidence Skill Passport
                </a>
              </li>
              <li>
                <a href="#learning-roadmap" className="text-[#111418] underline-offset-4 hover:text-[#0F4C81] hover:underline">
                  Adaptive Roadmap
                </a>
              </li>
              <li>
                <a href="#readiness-simulator" className="text-[#111418] underline-offset-4 hover:text-[#0F4C81] hover:underline">
                  Readiness Simulator
                </a>
              </li>
            </ul>
          </div>

          <div>
            <h3 className="font-mono text-xs font-bold tracking-wider text-[#111418] uppercase">
              Platform Workspace
            </h3>
            <ul className="mt-3 space-y-2 text-sm">
              <li>
                <Link to="/careers" className="text-[#111418] underline-offset-4 hover:text-[#0F4C81] hover:underline">
                  Career Tracks
                </Link>
              </li>
              <li>
                <Link to="/skills" className="text-[#111418] underline-offset-4 hover:text-[#0F4C81] hover:underline">
                  Skill Inventory
                </Link>
              </li>
              <li>
                <Link to="/assessments" className="text-[#111418] underline-offset-4 hover:text-[#0F4C81] hover:underline">
                  Technical Assessments
                </Link>
              </li>
              <li>
                <Link to="/roadmaps" className="text-[#111418] underline-offset-4 hover:text-[#0F4C81] hover:underline">
                  Learning Roadmaps
                </Link>
              </li>
            </ul>
          </div>

          <div>
            <h3 className="font-mono text-xs font-bold tracking-wider text-[#111418] uppercase">
              Access &amp; Status
            </h3>
            <ul className="mt-3 space-y-2 text-sm">
              <li>
                <Link to="/register" className="text-[#111418] underline-offset-4 hover:text-[#0F4C81] hover:underline">
                  Create Account
                </Link>
              </li>
              <li>
                <Link to="/login" className="text-[#111418] underline-offset-4 hover:text-[#0F4C81] hover:underline">
                  Student Sign In
                </Link>
              </li>
              <li>
                <Link to="/system" className="text-[#111418] underline-offset-4 hover:text-[#0F4C81] hover:underline">
                  System Health
                </Link>
              </li>
            </ul>
          </div>
        </div>

        <div className="border-t border-[#C7BFB0] px-4 py-4 sm:px-6 lg:px-10">
          <div className="mx-auto flex max-w-[1280px] flex-wrap items-center justify-between gap-2 font-mono text-xs text-[#2B323C]">
            <span>CareerOS AI · Evidence-Based Career Intelligence</span>
            <span>Readiness indicators reflect skill alignment, never guaranteed employment.</span>
          </div>
        </div>
      </footer>
    </>
  );
}
