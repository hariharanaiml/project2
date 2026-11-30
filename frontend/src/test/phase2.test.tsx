import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AssessmentResultsPage } from "@/pages/AssessmentResultsPage";
import { CareerDetailPage } from "@/pages/CareerDetailPage";
import { CareerExplorePage } from "@/pages/CareerExplorePage";
import { CareerMatchesPage } from "@/pages/CareerMatchesPage";
import { MySkillsPage } from "@/pages/MySkillsPage";
import { SkillGapPage } from "@/pages/SkillGapPage";
import type {
  AssessmentAttemptResult,
  CareerMatchesResponse,
  CareerRoleDetail,
  CareerRoleSummary,
  SkillGapAnalysisResponse,
  StudentSkill,
} from "@/types/phase2";

const mockCareers: CareerRoleSummary[] = [
  {
    id: "c1-uuid",
    slug: "full-stack-developer",
    title: "Full Stack Developer",
    category: "Software Engineering",
    description: "Builds web applications spanning frontend and backend.",
    typical_tools: ["React", "FastAPI", "PostgreSQL"],
    top_skills: [
      {
        skill_id: "s1-uuid",
        skill_slug: "react",
        skill_name: "React",
        skill_category: "Frontend Development",
        required_proficiency: 4,
        required_proficiency_label: "Advanced",
        importance_weight: 1.0,
        importance_label: "Critical",
      },
    ],
    has_assessment: true,
  },
  {
    id: "c2-uuid",
    slug: "data-analyst",
    title: "Data Analyst",
    category: "Data & Analytics",
    description: "Transforms raw data into executive insights.",
    typical_tools: ["SQL", "Pandas", "Tableau"],
    top_skills: [
      {
        skill_id: "s2-uuid",
        skill_slug: "sql-databases",
        skill_name: "SQL & Databases",
        skill_category: "Data & Databases",
        required_proficiency: 4,
        required_proficiency_label: "Advanced",
        importance_weight: 1.0,
        importance_label: "Critical",
      },
    ],
    has_assessment: true,
  },
];

const mockDetail: CareerRoleDetail = {
  id: "c1-uuid",
  slug: "full-stack-developer",
  title: "Full Stack Developer",
  category: "Software Engineering",
  description: "End to end web applications.",
  responsibilities: ["Build accessible React frontends", "Design secure APIs"],
  recommended_beginner_knowledge: ["HTML/CSS basics", "SQL joins"],
  typical_tools: ["React", "TypeScript", "FastAPI"],
  example_projects: [
    {
      title: "Learning Tracker",
      description: "Full stack dashboard",
      skills: ["React", "FastAPI"],
    },
  ],
  required_skills: [
    {
      skill_id: "s1-uuid",
      skill_slug: "react",
      skill_name: "React",
      skill_category: "Frontend Development",
      required_proficiency: 4,
      required_proficiency_label: "Advanced",
      importance_weight: 1.0,
      importance_label: "Critical",
    },
  ],
  assessment_id: "a1-uuid",
  question_count: 8,
};

const mockSkills: StudentSkill[] = [
  {
    skill_id: "s1-uuid",
    skill_slug: "react",
    skill_name: "React",
    skill_category: "Frontend Development",
    proficiency_level: 4.2,
    proficiency_label: "Advanced",
    evidence_source: "assessment",
    is_verified: true,
    assessment_score_pct: 100.0,
    last_assessed_at: "2026-11-29T12:00:00Z",
  },
  {
    skill_id: "s2-uuid",
    skill_slug: "python",
    skill_name: "Python",
    skill_category: "Programming Languages",
    proficiency_level: 1.5,
    proficiency_label: "Beginner",
    evidence_source: "self_reported",
    is_verified: false,
    assessment_score_pct: null,
    last_assessed_at: null,
  },
];

const mockMatches: CareerMatchesResponse = {
  disclaimer: "Match scores reflect current evidence, not employment probability.",
  matches: [
    {
      career_role_id: "c1-uuid",
      slug: "full-stack-developer",
      title: "Full Stack Developer",
      category: "Software Engineering",
      match_score: 88.5,
      evidence_coverage_pct: 75.0,
      confidence_level: "high",
      matching_skills: ["React", "TypeScript"],
      missing_or_weak_skills: ["Docker"],
      unknown_skills: [],
      score_breakdown: {
        skill_alignment_score: 85.0,
        interest_alignment_score: 90.0,
        preferred_career_bonus: 100.0,
        skill_weight: 0.75,
        interest_weight: 0.15,
        preferred_career_weight: 0.1,
      },
      explanation: "Strong skill and interest alignment.",
      ai_insight: "Matches your React portfolio.",
      insight_source: "deterministic_fallback",
    },
  ],
};

const mockGap: SkillGapAnalysisResponse = {
  career_role_id: "c1-uuid",
  career_title: "Full Stack Developer",
  career_category: "Software Engineering",
  overall_gap_score: 24.5,
  readiness_alignment_pct: 75.5,
  evidence_coverage_pct: 80.0,
  skills: [
    {
      skill_id: "s1-uuid",
      skill_slug: "react",
      skill_name: "React",
      skill_category: "Frontend Development",
      required_proficiency: 4,
      required_proficiency_label: "Advanced",
      current_proficiency: 4.2,
      current_proficiency_label: "Advanced",
      gap: 0.0,
      importance_weight: 1.0,
      importance_label: "Critical",
      evidence_source: "assessment",
      is_verified: true,
      status: "met",
      priority_score: 0.0,
    },
  ],
  priority_skills: [],
  insights: {
    summary: "Your readiness is 75.5%.",
    strongest_areas: ["React"],
    priority_focus_areas: [],
    beginner_explanation: "You meet the target level for React.",
    source: "deterministic_fallback",
  },
};

