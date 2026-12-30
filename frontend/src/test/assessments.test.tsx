import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AssessmentResultsPage } from "@/pages/AssessmentResultsPage";
import { AssessmentsPage } from "@/pages/AssessmentsPage";
import { CareerAssessmentPage } from "@/pages/CareerAssessmentPage";
import type {
  AssessmentAttemptResult,
  AssessmentAttemptSummary,
  AssessmentPublic,
  AttemptCreateResponse,
  CareerRoleSummary,
} from "@/types/phase2";

const mockCareers: CareerRoleSummary[] = [
  {
    id: "c-1",
    slug: "full-stack-developer",
    title: "Full Stack Developer",
    category: "Software Engineering",
    description: "End-to-end web application development.",
    typical_tools: ["React", "FastAPI"],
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
    ],
    has_assessment: true,
  },
];

const mockAssessment: AssessmentPublic = {
  id: "a-1",
  career_role_id: "c-1",
  career_title: "Full Stack Developer",
  title: "Full Stack Technical Benchmark",
  description: "Evaluates core frontend and API engineering concepts.",
  estimated_minutes: 15,
  question_count: 2,
  questions: [
    {
      id: "q-1",
      skill_id: "s-1",
      skill_name: "React",
      prompt: "Why should list items in React have stable keys?",
      options: ["Reconciliation tracking", "CSS styling", "Routing speed", "None"],
      difficulty: 2,
      order_index: 1,
    },
    {
      id: "q-2",
      skill_id: "s-2",
      skill_name: "REST APIs",
      prompt: "Which HTTP status code indicates a resource was created?",
      options: ["200 OK", "201 Created", "204 No Content", "400 Bad Request"],
      difficulty: 1,
      order_index: 2,
    },
  ],
};

const mockAttemptCreated: AttemptCreateResponse = {
  attempt_id: "att-100",
  assessment_id: "a-1",
  career_role_id: "c-1",
  career_title: "Full Stack Developer",
  status: "in_progress",
  total_questions: 2,
  started_at: "2026-12-01T08:00:00Z",
};

const mockHistory: AssessmentAttemptSummary[] = [
  {
    attempt_id: "att-99",
    assessment_id: "a-1",
    career_role_id: "c-1",
    career_title: "Full Stack Developer",
    status: "submitted",
    score_percentage: 85,
    correct_count: 7,
    total_questions: 8,
    started_at: "2026-11-25T10:00:00Z",
    submitted_at: "2026-11-25T10:12:00Z",
  },
];

const mockResult: AssessmentAttemptResult = {
  attempt_id: "att-100",
  assessment_id: "a-1",
  career_role_id: "c-1",
  career_title: "Full Stack Developer",
  status: "submitted",
  score_percentage: 50,
  correct_count: 1,
  total_questions: 2,
  started_at: "2026-12-01T08:00:00Z",
  submitted_at: "2026-12-01T08:04:00Z",
  skill_breakdown: [
    {
      skill_id: "s-1",
      skill_name: "React",
      correct_count: 1,
      total_count: 1,
      accuracy_pct: 100,
      calculated_proficiency: 4.5,
      proficiency_label: "Expert",
    },
    {
      skill_id: "s-2",
      skill_name: "REST APIs",
      correct_count: 0,
      total_count: 1,
      accuracy_pct: 0,
      calculated_proficiency: 1.0,
      proficiency_label: "Beginner",
    },
  ],
  answers: [
    {
      question_id: "q-1",
      skill_id: "s-1",
      skill_name: "React",
      prompt: "Why should list items in React have stable keys?",
      options: ["Reconciliation tracking", "CSS styling", "Routing speed", "None"],
      selected_option_index: 0,
      correct_option_index: 0,
      is_correct: true,
      difficulty: 2,
      explanation: "Keys help React track element identity across renders.",
    },
    {
      question_id: "q-2",
      skill_id: "s-2",
      skill_name: "REST APIs",
      prompt: "Which HTTP status code indicates a resource was created?",
      options: ["200 OK", "201 Created", "204 No Content", "400 Bad Request"],
      selected_option_index: 0,
      correct_option_index: 1,
      is_correct: false,
      difficulty: 1,
      explanation: "HTTP 201 Created signals successful resource creation.",
    },
  ],
  insights: {
    summary: "Strong React knowledge; review HTTP status codes.",
    strongest_areas: ["React"],
    weakest_areas: ["REST APIs"],
    recommended_next_step: "Review REST status codes.",
    source: "deterministic_fallback",
  },
};

