import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "@/context/AuthContext";
import { RoadmapDashboardPage } from "@/pages/RoadmapDashboardPage";
import { RoadmapSetupPage } from "@/pages/RoadmapSetupPage";
import { RoadmapTimelinePage } from "@/pages/RoadmapTimelinePage";
import type { CareerRoleSummary, SkillGapAnalysisResponse } from "@/types/phase2";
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
      skill_category: "Frontend",
      required_proficiency: 4,
      required_proficiency_label: "Advanced",
      current_proficiency: 2.0,
      current_proficiency_label: "Elementary",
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

function makeRoadmap(overrides?: Partial<RoadmapDetail>): RoadmapDetail {
  return {
    id: "rm-1",
    user_id: "u-1",
    career_role_id: "c1-uuid",
    career_title: "Full Stack Developer",
    career_category: "Software Engineering",
    title: "Full Stack Mastery Plan",
    description: "12-week tailored roadmap.",
    duration_weeks: 12,
    weekly_learning_hours: 10,
    status: "active",
    generation_method: "deterministic+ai",
    generation_version: 2,
    created_at: "2026-12-01T08:00:00Z",
    updated_at: "2026-12-01T08:05:00Z",
    phases: [
      {
        id: "ph-1",
        roadmap_id: "rm-1",
        phase_title: "Foundations & Core Architecture",
        description: "Core frontend & API building blocks.",
        sequence_number: 1,
        start_week: 1,
        end_week: 4,
        status: "in_progress",
        total_hours: 8.0,
        completed_hours: 0.0,
        completed_items_count: 0,
        total_items_count: 2,
        items: [
          {
            id: "it-1",
            roadmap_phase_id: "ph-1",
            title: "Build React Hooks Workshop",
            description: "State management and custom hooks.",
            related_skill_id: "s1",
            related_skill_name: "React",
            learning_objective: "Master hooks lifecycle.",
            task_type: "practice",
            estimated_hours: 4.0,
            difficulty: 2,
            sequence_number: 1,
            due_date: null,
            status: "pending",
            completed_at: null,
            skipped_reason: null,
            resources: [
              {
                id: "r-1",
                roadmap_item_id: "it-1",
                title: "React Official Docs",
                resource_type: "documentation",
                url: "https://react.dev/learn",
                description: "Verified React guide.",
                is_verified: true,
                verification_status: "verified",
              },
              {
                id: "r-2",
                roadmap_item_id: "it-1",
                title: "Community Hooks Notes",
                resource_type: "article",
                url: "javascript:alert(1)",
                description: "Suggested reading with unsafe url test.",
                is_verified: false,
                verification_status: "suggested",
              },
              {
                id: "r-3",
                roadmap_item_id: "it-1",
                title: "Local Sandbox Exercise",
                resource_type: "practice",
                url: null,
                description: "Unverified local drill.",
                is_verified: false,
                verification_status: "unverified",
              },
            ],
          },
          {
            id: "it-2",
            roadmap_phase_id: "ph-1",
            title: "Complete FastAPI Security Quiz",
            description: "JWT verification drill.",
            related_skill_id: "s2",
            related_skill_name: "FastAPI",
            learning_objective: "Secure REST endpoints.",
            task_type: "assessment",
            estimated_hours: 4.0,
            difficulty: 3,
            sequence_number: 2,
            due_date: null,
            status: "completed",
            completed_at: "2026-12-01T08:04:00Z",
            skipped_reason: null,
            resources: [],
          },
        ],
      },
    ],
    stats: {
      total_items: 2,
      completed_items: 1,
      in_progress_items: 0,
      pending_items: 1,
      skipped_items: 0,
      completion_percentage: 50.0,
      total_estimated_hours: 8.0,
      completed_hours: 4.0,
      remaining_hours: 4.0,
      weekly_workload_hours: 8.0,
      active_phase_index: 0,
    },
    latest_adaptation: {
      id: "log-1",
      roadmap_id: "rm-1",
      reason: "Assessment updated React proficiency",
      trigger_type: "assessment_result",
      changes_summary: "Adjusted remaining practice tasks.",
      affected_skills: ["React"],
      created_at: "2026-12-01T08:05:00Z",
    },
    revisions: [
      {
        id: "rev-2",
        roadmap_id: "rm-1",
        revision_number: 2,
        change_reason: "Assessment updated React proficiency",
        previous_snapshot: { pending_hours: 8 },
        updated_snapshot: { pending_hours: 4 },
        created_at: "2026-12-01T08:05:00Z",
      },
    ],
    recent_events: [
      {
        id: "ev-1",
        roadmap_id: "rm-1",
        roadmap_item_id: "it-2",
        event_type: "task_completed",
        event_metadata: { title: "Complete FastAPI Security Quiz" },
        created_at: "2026-12-01T08:04:00Z",
      },
    ],
    ...overrides,
  };
}

