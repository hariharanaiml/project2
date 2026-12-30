import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "@/context/AuthContext";
import { DashboardPage } from "@/pages/DashboardPage";
import type {
  AssessmentAttemptSummary,
  CareerMatchesResponse,
  StudentSkill,
} from "@/types/phase2";
import type { RoadmapDetail } from "@/types/roadmap";

const mockUser = {
  id: "u-1",
  email: "aarav@example.com",
  full_name: "Aarav Sharma",
  role: "student",
  onboarding_completed: true,
};

const mockProfile = {
  id: "p-1",
  user_id: "u-1",
  full_name: "Aarav Sharma",
  education_level: "undergraduate",
  institution: "NIT Trichy",
  degree: "B.Tech",
  specialization: "Computer Science",
  graduation_year: 2027,
  current_year_of_study: 3,
  weekly_learning_hours: 12,
  preferred_career: "Full Stack Developer",
  target_timeline: "6 months",
  interests: ["Web Systems", "Cloud Native"],
  self_reported_skills: ["Python"],
  onboarding_completed: true,
};

const mockSkills: StudentSkill[] = [
  {
    skill_id: "s-1",
    skill_slug: "react",
    skill_name: "React",
    skill_category: "Frontend",
    proficiency_level: 4.2,
    proficiency_label: "Advanced",
    evidence_source: "assessment",
    is_verified: true,
    assessment_score_pct: 90,
    last_assessed_at: "2026-11-29T10:00:00Z",
  },
  {
    skill_id: "s-2",
    skill_slug: "python",
    skill_name: "Python",
    skill_category: "Backend",
    proficiency_level: 2.0,
    proficiency_label: "Elementary",
    evidence_source: "self_reported",
    is_verified: false,
    assessment_score_pct: null,
    last_assessed_at: null,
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
      match_score: 88.5,
      evidence_coverage_pct: 75.0,
      confidence_level: "high",
      matching_skills: ["React"],
      missing_or_weak_skills: ["Docker"],
      unknown_skills: [],
      score_breakdown: {
        skill_alignment_score: 85,
        interest_alignment_score: 90,
        preferred_career_bonus: 100,
        skill_weight: 0.75,
        interest_weight: 0.15,
        preferred_career_weight: 0.1,
      },
      explanation: "Strong frontend evidence.",
      ai_insight: null,
      insight_source: "deterministic_fallback",
    },
  ],
};

const mockAttempts: AssessmentAttemptSummary[] = [
  {
    attempt_id: "att-1",
    assessment_id: "a-1",
    career_role_id: "c-1",
    career_title: "Full Stack Developer",
    status: "submitted",
    score_percentage: 87.5,
    correct_count: 7,
    total_questions: 8,
    started_at: "2026-11-29T10:00:00Z",
    submitted_at: "2026-11-29T10:15:00Z",
  },
];

const mockRoadmap: RoadmapDetail = {
  id: "rm-1",
  user_id: "u-1",
  career_role_id: "c-1",
  career_title: "Full Stack Developer",
  career_category: "Software Engineering",
  title: "Full Stack Mastery",
  description: "12-week roadmap",
  duration_weeks: 12,
  weekly_learning_hours: 12,
  status: "active",
  generation_method: "deterministic+ai",
  created_at: "2026-11-30T08:00:00Z",
  updated_at: "2026-11-30T08:00:00Z",
  phases: [
    {
      id: "ph-1",
      roadmap_id: "rm-1",
      phase_title: "Phase 1: Core Architecture",
      description: "Build core backend and frontend patterns.",
      sequence_number: 1,
      start_week: 1,
      end_week: 4,
      status: "in_progress",
      total_hours: 10,
      completed_hours: 4,
      completed_items_count: 1,
      total_items_count: 2,
      items: [
        {
          id: "it-1",
          roadmap_phase_id: "ph-1",
          title: "Containerize FastAPI Service",
          description: "Write multi-stage Dockerfile.",
          related_skill_id: "s-3",
          related_skill_name: "Docker",
          learning_objective: "Package backend APIs reliably.",
          task_type: "practice",
          estimated_hours: 4,
          difficulty: 2,
          sequence_number: 1,
          due_date: null,
          status: "in_progress",
          completed_at: null,
          skipped_reason: null,
          resources: [],
        },
      ],
    },
  ],
  stats: {
    total_items: 2,
    completed_items: 1,
    in_progress_items: 1,
    pending_items: 0,
    skipped_items: 0,
    completion_percentage: 50,
    total_estimated_hours: 10,
    completed_hours: 4,
    remaining_hours: 6,
    weekly_workload_hours: 8,
    active_phase_index: 0,
  },
  latest_adaptation: null,
};

