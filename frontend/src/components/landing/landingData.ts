export type EvidenceTier =
  | "assessment_verified"
  | "project_verified"
  | "github_candidate"
  | "self_reported"
  | "unknown";

export interface RoleRequirementRow {
  skill: string;
  category: string;
  requiredLevel: number;
  currentLevel: number | null;
  weight: number;
  evidenceTier: EvidenceTier;
  note: string;
}

export interface CareerRolePreview {
  id: string;
  title: string;
  category: string;
  matchScore: number;
  evidenceCoverage: number;
  skillAlignment: number;
  interestAlignment: number;
  trajectoryBonus: number;
  whyRecommended: string;
  requirements: RoleRequirementRow[];
}

export const SAMPLE_CAREER_ROLES: CareerRolePreview[] = [
  {
    id: "backend-developer",
    title: "Backend Developer",
    category: "Software Engineering",
    matchScore: 79,
    evidenceCoverage: 75,
    skillAlignment: 76,
    interestAlignment: 84,
    trajectoryBonus: 100,
    whyRecommended:
      "Strong assessed proficiency in Python and REST API fundamentals pairs with preferred target alignment, while Relational Databases and Containers show clear, high-weight growth leverage.",
    requirements: [
      {
        skill: "Python",
        category: "Programming",
        requiredLevel: 4.0,
        currentLevel: 4.2,
        weight: 1.0,
        evidenceTier: "assessment_verified",
        note: "Exceeds requirement via role technical assessment.",
      },
      {
        skill: "REST API Architecture",
        category: "Backend",
        requiredLevel: 4.0,
        currentLevel: 3.6,
        weight: 0.9,
        evidenceTier: "project_verified",
        note: "Verified through structured service milestone rubric.",
      },
      {
        skill: "PostgreSQL & Indexing",
        category: "Databases",
        requiredLevel: 4.0,
        currentLevel: 2.3,
        weight: 0.85,
        evidenceTier: "github_candidate",
        note: "Detected in repo migrations; formal assessment pending.",
      },
      {
        skill: "Authentication & Security",
        category: "Security",
        requiredLevel: 3.5,
        currentLevel: 1.5,
        weight: 0.8,
        evidenceTier: "self_reported",
        note: "Capped at 1.5 conservative baseline until assessed.",
      },
      {
        skill: "Container Orchestration",
        category: "Cloud/DevOps",
        requiredLevel: 3.0,
        currentLevel: null,
        weight: 0.65,
        evidenceTier: "unknown",
        note: "No evidence recorded. Not coerced to 0%.",
      },
    ],
  },
  {
    id: "full-stack-developer",
    title: "Full Stack Developer",
    category: "Web & Product Systems",
    matchScore: 74,
    evidenceCoverage: 80,
    skillAlignment: 72,
    interestAlignment: 88,
    trajectoryBonus: 50,
    whyRecommended:
      "Balanced TypeScript UI foundations and Python API experience satisfy core application delivery; automated integration testing remains the key missing signal.",
    requirements: [
      {
        skill: "TypeScript & React",
        category: "Frontend",
        requiredLevel: 4.0,
        currentLevel: 3.8,
        weight: 0.95,
        evidenceTier: "assessment_verified",
        note: "Verified component state and typing fluency.",
      },
      {
        skill: "REST API Architecture",
        category: "Backend",
        requiredLevel: 3.5,
        currentLevel: 3.6,
        weight: 0.9,
        evidenceTier: "project_verified",
        note: "Confirmed via CRUD workflow implementation.",
      },
      {
        skill: "PostgreSQL & Modeling",
        category: "Databases",
        requiredLevel: 3.5,
        currentLevel: 2.3,
        weight: 0.8,
        evidenceTier: "github_candidate",
        note: "Schema definitions observed in GitHub tree.",
      },
      {
        skill: "Automated Testing",
        category: "Quality",
        requiredLevel: 3.5,
        currentLevel: null,
        weight: 0.75,
        evidenceTier: "unknown",
        note: "Unassessed; priority diagnostic target.",
      },
    ],
  },
  {
    id: "data-analyst",
    title: "Data Analyst",
    category: "Data & Analytics",
    matchScore: 68,
    evidenceCoverage: 60,
    skillAlignment: 66,
    interestAlignment: 78,
    trajectoryBonus: 0,
    whyRecommended:
      "High Python scripting capability transfers directly, though SQL analytical windowing and BI reporting carry unverified or self-reported status.",
    requirements: [
      {
        skill: "Python Data Wrangling",
        category: "Programming",
        requiredLevel: 4.0,
        currentLevel: 4.2,
        weight: 0.9,
        evidenceTier: "assessment_verified",
        note: "Demonstrated strong data structure fluency.",
      },
      {
        skill: "SQL Analytics",
        category: "Databases",
        requiredLevel: 4.5,
        currentLevel: 2.3,
        weight: 1.0,
        evidenceTier: "github_candidate",
        note: "Basic queries observed; window functions unverified.",
      },
      {
        skill: "Statistical Inference",
        category: "Data Science",
        requiredLevel: 3.5,
        currentLevel: 1.5,
        weight: 0.85,
        evidenceTier: "self_reported",
        note: "Self-reported coursework only.",
      },
      {
        skill: "Dashboard Storytelling",
        category: "Analytics",
        requiredLevel: 3.5,
        currentLevel: null,
        weight: 0.7,
        evidenceTier: "unknown",
        note: "No artifact or assessment submitted.",
      },
    ],
  },
  {
    id: "data-engineer",
    title: "Data Engineer",
    category: "Data Infrastructure",
    matchScore: 63,
    evidenceCoverage: 60,
    skillAlignment: 61,
    interestAlignment: 72,
    trajectoryBonus: 0,
    whyRecommended:
      "Strong Python fundamentals support pipeline authoring, while distributed ETL orchestration and cloud warehousing remain unassessed gaps.",
    requirements: [
      {
        skill: "Python",
        category: "Programming",
        requiredLevel: 4.0,
        currentLevel: 4.2,
        weight: 0.95,
        evidenceTier: "assessment_verified",
        note: "Verified core programming mastery.",
      },
      {
        skill: "SQL & Data Modeling",
        category: "Databases",
        requiredLevel: 4.5,
        currentLevel: 2.3,
        weight: 1.0,
        evidenceTier: "github_candidate",
        note: "Candidate repository SQL files detected.",
      },
      {
        skill: "ETL Pipeline Design",
        category: "Data Systems",
        requiredLevel: 4.0,
        currentLevel: 1.5,
        weight: 0.9,
        evidenceTier: "self_reported",
        note: "Self-reported baseline 1.5 pending build review.",
      },
      {
        skill: "Distributed Processing",
        category: "Infrastructure",
        requiredLevel: 3.5,
        currentLevel: null,
        weight: 0.75,
        evidenceTier: "unknown",
        note: "Unknown proficiency — requires diagnostic.",
      },
    ],
  },
  {
    id: "ai-ml-engineer",
    title: "AI/ML Engineer",
    category: "Applied Machine Learning",
    matchScore: 61,
    evidenceCoverage: 50,
    skillAlignment: 58,
    interestAlignment: 76,
    trajectoryBonus: 0,
    whyRecommended:
      "Python fluency provides a viable entry base; verifiable model evaluation and ML deployment metrics are absent and lower match confidence.",
    requirements: [
      {
        skill: "Python",
        category: "Programming",
        requiredLevel: 4.5,
        currentLevel: 4.2,
        weight: 1.0,
        evidenceTier: "assessment_verified",
        note: "Verified core fluency; near target ceiling.",
      },
      {
        skill: "REST API Serving",
        category: "Backend",
        requiredLevel: 3.5,
        currentLevel: 3.6,
        weight: 0.75,
        evidenceTier: "project_verified",
        note: "Confirmed inference endpoint architecture.",
      },
      {
        skill: "Model Evaluation & Metrics",
        category: "AI/ML",
        requiredLevel: 4.0,
        currentLevel: 1.5,
        weight: 0.95,
        evidenceTier: "self_reported",
        note: "Self-reported only; high priority gap.",
      },
      {
        skill: "MLOps & Model Registry",
        category: "Infrastructure",
        requiredLevel: 3.5,
        currentLevel: null,
        weight: 0.8,
        evidenceTier: "unknown",
        note: "Insufficient evidence to calculate coverage.",
      },
    ],
  },
  {
    id: "cloud-engineer",
    title: "Cloud Engineer",
    category: "Cloud & Platform Ops",
    matchScore: 56,
    evidenceCoverage: 50,
    skillAlignment: 54,
    interestAlignment: 65,
    trajectoryBonus: 0,
    whyRecommended:
      "Backend automation aligns with platform scripting, but Infrastructure-as-Code and container operations require baseline verification.",
    requirements: [
      {
        skill: "Linux & Automation",
        category: "Systems",
        requiredLevel: 4.0,
        currentLevel: 3.2,
        weight: 0.9,
        evidenceTier: "project_verified",
        note: "Verified deployment scripts in lab project.",
      },
      {
        skill: "Networking & Security",
        category: "Security",
        requiredLevel: 4.0,
        currentLevel: 1.5,
        weight: 0.95,
        evidenceTier: "self_reported",
        note: "Conservative self-reported score.",
      },
      {
        skill: "Container Orchestration",
        category: "Cloud/DevOps",
        requiredLevel: 4.0,
        currentLevel: null,
        weight: 1.0,
        evidenceTier: "unknown",
        note: "Unassessed core requirement.",
      },
      {
        skill: "Infrastructure as Code",
        category: "Cloud/DevOps",
        requiredLevel: 3.5,
        currentLevel: null,
        weight: 0.85,
        evidenceTier: "unknown",
        note: "Unassessed core requirement.",
      },
    ],
  },
];

