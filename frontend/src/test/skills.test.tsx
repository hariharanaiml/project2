import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { MySkillsPage } from "@/pages/MySkillsPage";
import type {
  AssessmentAttemptSummary,
  CareerMatchesResponse,
  CareerRoleSummary,
  SkillGapAnalysisResponse,
  SkillPublic,
  StudentSkill,
} from "@/types/phase2";

const mockMySkills: StudentSkill[] = [
  {
    skill_id: "s-1",
    skill_slug: "react",
    skill_name: "React",
    skill_category: "Web Development",
    proficiency_level: 4.3,
    proficiency_label: "Advanced",
    evidence_source: "assessment",
    is_verified: true,
    assessment_score_pct: 92,
    last_assessed_at: "2026-11-28T10:00:00Z",
  },
  {
    skill_id: "s-2",
    skill_slug: "python",
    skill_name: "Python",
    skill_category: "Programming Languages",
    proficiency_level: 2.2,
    proficiency_label: "Elementary",
    evidence_source: "self_reported",
    is_verified: false,
    assessment_score_pct: null,
    last_assessed_at: null,
  },
];

const mockCatalogue: SkillPublic[] = [
  {
    id: "s-1",
    slug: "react",
    name: "React",
    category: "Web Development",
    description: "Component-based UI library for building interactive web applications.",
  },
  {
    id: "s-2",
    slug: "python",
    name: "Python",
    category: "Programming Languages",
    description: "General-purpose programming language for backend APIs and data engineering.",
  },
  {
    id: "s-3",
    slug: "docker",
    name: "Docker",
    category: "Cloud and DevOps",
    description: "Container runtime for reproducible builds and deployments.",
  },
];

const mockCareers: CareerRoleSummary[] = [
  {
    id: "c-1",
    slug: "full-stack-developer",
    title: "Full Stack Developer",
    category: "Software Engineering",
    description: "End-to-end web development.",
    typical_tools: ["React", "FastAPI", "Docker"],
    top_skills: [
      {
        skill_id: "s-1",
        skill_slug: "react",
        skill_name: "React",
        skill_category: "Web Development",
        required_proficiency: 4,
        required_proficiency_label: "Advanced",
        importance_weight: 1.0,
        importance_label: "Critical",
      },
      {
        skill_id: "s-3",
        skill_slug: "docker",
        skill_name: "Docker",
        skill_category: "Cloud and DevOps",
        required_proficiency: 3,
        required_proficiency_label: "Intermediate",
        importance_weight: 0.7,
        importance_label: "High",
      },
    ],
    has_assessment: true,
  },
];

const mockMatches: CareerMatchesResponse = {
  disclaimer: "Evidence-based match score.",
  matches: [
    {
      career_role_id: "c-1",
      slug: "full-stack-developer",
      title: "Full Stack Developer",
      category: "Software Engineering",
      match_score: 82.0,
      evidence_coverage_pct: 66.0,
      confidence_level: "moderate",
      matching_skills: ["React"],
      missing_or_weak_skills: ["Docker"],
      unknown_skills: ["Docker"],
      score_breakdown: {
        skill_alignment_score: 80,
        interest_alignment_score: 85,
        preferred_career_bonus: 100,
        skill_weight: 0.75,
        interest_weight: 0.15,
        preferred_career_weight: 0.1,
      },
      explanation: "Strong React alignment.",
      ai_insight: null,
      insight_source: "deterministic_fallback",
    },
  ],
};

const mockGaps: SkillGapAnalysisResponse = {
  career_role_id: "c-1",
  career_title: "Full Stack Developer",
  career_category: "Software Engineering",
  overall_gap_score: 30.0,
  readiness_alignment_pct: 70.0,
  evidence_coverage_pct: 66.0,
  skills: [
    {
      skill_id: "s-1",
      skill_slug: "react",
      skill_name: "React",
      skill_category: "Web Development",
      required_proficiency: 4,
      required_proficiency_label: "Advanced",
      current_proficiency: 4.3,
      current_proficiency_label: "Advanced",
      gap: 0,
      importance_weight: 1.0,
      importance_label: "Critical",
      evidence_source: "assessment",
      is_verified: true,
      status: "met",
      priority_score: 0,
    },
    {
      skill_id: "s-2",
      skill_slug: "python",
      skill_name: "Python",
      skill_category: "Programming Languages",
      required_proficiency: 4,
      required_proficiency_label: "Advanced",
      current_proficiency: 2.2,
      current_proficiency_label: "Elementary",
      gap: 1.8,
      importance_weight: 0.9,
      importance_label: "High",
      evidence_source: "self_reported",
      is_verified: false,
      status: "needs_improvement",
      priority_score: 1.62,
    },
    {
      skill_id: "s-3",
      skill_slug: "docker",
      skill_name: "Docker",
      skill_category: "Cloud and DevOps",
      required_proficiency: 3,
      required_proficiency_label: "Intermediate",
      current_proficiency: null,
      current_proficiency_label: "Unknown",
      gap: 3.0,
      importance_weight: 0.7,
      importance_label: "High",
      evidence_source: "unknown",
      is_verified: false,
      status: "unknown",
      priority_score: 2.1,
    },
  ],
  priority_skills: [
    {
      skill_id: "s-2",
      skill_slug: "python",
      skill_name: "Python",
      skill_category: "Programming Languages",
      required_proficiency: 4,
      required_proficiency_label: "Advanced",
      current_proficiency: 2.2,
      current_proficiency_label: "Elementary",
      gap: 1.8,
      importance_weight: 0.9,
      importance_label: "High",
      evidence_source: "self_reported",
      is_verified: false,
      status: "needs_improvement",
      priority_score: 1.62,
    },
  ],
  insights: {
    summary: "Prioritize Python and Docker.",
    strongest_areas: ["React"],
    priority_focus_areas: ["Python", "Docker"],
    beginner_explanation: "Verify Docker via assessment.",
    source: "deterministic_fallback",
  },
};