describe("DashboardPage", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders personalized metrics, readiness score, verified vs self-reported skills, and roadmap tasks", async () => {
    localStorage.setItem("careeros_token", "test-jwt");

    vi.spyOn(global, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) {
        return { ok: true, status: 200, json: async () => mockUser, text: async () => JSON.stringify(mockUser) } as Response;
      }
      if (url.endsWith("/api/v1/students/me")) {
        return { ok: true, status: 200, json: async () => mockProfile, text: async () => JSON.stringify(mockProfile) } as Response;
      }
      if (url.endsWith("/api/v1/students/me/skills")) {
        return { ok: true, status: 200, json: async () => mockSkills, text: async () => JSON.stringify(mockSkills) } as Response;
      }
      if (url.endsWith("/api/v1/students/me/career-matches")) {
        return { ok: true, status: 200, json: async () => mockMatches, text: async () => JSON.stringify(mockMatches) } as Response;
      }
      if (url.includes("/skill-gaps")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ career_role_id: "c-1", career_title: "Full Stack Developer", career_category: "Software Engineering", overall_gap_score: 11, readiness_alignment_pct: 89.0, evidence_coverage_pct: 80, skills: [], priority_skills: [], insights: { summary: "", strongest_areas: [], priority_focus_areas: [], beginner_explanation: "", source: "deterministic_fallback" } }),
          text: async () => "{}",
        } as Response;
      }
      if (url.endsWith("/api/v1/roadmaps/active")) {
        return { ok: true, status: 200, json: async () => mockRoadmap, text: async () => JSON.stringify(mockRoadmap) } as Response;
      }
      if (url.endsWith("/api/v1/assessments/attempts")) {
        return { ok: true, status: 200, json: async () => mockAttempts, text: async () => JSON.stringify(mockAttempts) } as Response;
      }
      return { ok: false, status: 404, json: async () => ({}), text: async () => "{}" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <AuthProvider>
          <DashboardPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /welcome back, aarav/i })).toBeInTheDocument();
      expect(screen.getByText("89.0%")).toBeInTheDocument();
      expect(screen.getByText("88.5% match")).toBeInTheDocument();
      expect(screen.getByText(/1 verified · 1 unverified · 1 self-reported · 0 other/i)).toBeInTheDocument();
      expect(screen.getByText("Phase 1: Core Architecture")).toBeInTheDocument();
      expect(screen.getByText("Containerize FastAPI Service")).toBeInTheDocument();
      expect(screen.getAllByText("50%").length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText("4.0h")).toBeInTheDocument();
    });
  });

  it("renders graceful fallbacks when core dashboard calls fail", async () => {
    vi.spyOn(global, "fetch").mockImplementation(async () => ({
      ok: false,
      status: 500,
      json: async () => ({ detail: "Backend unavailable" }),
      text: async () => JSON.stringify({ detail: "Backend unavailable" }),
    } as Response));

    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <AuthProvider>
          <DashboardPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Roadmap unavailable")).toBeInTheDocument();
      expect(screen.getByText("Career matches unavailable")).toBeInTheDocument();
      expect(screen.getByText("Skill evidence unavailable")).toBeInTheDocument();
      expect(screen.getByText("Assessment history unavailable")).toBeInTheDocument();
    });
  });
});
