import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SkillPassportPage } from "@/pages/SkillPassportPage";
import type {
  SkillEvidenceRecord,
  SkillPassportSummary,
} from "@/types/skillPassport";

const mockRecordVerified: SkillEvidenceRecord = {
  id: "rec-1",
  user_id: "u-1",
  skill_id: "skill-1",
  skill_slug: "react",
  skill_name: "React",
  skill_category: "Web Development",
  evidence_source: "assessment_verified",
  verification_status: "verified",
  proficiency_level: 4.2,
  proficiency_label: "Advanced",
  confidence: 0.88,
  related_assessment_attempt_id: "att-1",
  related_project_id: null,
  evidence_reference: "assessment:att-1",
  notes: "Verified via assessment",
  created_at: "2026-11-28T10:00:00Z",
  updated_at: "2026-11-28T10:00:00Z",
};

const mockRecordCandidate: SkillEvidenceRecord = {
  id: "rec-2",
  user_id: "u-1",
  skill_id: "skill-2",
  skill_slug: "python",
  skill_name: "Python",
  skill_category: "Programming Languages",
  evidence_source: "github_candidate",
  verification_status: "candidate",
  proficiency_level: null,
  proficiency_label: "Unknown",
  confidence: 0.35,
  related_assessment_attempt_id: null,
  related_project_id: null,
  evidence_reference: "github:owner/repo",
  notes: "Candidate signal",
  created_at: "2026-11-29T10:00:00Z",
  updated_at: "2026-11-29T10:00:00Z",
};

const mockPassport: SkillPassportSummary = {
  total_records: 2,
  verified_skills_count: 1,
  candidate_evidence_count: 1,
  self_reported_count: 0,
  records: [mockRecordVerified, mockRecordCandidate],
};

const mockEmptyPassport: SkillPassportSummary = {
  total_records: 0,
  verified_skills_count: 0,
  candidate_evidence_count: 0,
  self_reported_count: 0,
  records: [],
};

function mockFetchForPassport(passport: SkillPassportSummary) {
  vi.spyOn(global, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    if (url.includes("/api/v1/students/me/skill-passport")) {
      return {
        ok: true,
        status: 200,
        json: async () => passport,
        text: async () => JSON.stringify(passport),
      } as Response;
    }
    return {
      ok: true,
      status: 200,
      json: async () => [],
      text: async () => "[]",
    } as Response;
  });
}