const mockAttempts: AssessmentAttemptSummary[] = [
  {
    attempt_id: "att-1",
    assessment_id: "a-1",
    career_role_id: "c-1",
    career_title: "Full Stack Developer",
    status: "submitted",
    score_percentage: 92,
    correct_count: 7,
    total_questions: 8,
    started_at: "2026-11-28T10:00:00Z",
    submitted_at: "2026-11-28T10:12:00Z",
  },
];

describe("Skill Intelligence Experience (MySkillsPage)", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders KPI overview, charts, categorized skills, career comparison, and expandable skill detail panel", async () => {
    vi.spyOn(global, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/students/me/skills")) {
        return { ok: true, status: 200, json: async () => mockMySkills, text: async () => JSON.stringify(mockMySkills) } as Response;
      }
      if (url.endsWith("/api/v1/skills")) {
        return { ok: true, status: 200, json: async () => mockCatalogue, text: async () => JSON.stringify(mockCatalogue) } as Response;
      }
      if (url.endsWith("/api/v1/careers")) {
        return { ok: true, status: 200, json: async () => mockCareers, text: async () => JSON.stringify(mockCareers) } as Response;
      }
      if (url.endsWith("/api/v1/students/me/career-matches")) {
        return { ok: true, status: 200, json: async () => mockMatches, text: async () => JSON.stringify(mockMatches) } as Response;
      }
      if (url.endsWith("/api/v1/assessments/attempts")) {
        return { ok: true, status: 200, json: async () => mockAttempts, text: async () => JSON.stringify(mockAttempts) } as Response;
      }
      if (url.includes("/skill-gaps")) {
        return { ok: true, status: 200, json: async () => mockGaps, text: async () => JSON.stringify(mockGaps) } as Response;
      }
      return { ok: false, status: 404, json: async () => ({ detail: "Not found" }), text: async () => "{}" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/skills"]}>
        <MySkillsPage />
      </MemoryRouter>,
    );

    await waitFor(
      () => {
        expect(screen.getByText(/evidence & proficiency distribution/i)).toBeInTheDocument();
        expect(screen.getByText(/skill category breakdown/i)).toBeInTheDocument();
        expect(screen.getByText(/current vs\. target proficiency/i)).toBeInTheDocument();
        expect(screen.getByText(/benchmarked against full stack developer requirements/i)).toBeInTheDocument();
        expect(screen.getByText(/skill coverage by category/i)).toBeInTheDocument();
      },
      { timeout: 4000 },
    );

    // Filter to Self-Reported and verify Python stays distinct from verified React
    fireEvent.click(screen.getByRole("button", { name: /self-reported \(1\)/i }));
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Python" })).toBeInTheDocument();
      expect(screen.queryByRole("heading", { name: "React" })).not.toBeInTheDocument();
    });

    // Switch back to All and inspect React detail panel
    fireEvent.click(screen.getByRole("button", { name: /^all \(2\)$/i }));
    const inspectButtons = screen.getAllByRole("button", { name: /^inspect$/i });
    fireEvent.click(inspectButtons[0]);

    await waitFor(() => {
      expect(
        screen.getByText("Component-based UI library for building interactive web applications."),
      ).toBeInTheDocument();
      expect(screen.getByText(/recent role assessments/i)).toBeInTheDocument();
      expect(screen.getByText("92%")).toBeInTheDocument();
    });
  });

  it("renders error state when skill fetch fails", async () => {
    vi.spyOn(global, "fetch").mockImplementation(async () => ({
      ok: false,
      status: 503,
      json: async () => ({ detail: "Skill service offline" }),
      text: async () => JSON.stringify({ detail: "Skill service offline" }),
    } as Response));

    render(
      <MemoryRouter initialEntries={["/skills"]}>
        <MySkillsPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/unable to load skill profile/i)).toBeInTheDocument();
      expect(screen.getByText(/skill service offline/i)).toBeInTheDocument();
    });
  });
});