describe("Task 4: Assessment Experience Suite", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    vi.restoreAllMocks();
    if (!HTMLDialogElement.prototype.showModal) {
      HTMLDialogElement.prototype.showModal = function showModal() {
        this.setAttribute("open", "");
      };
    }
    if (!HTMLDialogElement.prototype.close) {
      HTMLDialogElement.prototype.close = function close() {
        this.removeAttribute("open");
      };
    }
  });

  it("renders AssessmentsPage overview and completed attempt history", async () => {
    vi.spyOn(global, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/careers")) {
        return { ok: true, status: 200, json: async () => mockCareers, text: async () => JSON.stringify(mockCareers) } as Response;
      }
      if (url.endsWith("/api/v1/assessments/attempts")) {
        return { ok: true, status: 200, json: async () => mockHistory, text: async () => JSON.stringify(mockHistory) } as Response;
      }
      return { ok: false, status: 404, json: async () => ({}), text: async () => "{}" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/assessments"]}>
        <AssessmentsPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /^assessments$/i })).toBeInTheDocument();
      expect(screen.getByText("Available assessments")).toBeInTheDocument();
      expect(screen.getByText("Completed assessments")).toBeInTheDocument();
      expect(screen.getByText("85%")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: /start assessment/i })).toHaveAttribute(
        "href",
        "/careers/c-1/assessment",
      );
    });
  });

  it("shows empty history message on AssessmentsPage when student has no attempts", async () => {
    vi.spyOn(global, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/careers")) {
        return { ok: true, status: 200, json: async () => mockCareers, text: async () => JSON.stringify(mockCareers) } as Response;
      }
      if (url.endsWith("/api/v1/assessments/attempts")) {
        return { ok: true, status: 200, json: async () => [], text: async () => "[]" } as Response;
      }
      return { ok: false, status: 404, json: async () => ({}), text: async () => "{}" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/assessments"]}>
        <AssessmentsPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/your results will appear here/i)).toBeInTheDocument();
    });
  });

  it("persists answers across navigation, confirms submission, and renders results review", async () => {
    vi.spyOn(global, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/careers/c-1/assessment")) {
        return { ok: true, status: 200, json: async () => mockAssessment, text: async () => JSON.stringify(mockAssessment) } as Response;
      }
      if (url.endsWith("/api/v1/assessments/a-1/attempts") && init?.method === "POST") {
        return { ok: true, status: 201, json: async () => mockAttemptCreated, text: async () => JSON.stringify(mockAttemptCreated) } as Response;
      }
      if (url.endsWith("/api/v1/assessments/attempts/att-100/submit") && init?.method === "POST") {
        return { ok: true, status: 200, json: async () => mockResult, text: async () => JSON.stringify(mockResult) } as Response;
      }
      if (url.endsWith("/api/v1/assessments/attempts/att-100")) {
        return { ok: true, status: 200, json: async () => mockResult, text: async () => JSON.stringify(mockResult) } as Response;
      }
      return { ok: false, status: 404, json: async () => ({}), text: async () => "{}" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/careers/c-1/assessment"]}>
        <Routes>
          <Route path="/careers/:careerId/assessment" element={<CareerAssessmentPage />} />
          <Route path="/assessments/attempts/:attemptId" element={<AssessmentResultsPage />} />
        </Routes>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Full Stack Technical Benchmark")).toBeInTheDocument();
      expect(screen.getByText(/why should list items in react have stable keys/i)).toBeInTheDocument();
    });

    // Answer Q1, navigate Next -> Previous, and confirm selection persisted
    fireEvent.click(screen.getByRole("button", { name: /reconciliation tracking/i }));
    fireEvent.click(screen.getByRole("button", { name: /^next$/i }));
    expect(screen.getByText(/which http status code indicates a resource was created/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^previous$/i }));
    expect(screen.getByRole("button", { name: /reconciliation tracking/i })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    // Answer Q2, enter Review mode, confirm dialog
    fireEvent.click(screen.getByRole("button", { name: /^next$/i }));
    fireEvent.click(screen.getByRole("button", { name: /201 created/i }));
    fireEvent.click(screen.getByRole("button", { name: /review & submit/i }));
    expect(screen.getByRole("button", { name: /submit assessment/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /submit assessment/i }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText(/submit this assessment\?/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /confirm submission/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /assessment results/i })).toBeInTheDocument();
      expect(screen.getByText("50%")).toBeInTheDocument();
      expect(screen.getByText(/1 of 2 correct/i)).toBeInTheDocument();
    });
  });

  it("preserves answers and recovers cleanly if assessment submission fails", async () => {
    let failSubmit = true;

    vi.spyOn(global, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/careers/c-1/assessment")) {
        return { ok: true, status: 200, json: async () => mockAssessment, text: async () => JSON.stringify(mockAssessment) } as Response;
      }
      if (url.endsWith("/api/v1/assessments/a-1/attempts") && init?.method === "POST") {
        return { ok: true, status: 201, json: async () => mockAttemptCreated, text: async () => JSON.stringify(mockAttemptCreated) } as Response;
      }
      if (url.endsWith("/api/v1/assessments/attempts/att-100/submit") && init?.method === "POST") {
        if (failSubmit) {
          return {
            ok: false,
            status: 500,
            json: async () => ({ detail: "Temporary grading timeout" }),
            text: async () => JSON.stringify({ detail: "Temporary grading timeout" }),
          } as Response;
        }
        return { ok: true, status: 200, json: async () => mockResult, text: async () => JSON.stringify(mockResult) } as Response;
      }
      if (url.endsWith("/api/v1/assessments/attempts/att-100")) {
        return { ok: true, status: 200, json: async () => mockResult, text: async () => JSON.stringify(mockResult) } as Response;
      }
      return { ok: false, status: 404, json: async () => ({}), text: async () => "{}" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/careers/c-1/assessment"]}>
        <Routes>
          <Route path="/careers/:careerId/assessment" element={<CareerAssessmentPage />} />
          <Route path="/assessments/attempts/:attemptId" element={<AssessmentResultsPage />} />
        </Routes>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/why should list items in react have stable keys/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /reconciliation tracking/i }));
    fireEvent.click(screen.getByRole("button", { name: /^next$/i }));
    fireEvent.click(screen.getByRole("button", { name: /201 created/i }));
    fireEvent.click(screen.getByRole("button", { name: /review & submit/i }));
    fireEvent.click(screen.getByRole("button", { name: /submit assessment/i }));
    fireEvent.click(screen.getByRole("button", { name: /confirm submission/i }));

    await waitFor(() => {
      expect(screen.getByText(/temporary grading timeout/i)).toBeInTheDocument();
    });

    // Retry succeeds without re-answering
    failSubmit = false;
    fireEvent.click(screen.getByRole("button", { name: /confirm submission/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /assessment results/i })).toBeInTheDocument();
    });
  });
});