describe("Task 5: Learning Roadmap Redesign Suite", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("loads gap preview and sends Idempotency-Key on generation", async () => {
    const generated = makeRoadmap();
    const fetchMock = vi.spyOn(global, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/careers")) {
        return { ok: true, status: 200, json: async () => mockCareers, text: async () => JSON.stringify(mockCareers) } as Response;
      }
      if (url.includes("/skill-gaps")) {
        return { ok: true, status: 200, json: async () => mockGaps, text: async () => JSON.stringify(mockGaps) } as Response;
      }
      if (url.endsWith("/api/v1/roadmaps/generate") && init?.method === "POST") {
        return { ok: true, status: 201, json: async () => generated, text: async () => JSON.stringify(generated) } as Response;
      }
      if (url.endsWith("/api/v1/roadmaps/rm-1") || url.endsWith("/api/v1/roadmaps") || url.endsWith("/history")) {
        return { ok: true, status: 200, json: async () => (url.endsWith("/roadmaps") || url.endsWith("/history") ? [] : generated), text: async () => "{}" } as Response;
      }
      return { ok: false, status: 404, json: async () => ({}), text: async () => "{}" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/roadmaps/setup?careerId=c1-uuid"]}>
        <AuthProvider>
          <Routes>
            <Route path="/roadmaps/setup" element={<RoadmapSetupPage />} />
            <Route path="/roadmaps/:roadmapId" element={<RoadmapDashboardPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/skill coverage and gaps for full stack developer/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/available study hours/i), { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: /generate roadmap/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/v1/roadmaps/generate"),
        expect.objectContaining({
          method: "POST",
          headers: expect.any(Headers),
        }),
      );
      const generateCall = fetchMock.mock.calls.find(([reqUrl]) => String(reqUrl).endsWith("/api/v1/roadmaps/generate"));
      const reqHeaders = generateCall?.[1]?.headers as Headers | undefined;
      expect(reqHeaders?.get("Idempotency-Key")).toMatch(/^roadmap-gen-/);
      expect(screen.getByText("Full Stack Mastery Plan")).toBeInTheDocument();
    });
  });

  it("renders resources with distinct verification badges, filters unsafe URLs, and enforces task lifecycle transitions", async () => {
    const roadmap = makeRoadmap();
    const fetchMock = vi.spyOn(global, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/roadmaps/rm-1")) {
        return { ok: true, status: 200, json: async () => roadmap, text: async () => JSON.stringify(roadmap) } as Response;
      }
      if (url.endsWith("/api/v1/roadmaps")) {
        return { ok: true, status: 200, json: async () => [], text: async () => "[]" } as Response;
      }
      if (url.endsWith("/api/v1/roadmaps/rm-1/history")) {
        return { ok: true, status: 200, json: async () => [roadmap.latest_adaptation], text: async () => "[]" } as Response;
      }
      if (url.endsWith("/api/v1/roadmap-items/it-1/status") && init?.method === "PATCH") {
        return {
          ok: true,
          status: 200,
          json: async () => ({ ...roadmap.phases[0].items[0], status: "skipped" }),
          text: async () => "{}",
        } as Response;
      }
      return { ok: false, status: 404, json: async () => ({}), text: async () => "{}" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/roadmaps/rm-1"]}>
        <Routes>
          <Route path="/roadmaps/:roadmapId" element={<RoadmapDashboardPage />} />
        </Routes>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Build React Hooks Workshop")).toBeInTheDocument();
    });

    // Expand task to inspect ResourceCard & skip action
    fireEvent.click(screen.getByRole("button", { name: /expand task details for build react hooks workshop/i }));

    expect(screen.getByText("Verified")).toBeInTheDocument();
    expect(screen.getByText("Suggested")).toBeInTheDocument();
    expect(screen.getByText("Unverified")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /open documentation/i })).toHaveAttribute(
      "href",
      "https://react.dev/learn",
    );
    expect(screen.getByText(/external url unavailable/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /skip task/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/v1/roadmap-items/it-1/status"),
        expect.objectContaining({ method: "PATCH" }),
      );
    });

    // Inspect Revision History & Lifecycle Events
    fireEvent.click(screen.getByRole("button", { name: /revision history/i }));
    expect(screen.getByText(/revision #2/i)).toBeInTheDocument();
    expect(screen.getByText(/task completed/i)).toBeInTheDocument();
  });

  it("loads paginated revision and event history when has_more is true", async () => {
    const base = makeRoadmap({
      revisions: [
        {
          id: "rev-1",
          roadmap_id: "rm-1",
          revision_number: 1,
          change_reason: "Initial roadmap generation",
          previous_snapshot: {},
          updated_snapshot: { pending_hours: 8 },
          created_at: "2026-12-01T08:00:00Z",
        },
      ],
      recent_events: [
        {
          id: "ev-1",
          roadmap_id: "rm-1",
          roadmap_item_id: null,
          event_type: "roadmap_generated",
          event_metadata: {},
          created_at: "2026-12-01T08:00:00Z",
        },
      ],
      revisions_total: 2,
      revisions_limit: 1,
      revisions_has_more: true,
      events_total: 2,
      events_limit: 1,
      events_has_more: true,
    });
    const olderRevision = {
      id: "rev-0",
      roadmap_id: "rm-1",
      revision_number: 0,
      change_reason: "Older revision from page two",
      previous_snapshot: {},
      updated_snapshot: { pending_hours: 10 },
      created_at: "2026-11-30T08:00:00Z",
    };
    const olderEvent = {
      id: "ev-0",
      roadmap_id: "rm-1",
      roadmap_item_id: null,
      event_type: "roadmap_adapted",
      event_metadata: {},
      created_at: "2026-11-30T08:00:00Z",
    };
    vi.spyOn(global, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v1/roadmaps/rm-1/revisions")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            items: [olderRevision],
            total: 2,
            limit: 1,
            offset: 0,
            has_more: false,
          }),
          text: async () => "{}",
        } as Response;
      }
      if (url.includes("/api/v1/roadmaps/rm-1/events")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            items: [olderEvent],
            total: 2,
            limit: 1,
            offset: 0,
            has_more: false,
          }),
          text: async () => "{}",
        } as Response;
      }
      if (url.endsWith("/api/v1/roadmaps/rm-1")) {
        return { ok: true, status: 200, json: async () => base, text: async () => "{}" } as Response;
      }
      return { ok: true, status: 200, json: async () => [], text: async () => "[]" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/roadmaps/rm-1"]}>
        <Routes>
          <Route path="/roadmaps/:roadmapId" element={<RoadmapDashboardPage />} />
        </Routes>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Build React Hooks Workshop")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /revision history/i }));
    await waitFor(() => {
      expect(screen.getByText(/roadmap revisions \(2\)/i)).toBeInTheDocument();
      expect(screen.getByText(/revision #0/i)).toBeInTheDocument();
      expect(screen.getByText(/lifecycle events \(2\)/i)).toBeInTheDocument();
      expect(screen.getByText(/roadmap adapted/i)).toBeInTheDocument();
    });
  });

  it("renders archived roadmap read-only badge and status", async () => {
    const archived = makeRoadmap({ status: "archived" });
    vi.spyOn(global, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/roadmaps/rm-1")) {
        return { ok: true, status: 200, json: async () => archived, text: async () => JSON.stringify(archived) } as Response;
      }
      return { ok: true, status: 200, json: async () => [], text: async () => "[]" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/roadmaps/rm-1"]}>
        <Routes>
          <Route path="/roadmaps/:roadmapId" element={<RoadmapDashboardPage />} />
        </Routes>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("ARCHIVED")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /archive roadmap/i })).not.toBeInTheDocument();
    });
  });

  it("renders empty state when no active roadmap exists and error message on failure", async () => {
    let fail = true;
    vi.spyOn(global, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (fail) {
        return {
          ok: false,
          status: 500,
          json: async () => ({ detail: "Roadmap API error" }),
          text: async () => JSON.stringify({ detail: "Roadmap API error" }),
        } as Response;
      }
      if (url.endsWith("/api/v1/roadmaps/active")) {
        return {
          ok: false,
          status: 404,
          json: async () => ({ detail: "No active roadmap found. Please generate one first." }),
          text: async () => JSON.stringify({ detail: "No active roadmap found. Please generate one first." }),
        } as Response;
      }
      return { ok: true, status: 200, json: async () => [], text: async () => "[]" } as Response;
    });

    const { unmount } = render(
      <MemoryRouter initialEntries={["/roadmaps"]}>
        <RoadmapDashboardPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/roadmap api error/i);
    });
    unmount();

    fail = false;
    render(
      <MemoryRouter initialEntries={["/roadmaps"]}>
        <RoadmapDashboardPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /no active roadmap found/i })).toBeInTheDocument();
    });
  });

  it("renders RoadmapTimelinePage phase stepper and tasks", async () => {
    const roadmap = makeRoadmap();
    vi.spyOn(global, "fetch").mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => roadmap,
      text: async () => JSON.stringify(roadmap),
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
      expect(screen.getByText("Foundations & Core Architecture")).toBeInTheDocument();
      expect(screen.getByText("Build React Hooks Workshop")).toBeInTheDocument();
    });
  });
});