export interface EvidenceStateSpec {
  tier: EvidenceTier;
  code: string;
  label: string;
  scoreDisplay: string;
  trustBasis: string;
  exampleSkill: string;
  treatmentNote: string;
}

export const EVIDENCE_STATE_SPECS: EvidenceStateSpec[] = [
  {
    tier: "assessment_verified",
    code: "EV-01",
    label: "Assessment-Verified",
    scoreDisplay: "4.2 / 5.0",
    trustBasis: "Weighted mastery from backend-graded technical assessment (difficulty 1–4).",
    exampleSkill: "Python Core & Concurrency",
    treatmentNote: "Solid deep forest ledger frame with official verification mark.",
  },
  {
    tier: "project_verified",
    code: "EV-02",
    label: "Project-Verified",
    scoreDisplay: "3.6 / 5.0",
    trustBasis: "Validated milestone delivery against career role engineering criteria.",
    exampleSkill: "REST API Architecture",
    treatmentNote: "Solid cobalt engineering block linking artifact milestones to skills.",
  },
  {
    tier: "github_candidate",
    code: "EV-03",
    label: "GitHub Candidate Evidence",
    scoreDisplay: "2.3 / 5.0*",
    trustBasis: "Observed in repository AST, commits, tests, or schema files—flagged pending review.",
    exampleSkill: "PostgreSQL & Schema Migrations",
    treatmentNote: "Dashed-dot slate border with candidate qualifier; never silently equated to exam mastery.",
  },
  {
    tier: "self_reported",
    code: "EV-04",
    label: "Self-Reported Baseline",
    scoreDisplay: "1.5 / 5.0",
    trustBasis: "Declared during student onboarding or profile updates; strictly capped at baseline.",
    exampleSkill: "Authentication & Security",
    treatmentNote: "Warm amber rule framing conservative 1.5/5 ceiling until verified.",
  },
  {
    tier: "unknown",
    code: "EV-00",
    label: "Unknown / Unassessed",
    scoreDisplay: "— (Unassessed)",
    trustBasis: "No verified assessment, project milestone, or repository signal exists yet.",
    exampleSkill: "Container Orchestration",
    treatmentNote: "Open dashed paper cell with em-dash; missing evidence is never rendered as 0%.",
  },
];

