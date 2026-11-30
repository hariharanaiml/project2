import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "@/context/AuthContext";
import { RoadmapDashboardPage } from "@/pages/RoadmapDashboardPage";
import { RoadmapSetupPage } from "@/pages/RoadmapSetupPage";
import { RoadmapTimelinePage } from "@/pages/RoadmapTimelinePage";
import type { CareerRoleDetail, CareerRoleSummary, SkillGapAnalysisResponse } from "@/types/phase2";
import type { RoadmapDetail } from "@/types/roadmap";

const mockCareers: CareerRoleSummary[] = [
  {
    id: "c1-uuid",
    slug: "full-stack-developer",
    title: "Full Stack Developer",
    category: "Software Engineering",
    description: "End-to-end web development.",
    typical_tools: ["React", "FastAPI"],
    top_skills: [],
    has_assessment: true,
  },
];

const mockDetail: CareerRoleDetail = {
  id: "c1-uuid",
  slug: "full-stack-developer",
  title: "Full Stack Developer",
  category: "Software Engineering",
  description: "End-to-end web development.",
  responsibilities: [],
  recommended_beginner_knowledge: [],
  typical_tools: ["React", "FastAPI"],
  example_projects: [],
  required_skills: [],
  assessment_id: "a1-uuid",
  question_count: 8,
};

const mockGaps: SkillGapAnalysisResponse = {
  career_role_id: "c1-uuid",
  career_title: "Full Stack Developer",
  career_category: "Software Engineering",
  overall_gap_score: 40.0,
  readiness_alignment_pct: 60.0,
  evidence_coverage_pct: 50.0,
  skills: [
    {
      skill_id: "s1",
      skill_slug: "react",
      skill_name: "React",
      skill_category: "Frontend Development",
      required_proficiency: 4,
      required_proficiency_label: "Advanced",
      current_proficiency: 2.0,
      current_proficiency_label: "Basic",
      gap: 2.0,
      importance_weight: 1.0,
      importance_label: "Critical",
      evidence_source: "assessment",
      is_verified: true,
      status: "needs_improvement",
      priority_score: 2.0,
    },
  ],
  priority_skills: [],
  insights: {
    summary: "Focus on React.",
    strongest_areas: [],
    priority_focus_areas: ["React"],
    beginner_explanation: "Practice React.",
    source: "deterministic_fallback",
  },
};

const mockRoadmap: RoadmapDetail = {
  id: "rm-1",
  user_id: "u-1",
  career_role_id: "c1-uuid",
  career_title: "Full Stack Developer",
  career_category: "Software Engineering",
  title: "Personalized Full Stack Developer Learning Roadmap",
  description: "12-week tailored plan for your weekly budget of 10 hours.",
  duration_weeks: 12,
  weekly_learning_hours: 10,
  status: "active",
  generation_method: "deterministic+ai",
  created_at: "2026-11-30T09:00:00Z",
  updated_at: "2026-11-30T09:00:00Z",
  phases: [
    {
      id: "ph-1",
      roadmap_id: "rm-1",
      phase_title: "Phase 1: Foundations & Core Competencies",
      description: "Build core syntax and patterns.",
      sequence_number: 1,
      start_week: 1,
      end_week: 3,
      status: "in_progress",
      total_hours: 6.0,
      completed_hours: 0.0,
      completed_items_count: 0,
      total_items_count: 1,
      items: [
        {
          id: "it-1",
          roadmap_phase_id: "ph-1",
          title: "Master React Fundamentals",
          description: "Component lifecycle and hooks.",
          related_skill_id: "s1",
          related_skill_name: "React",
          learning_objective: "Understand React hooks and state.",
          task_type: "concept",
          estimated_hours: 3.0,
          difficulty: 2,
          sequence_number: 1,
          due_date: null,
          status: "pending",
          completed_at: null,
          skipped_reason: null,
          resources: [
            {
              id: "res-1",
              roadmap_item_id: "it-1",
              title: "React Official Documentation",
              resource_type: "documentation",
              url: "https://react.dev/learn",
              description: "Official React docs.",
              is_verified: true,
            },
          ],
        },
      ],
    },
  ],
  stats: {
    total_items: 1,
    completed_items: 0,
    in_progress_items: 0,
    pending_items: 1,
    skipped_items: 0,
    completion_percentage: 0.0,
    total_estimated_hours: 3.0,
    completed_hours: 0.0,
    remaining_hours: 3.0,
    weekly_workload_hours: 3.0,
    active_phase_index: 0,
  },
    latest_adaptation: {
    id: "log-1",
    roadmap_id: "rm-1",
    reason: "Assessment completed with score 85%",
    trigger_type: "assessment_result",
    changes_summary: "Adjusted practice hours based on verified evidence.",
    affected_skills: ["React"],
    created_at: "2026-11-30T09:05:00Z",
  },
  revisions: [
    {
      id: "rev-2",
      roadmap_id: "rm-1",
      revision_number: 2,
      change_reason: "Assessment completed with score 85%",
      previous_snapshot: { pending_hours: 6.0 },
      updated_snapshot: { pending_hours: 3.0 },
      created_at: "2026-11-30T09:05:00Z",
    },
  ],
};