describe("Skill Passport Page", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("loads and displays skill passport summary and records", async () => {
    mockFetchForPassport(mockPassport);

    render(
      <MemoryRouter initialEntries={["/skill-passport"]}>
        <SkillPassportPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /skill passport/i })).toBeInTheDocument();
      expect(screen.getByText("React")).toBeInTheDocument();
      expect(screen.getByText("Python")).toBeInTheDocument();
      expect(screen.getAllByText(/verified/i).length).toBeGreaterThan(0);
      expect(screen.getAllByText(/candidate/i).length).toBeGreaterThan(0);
    });
  });

  it("shows empty state when no evidence records", async () => {
    mockFetchForPassport(mockEmptyPassport);

    render(
      <MemoryRouter initialEntries={["/skill-passport"]}>
        <SkillPassportPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/no evidence records yet/i)).toBeInTheDocument();
    });
  });

  it("filters records by status", async () => {
    mockFetchForPassport(mockPassport);

    render(
      <MemoryRouter initialEntries={["/skill-passport"]}>
        <SkillPassportPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("React")).toBeInTheDocument();
      expect(screen.getByText("Python")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^candidate$/i }));

    await waitFor(() => {
      expect(screen.getByText("Python")).toBeInTheDocument();
      expect(screen.queryByText("React")).not.toBeInTheDocument();
    });
  });

  it("paginates records", async () => {
    const largePassport: SkillPassportSummary = {
      total_records: 25,
      verified_skills_count: 1,
      candidate_evidence_count: 1,
      self_reported_count: 0,
      records: [mockRecordVerified],
    };

    vi.spyOn(global, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v1/students/me/skill-passport")) {
        if (url.includes("offset=20")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ ...largePassport, records: [mockRecordCandidate] }),
            text: async () => JSON.stringify({ ...largePassport, records: [mockRecordCandidate] }),
          } as Response;
        }
        return {
          ok: true,
          status: 200,
          json: async () => largePassport,
          text: async () => JSON.stringify(largePassport),
        } as Response;
      }
      return { ok: true, status: 200, json: async () => [], text: async () => "[]" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/skill-passport"]}>
        <SkillPassportPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("React")).toBeInTheDocument();
    });

    const nextBtn = screen.getByRole("button", { name: /next/i });
    fireEvent.click(nextBtn);

    await waitFor(() => {
      expect(screen.getByText("Python")).toBeInTheDocument();
    });
  });

  it("shows error state on API failure", async () => {
    vi.spyOn(global, "fetch").mockImplementation(async () => {
      return {
        ok: false,
        status: 503,
        json: async () => ({ detail: "Service unavailable" }),
        text: async () => JSON.stringify({ detail: "Service unavailable" }),
      } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/skill-passport"]}>
        <SkillPassportPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/unable to load skill passport/i)).toBeInTheDocument();
      expect(screen.getByText(/service unavailable/i)).toBeInTheDocument();
    });
  });

  it("handles 401 by showing error", async () => {
    vi.spyOn(global, "fetch").mockImplementation(async () => {
      return {
        ok: false,
        status: 401,
        json: async () => ({ detail: "Not authenticated" }),
        text: async () => JSON.stringify({ detail: "Not authenticated" }),
      } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/skill-passport"]}>
        <SkillPassportPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/not authenticated/i)).toBeInTheDocument();
    });
  });

  it("verifies candidate evidence with assessment attempt", async () => {
    mockFetchForPassport(mockPassport);

    vi.spyOn(global, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v1/students/me/skill-passport/records/rec-2/verify")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ ...mockRecordCandidate, verification_status: "verified" }),
          text: async () => JSON.stringify({ ...mockRecordCandidate, verification_status: "verified" }),
        } as Response;
      }
      if (url.includes("/api/v1/assessments/attempts")) {
        return {
          ok: true,
          status: 200,
          json: async () => [
            {
              attempt_id: "att-1",
              assessment_id: "a-1",
              career_role_id: "c-1",
              career_title: "Full Stack Developer",
              status: "submitted",
              score_percentage: 90,
              correct_count: 7,
              total_questions: 8,
              started_at: "2026-11-28T10:00:00Z",
              submitted_at: "2026-11-28T10:12:00Z",
            },
          ],
          text: async () => "[]",
        } as Response;
      }
      if (url.includes("/api/v1/students/me/skill-passport")) {
        return {
          ok: true,
          status: 200,
          json: async () => mockPassport,
          text: async () => JSON.stringify(mockPassport),
        } as Response;
      }
      return { ok: true, status: 200, json: async () => [], text: async () => "[]" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/skill-passport"]}>
        <SkillPassportPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Python")).toBeInTheDocument();
    });

    // open verify dialog
    const verifyButtons = screen.getAllByRole("button", { name: /^verify$/i });
    fireEvent.click(verifyButtons[0]);

    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    });

    // select attempt
    const select = screen.getByLabelText(/select assessment attempt/i);
    fireEvent.change(select, { target: { value: "att-1" } });

    const verifySubmit = screen.getAllByRole("button", { name: /^verify$/i }).slice(-1)[0];
    fireEvent.click(verifySubmit);

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
  });

  it("rejects candidate evidence", async () => {
    vi.spyOn(global, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v1/students/me/skill-passport/records/rec-2/reject")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ ...mockRecordCandidate, verification_status: "unverified" }),
          text: async () => JSON.stringify({ ...mockRecordCandidate, verification_status: "unverified" }),
        } as Response;
      }
      if (url.includes("/api/v1/students/me/skill-passport")) {
        return {
          ok: true,
          status: 200,
          json: async () => mockPassport,
          text: async () => JSON.stringify(mockPassport),
        } as Response;
      }
      return { ok: true, status: 200, json: async () => [], text: async () => "[]" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/skill-passport"]}>
        <SkillPassportPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Python")).toBeInTheDocument();
    });

    const rejectButtons = screen.getAllByRole("button", { name: /^reject$/i });
    fireEvent.click(rejectButtons[0]);

    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    });

    const rejectSubmit = screen.getAllByRole("button", { name: /^reject$/i }).slice(-1)[0];
    fireEvent.click(rejectSubmit);

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
  });

  it("loads skill evidence history when inspecting a record", async () => {
    const historyResponse = {
      skill_id: "skill-1",
      skill_slug: "react",
      skill_name: "React",
      skill_category: "Web Development",
      current_proficiency: 4.2,
      proficiency_label: "Advanced",
      is_verified: true,
      evidence_source: "assessment",
      records: [mockRecordVerified],
    };

    vi.spyOn(global, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/skill-passport/skills/skill-1")) {
        return {
          ok: true,
          status: 200,
          json: async () => historyResponse,
          text: async () => JSON.stringify(historyResponse),
        } as Response;
      }
      if (url.includes("/api/v1/students/me/skill-passport")) {
        return {
          ok: true,
          status: 200,
          json: async () => mockPassport,
          text: async () => JSON.stringify(mockPassport),
        } as Response;
      }
      return { ok: true, status: 200, json: async () => [], text: async () => "[]" } as Response;
    });

    render(
      <MemoryRouter initialEntries={["/skill-passport"]}>
        <SkillPassportPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("React")).toBeInTheDocument();
    });

    const inspectButtons = screen.getAllByRole("button", { name: /view skill history/i });
    fireEvent.click(inspectButtons[0]);

    await waitFor(() => {
      expect(screen.getByText(/evidence history/i)).toBeInTheDocument();
    });
  });
});