import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { GitHubIntelligencePage } from "@/pages/GitHubIntelligencePage";
import { MockInterviewsPage } from "@/pages/MockInterviewsPage";
import { PortfolioPage } from "@/pages/PortfolioPage";
import { ProjectMentorPage } from "@/pages/ProjectMentorPage";
import { PublicPortfolioPage } from "@/pages/PublicPortfolioPage";
import { ReadinessSimulatorPage } from "@/pages/ReadinessSimulatorPage";

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    text: async () => JSON.stringify(body),
  } as Response;
}

describe("Standout CareerOS AI Feature Pages", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders GitHubIntelligencePage and analyzes a public repository", async () => {
    const analysis = {
      id: "an-1",
      user_id: "u-1",
      student_project_id: null,
      repo_full_name: "acme/fastapi-app",
      repo_url: "https://github.com/acme/fastapi-app",
      is_private: false,
      analysis_status: "completed",
      metadata_summary: {},
      languages: { Python: 12000 },
      detected_technologies: ["FastAPI", "PostgreSQL"],
      directory_summary: ["app/", "tests/"],
      has_tests: true,
      has_ci: true,
      has_docs: true,
      test_coverage_pct: null,
      detected_skill_candidates: [
        {
          skill_slug: "fastapi",
          skill_name: "FastAPI",
          confidence: 0.72,
          verification_status: "candidate",
          signals: ["requirements.txt"],
        },
      ],
      untrusted_warnings: [],
      analyzed_at: "2026-12-30T10:00:00Z",
    };

    vi.spyOn(global, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/github/connection")) return jsonResponse({ detail: "Not found" }, 404);
      if (url.includes("/api/v1/github/analyses")) return jsonResponse([]);
      if (url.includes("/api/v1/github/analyze") && init?.method === "POST") return jsonResponse(analysis, 201);
      return jsonResponse({}, 404);
    });

    render(
      <MemoryRouter>
        <GitHubIntelligencePage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /github project intelligence/i })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /^analyze$/i })).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/github repository url or owner\/repo/i), {
      target: { value: "acme/fastapi-app" },
    });
    fireEvent.submit(screen.getByLabelText(/github repository url or owner\/repo/i).closest("form")!);

    await waitFor(() => {
      expect(screen.getAllByText("acme/fastapi-app").length).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByText("candidate").length).toBeGreaterThanOrEqual(1);
    });
  });

  it("renders ProjectMentorPage and submits a mentor question", async () => {
    const project = {
      id: "proj-1",
      career_role_id: "c-1",
      career_title: "Backend Developer",
      project_template_id: null,
      title: "API Gateway",
      description: "Build a reliable FastAPI gateway",
      difficulty: 3,
      status: "active",
      progress_pct: 50,
      estimated_hours: 16,
      tech_stack: ["FastAPI", "PostgreSQL"],
      repository_url: null,
      demo_url: null,
      milestone_count: 1,
      completed_milestone_count: 0,
      created_at: "2026-12-30T10:00:00Z",
      updated_at: "2026-12-30T10:00:00Z",
    };
    const detail = {
      ...project,
      user_id: "u-1",
      career_category: "Software Engineering",
      target_skill_slugs: ["fastapi"],
      learning_outcomes: [],
      started_at: "2026-12-30T10:00:00Z",
      submitted_at: null,
      completed_at: null,
      milestones: [
        {
          id: "ms-1",
          student_project_id: "proj-1",
          sequence_number: 1,
          title: "Design schema",
          description: "Create tables",
          status: "pending",
          target_skill_id: null,
          target_skill_name: null,
          estimated_hours: 4,
          completion_notes: null,
          completed_at: null,
        },
      ],
      evidence_submissions: [],
    };
    const mentorLog = {
      id: "ml-1",
      student_project_id: "proj-1",
      mentor_topic: "architecture",
      question: "How should I structure rate limiting?",
      guidance: {
        summary: "Use sliding-window middleware backed by PostgreSQL.",
        recommendations: ["Trust X-Forwarded-For only from configured proxies."],
        architecture_notes: [],
        implementation_steps: [],
        testing_checklist: ["Add concurrency test"],
        warnings: [],
        next_milestone_focus: null,
      },
      ai_metadata: {},
      created_at: "2026-12-30T10:05:00Z",
    };

    vi.spyOn(global, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/v1/projects/recommendations")) {
        return jsonResponse({ career_role_id: "c-1", career_title: "Backend Developer", experience_level: "beginner", recommendations: [] });
      }
      if (url.includes("/api/v1/projects/proj-1/mentor/history")) return jsonResponse([]);
      if (url.endsWith("/api/v1/projects/proj-1/mentor") && init?.method === "POST") return jsonResponse(mentorLog, 201);
      if (url.endsWith("/api/v1/projects/proj-1")) return jsonResponse(detail);
      if (url.includes("/api/v1/projects")) return jsonResponse([project]);
      return jsonResponse({}, 404);
    });

    render(
      <MemoryRouter>
        <ProjectMentorPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getAllByText("API Gateway").length).toBeGreaterThanOrEqual(1);
    });

    fireEvent.change(screen.getByLabelText(/question for ai project mentor/i), {
      target: { value: "How should I structure rate limiting?" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^ask$/i }));

    await waitFor(() => {
      expect(screen.getByText(/sliding-window middleware/i)).toBeInTheDocument();
    });
  });

  it("renders ReadinessSimulatorPage and executes a what-if simulation", async () => {
    vi.spyOn(global, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/careers")) {
        return jsonResponse([
          { id: "c-1", slug: "backend-developer", title: "Backend Developer", category: "Engineering", description: "", typical_tools: [], top_skills: [], has_assessment: true },
        ]);
      }
      if (url.endsWith("/api/v1/simulator/scenarios")) return jsonResponse([]);
      if (url.includes("/skill-gaps")) {
        return jsonResponse({
          career_role_id: "c-1",
          career_title: "Backend Developer",
          career_category: "Engineering",
          overall_gap_score: 40,
          readiness_alignment_pct: 60,
          evidence_coverage_pct: 50,
          skills: [
            {
              skill_id: "s-1",
              skill_slug: "python",
              skill_name: "Python",
              skill_category: "Languages",
              required_proficiency: 4,
              required_proficiency_label: "Advanced",
              current_proficiency: 2,
              current_proficiency_label: "Elementary",
              gap: 2,
              importance_weight: 1,
              importance_label: "Critical",
              evidence_source: "assessment",
              is_verified: true,
              status: "needs_improvement",
              priority_score: 2,
            },
          ],
          priority_skills: [],
          insights: { summary: "", strongest_areas: [], priority_focus_areas: [], beginner_explanation: "", source: "deterministic_fallback" },
        });
      }
      if (url.endsWith("/api/v1/simulator/readiness") && init?.method === "POST") {
        return jsonResponse({
          scenario_id: null,
          scenario_title: "What-If Readiness Scenario",
          career_role_id: "c-1",
          career_title: "Backend Developer",
          disclaimer: "Not a guarantee of employment.",
          mutates_real_evidence: false,
          current_readiness_pct: 60,
          projected_readiness_pct: 82.5,
          readiness_delta_pct: 22.5,
          current_gap_score: 40,
          projected_gap_score: 17.5,
          current_evidence_coverage_pct: 50,
          projected_evidence_coverage_pct: 100,
          current_match_score: 65,
          projected_match_score: 85,
          skill_changes: [],
          remaining_gaps: [],
          assumptions: [],
          calculation_explanation: "Weighted skill gap simulation.",
        });
      }
      return jsonResponse({}, 404);
    });

    render(
      <MemoryRouter>
        <ReadinessSimulatorPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Python")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /run simulation/i }));

    await waitFor(() => {
      expect(screen.getByText("82.5%")).toBeInTheDocument();
      expect(screen.getByText(/not a guarantee of employment/i)).toBeInTheDocument();
    });
  });

  it("renders MockInterviewsPage and creates a session", async () => {
    const session = {
      id: "int-1",
      user_id: "u-1",
      career_role_id: "c-1",
      career_title: "Backend Developer",
      student_project_id: null,
      difficulty: "standard",
      status: "in_progress",
      question_count: 3,
      overall_score: null,
      rubric_summary: null,
      weak_competencies: [],
      recommended_learning_tasks: [],
      overall_feedback: null,
      ai_metadata: {},
      questions: [
        {
          id: "q-1",
          sequence_number: 1,
          question_type: "technical",
          target_skill_id: "s-1",
          target_skill_name: "Python",
          difficulty: 3,
          prompt: "Explain FastAPI dependency injection.",
          max_score: 5,
        },
      ],
      evaluations: [],
      started_at: "2026-12-30T10:00:00Z",
      submitted_at: null,
      evaluated_at: null,
    };

    vi.spyOn(global, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/careers")) {
        return jsonResponse([
          { id: "c-1", slug: "backend-developer", title: "Backend Developer", category: "Engineering", description: "", typical_tools: [], top_skills: [], has_assessment: true },
        ]);
      }
      if (url.endsWith("/api/v1/interviews/sessions") && init?.method === "POST") return jsonResponse(session, 201);
      if (url.endsWith("/api/v1/interviews/sessions")) return jsonResponse([]);
      return jsonResponse({}, 404);
    });

    render(
      <MemoryRouter>
        <MockInterviewsPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /create interview session/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /create interview session/i }));

    await waitFor(() => {
      expect(screen.getByText(/explain fastapi dependency injection/i)).toBeInTheDocument();
    });
  });

  it("renders PortfolioPage and PublicPortfolioPage", async () => {
    vi.spyOn(global, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/portfolio")) {
        return jsonResponse({
          id: "pf-1",
          user_id: "u-1",
          headline: "Aspiring Backend Engineer",
          bio: "Building reliable APIs.",
          target_career_id: "c-1",
          is_public: true,
          visibility_settings: {
            show_verified_skills: true,
            show_self_reported_skills: false,
            show_assessments: true,
            show_completed_projects: true,
            show_github_evidence: true,
            show_roadmap_progress: true,
            show_readiness_summary: true,
          },
          contents: {
            verified_skills: [
              { skill_name: "Python", skill_category: "Languages", proficiency_level: 4, proficiency_label: "Advanced", evidence_source: "assessment", is_verified: true },
            ],
            unverified_skills: [],
            assessments: [],
            completed_projects: [],
            github_evidence: [],
            roadmap_progress: [],
            readiness_summary: null,
          },
          share_links: [],
          last_synced_at: "2026-12-30T10:00:00Z",
          created_at: "2026-12-30T10:00:00Z",
          updated_at: "2026-12-30T10:00:00Z",
        });
      }
      if (url.includes("/api/v1/public/portfolios/share-abc")) {
        return jsonResponse({
          student_display_name: "Aarav S.",
          headline: "Aspiring Backend Engineer",
          bio: "Public view bio.",
          verified_skills: [
            { skill_name: "Python", skill_category: "Languages", proficiency_level: 4, proficiency_label: "Advanced", evidence_source: "assessment", is_verified: true },
          ],
          unverified_skills: [],
          assessments: [],
          completed_projects: [],
          github_evidence: [],
          roadmap_progress: [],
          readiness_summary: null,
          last_synced_at: "2026-12-30T10:00:00Z",
        });
      }
      return jsonResponse({}, 404);
    });

    const { unmount } = render(
      <MemoryRouter>
        <PortfolioPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByDisplayValue("Aspiring Backend Engineer")).toBeInTheDocument();
      expect(screen.getByText(/python \(advanced\)/i)).toBeInTheDocument();
    });
    unmount();

    render(
      <MemoryRouter initialEntries={["/p/share-abc"]}>
        <Routes>
          <Route path="/p/:shareToken" element={<PublicPortfolioPage />} />
        </Routes>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Aarav S.")).toBeInTheDocument();
      expect(screen.getByText("Public view bio.")).toBeInTheDocument();
    });
  });
});