describe("Phase 3 Roadmap Frontend Suite", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders Roadmap Setup page with career selection and skill gaps", async () => {
    vi.spyOn(global, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v1/careers/c1-uuid/skill-gaps") || url.includes("/skill-gaps")) {
        return { ok: true, status: 200, json: async () => mockGaps, text: async () => JSON.stringify(mockGaps) } as Response;
      }
      if (url.includes("/api/v1/careers/c1-uuid")) {
        return { ok: true, status: 200, json: async () => mockDetail, text: async () => JSON.stringify(mockDetail) } as Response;
      }
      if (url.includes("/api/v1/careers")) {
        return { ok: true, status: 200, json: async () => mockCareers, text: async () => JSON.stringify(mockCareers) } as Response;
      }
      return { ok: true, status: 200, json: async () => ({}), text: async () => "{}" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/roadmaps/setup"]}>
        <AuthProvider>
          <RoadmapSetupPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(screen.getByRole("heading", { name: /design your personalised learning roadmap/i })).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("Full Stack Developer")).toBeInTheDocument();
      expect(screen.getByText(/skill coverage and gaps for full stack developer/i)).toBeInTheDocument();
    });
  });

  it("renders Roadmap Dashboard with progress, adaptation notice, and task completion", async () => {
    const fetchMock = vi.spyOn(global, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/complete")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ ...mockRoadmap.phases[0].items[0], status: "completed" }),
          text: async () => JSON.stringify({ ...mockRoadmap.phases[0].items[0], status: "completed" }),
        } as Response;
      }
      return {
        ok: true,
        status: 200,
        json: async () => mockRoadmap,
        text: async () => JSON.stringify(mockRoadmap),
      } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/roadmaps/rm-1"]}>
        <Routes>
          <Route path="/roadmaps/:roadmapId" element={<RoadmapDashboardPage />} />
        </Routes>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Personalized Full Stack Developer Learning Roadmap")).toBeInTheDocument();
      expect(screen.getByText(/adaptive update/i)).toBeInTheDocument();
      expect(screen.getByText("Master React Fundamentals")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^complete$/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/v1/roadmap-items/it-1/complete"),
        expect.objectContaining({ method: "POST" }),
      );
    });

    // Toggle Revision History panel
    fireEvent.click(screen.getByRole("button", { name: /revision history/i }));
    await waitFor(() => {
      expect(screen.getByText(/revision #2/i)).toBeInTheDocument();
    });
  });

  it("renders Roadmap Timeline page with phases and milestones", async () => {
    vi.spyOn(global, "fetch").mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => mockRoadmap,
      text: async () => JSON.stringify(mockRoadmap),
    } as Response);

    render(
      <MemoryRouter initialEntries={["/roadmaps/rm-1/timeline"]}>
        <Routes>
          <Route path="/roadmaps/:roadmapId/timeline" element={<RoadmapTimelinePage />} />
        </Routes>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/visual timeline/i)).toBeInTheDocument();
      expect(screen.getByText("Phase 1: Foundations & Core Competencies")).toBeInTheDocument();
      expect(screen.getByText("Master React Fundamentals")).toBeInTheDocument();
    });
  });
});