export interface RoadmapPhaseSample {
  phaseCode: string;
  title: string;
  focusSkill: string;
  hoursEstimate: number;
  tasks: {
    title: string;
    hours: number;
    priority: string;
    adaptiveDoneWhenAssessed?: boolean;
  }[];
}

export const ROADMAP_PHASES_SAMPLE: RoadmapPhaseSample[] = [
  {
    phaseCode: "PHASE 01",
    title: "Database Indexing & Query Planning",
    focusSkill: "PostgreSQL & Indexing (Weight 0.85)",
    hoursEstimate: 14,
    tasks: [
      {
        title: "Diagnose composite B-Tree index selectivity with EXPLAIN ANALYZE",
        hours: 6,
        priority: "Critical Gap",
        adaptiveDoneWhenAssessed: true,
      },
      {
        title: "Author transaction-safe Alembic schema migrations & rollback checks",
        hours: 8,
        priority: "Critical Gap",
      },
    ],
  },
  {
    phaseCode: "PHASE 02",
    title: "Authentication & Service Hardening",
    focusSkill: "Authentication & Security (Weight 0.80)",
    hoursEstimate: 16,
    tasks: [
      {
        title: "Implement Argon2 credential hashing + JWT token boundary tests",
        hours: 8,
        priority: "Unverified Baseline",
      },
      {
        title: "Complete role-based access policy audit across 4 REST endpoints",
        hours: 8,
        priority: "Verification Gate",
      },
    ],
  },
  {
    phaseCode: "PHASE 03",
    title: "Container Packaging & Readiness Capstone",
    focusSkill: "Container Orchestration (Unknown)",
    hoursEstimate: 15,
    tasks: [
      {
        title: "Write multi-stage Dockerfile + deterministic compose healthchecks",
        hours: 7,
        priority: "Missing Evidence",
      },
      {
        title: "Submit Capstone Repository & pass Backend Role Assessment",
        hours: 8,
        priority: "Readiness Proof",
      },
    ],
  },
];