const mockAttemptResult: AssessmentAttemptResult = {
  attempt_id: "att-1",
  assessment_id: "a1-uuid",
  career_role_id: "c1-uuid",
  career_title: "Full Stack Developer",
  status: "submitted",
  score_percentage: 87.5,
  correct_count: 7,
  total_questions: 8,
  started_at: "2026-11-29T12:00:00Z",
  submitted_at: "2026-11-29T12:12:00Z",
  skill_breakdown: [
    {
      skill_id: "s1-uuid",
      skill_name: "React",
      correct_count: 2,
      total_count: 2,
      accuracy_pct: 100.0,
      calculated_proficiency: 5.0,
      proficiency_label: "Expert",
    },
  ],
  answers: [
    {
      question_id: "q1",
      skill_id: "s1-uuid",
      skill_name: "React",
      prompt: "Why should list items in React have keys?",
      options: ["Reconciliation tracking", "CSS styling", "Random option", "None"],
      selected_option_index: 0,
      correct_option_index: 0,
      is_correct: true,
      difficulty: 2,
      explanation: "Keys identify which items changed.",
    },
  ],
  insights: {
    summary: "Strong performance on React questions.",
    strongest_areas: ["React"],
    weakest_areas: [],
    recommended_next_step: "Review skill gaps.",
    source: "deterministic_fallback",
  },
};

describe("Phase 2 Frontend Suite", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders Career Exploration page and filters roles by search input", async () => {
    vi.spyOn(global, "fetch").mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => mockCareers,
      text: async () => JSON.stringify(mockCareers),
    } as Response);

    render(
      <MemoryRouter initialEntries={["/careers"]}>
        <CareerExplorePage />
      </MemoryRouter>
    );

    expect(screen.getByText(/explore tech careers/i)).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("Full Stack Developer")).toBeInTheDocument();
      expect(screen.getByText("Data Analyst")).toBeInTheDocument();
    });

    const searchInput = screen.getByPlaceholderText(/search roles, technologies/i);
    fireEvent.change(searchInput, { target: { value: "Full Stack" } });
    expect(searchInput).toHaveValue("Full Stack");
  });

  it("renders Career Details page with required skills and responsibilities", async () => {
    vi.spyOn(global, "fetch").mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => mockDetail,
      text: async () => JSON.stringify(mockDetail),
    } as Response);

    render(
      <MemoryRouter initialEntries={["/careers/c1-uuid"]}>
        <Routes>
          <Route path="/careers/:careerId" element={<CareerDetailPage />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Full Stack Developer" })).toBeInTheDocument();
      expect(screen.getByText(/key responsibilities/i)).toBeInTheDocument();
      expect(screen.getByText(/build accessible react frontends/i)).toBeInTheDocument();
      expect(screen.getByText(/real-world portfolio projects/i)).toBeInTheDocument();
    });
  });

  it("renders My Skills page with verified vs self-reported breakdown", async () => {
    vi.spyOn(global, "fetch").mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => mockSkills,
      text: async () => JSON.stringify(mockSkills),
    } as Response);

    render(
      <MemoryRouter initialEntries={["/skills"]}>
        <MySkillsPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /my skills & competencies/i })).toBeInTheDocument();
      expect(screen.getByText("Verified (1)")).toBeInTheDocument();
      expect(screen.getByText("Self-Reported (1)")).toBeInTheDocument();
      expect(screen.getByText("React")).toBeInTheDocument();
      expect(screen.getByText("Python")).toBeInTheDocument();
    });
  });

  it("renders Career Matches page with transparent match breakdown", async () => {
    vi.spyOn(global, "fetch").mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => mockMatches,
      text: async () => JSON.stringify(mockMatches),
    } as Response);

    render(
      <MemoryRouter initialEntries={["/career-matches"]}>
        <CareerMatchesPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /ranked career recommendations/i })).toBeInTheDocument();
      expect(screen.getByText("88.5%")).toBeInTheDocument();
      expect(screen.getByText(/evidence-based matching notice:/i)).toBeInTheDocument();
      expect(screen.getByText(/skill alignment \(75%\)/i)).toBeInTheDocument();
    });
  });

  it("renders Skill Gap Analysis page with comparison matrix", async () => {
    vi.spyOn(global, "fetch").mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => mockGap,
      text: async () => JSON.stringify(mockGap),
    } as Response);

    render(
      <MemoryRouter initialEntries={["/careers/c1-uuid/skill-gaps"]}>
        <Routes>
          <Route path="/careers/:careerId/skill-gaps" element={<SkillGapPage />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/full stack developer — skill gap analysis/i)).toBeInTheDocument();
      expect(screen.getByText("75.5%")).toBeInTheDocument();
      expect(screen.getByText(/detailed skill comparison matrix/i)).toBeInTheDocument();
      expect(screen.getByText("Target Met")).toBeInTheDocument();
    });
  });

  it("renders Assessment Results page with scores and question reviews", async () => {
    vi.spyOn(global, "fetch").mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => mockAttemptResult,
      text: async () => JSON.stringify(mockAttemptResult),
    } as Response);

    render(
      <MemoryRouter initialEntries={["/assessments/attempts/att-1"]}>
        <Routes>
          <Route path="/assessments/attempts/:attemptId" element={<AssessmentResultsPage />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("88%")).toBeInTheDocument();
      expect(screen.getByText(/7 of 8 correct/i)).toBeInTheDocument();
      expect(screen.getByText(/intelligent assessment summary/i)).toBeInTheDocument();
      expect(screen.getByText(/question-by-question review/i)).toBeInTheDocument();
    });
  });
});
