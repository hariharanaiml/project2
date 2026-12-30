import { apiClient } from "@/lib/api";
import type {
  AnswerSubmissionItem,
  AssessmentAttemptResult,
  AssessmentAttemptSummary,
  AssessmentPublic,
  AttemptCreateResponse,
  CareerMatchesResponse,
  CareerProjectIdea,
  CareerRoleDetail,
  CareerRoleSummary,
  SkillGapAnalysisResponse,
  SkillPublic,
  StudentSkill,
} from "@/types/phase2";

export function fetchCareers(params?: { search?: string; category?: string }): Promise<CareerRoleSummary[]> {
  const qs = new URLSearchParams();
  if (params?.search?.trim()) qs.set("search", params.search.trim());
  if (params?.category && params.category !== "All") qs.set("category", params.category);
  const query = qs.toString();
  return apiClient<CareerRoleSummary[]>(`/api/v1/careers${query ? `?${query}` : ""}`);
}

export function fetchCareerDetail(careerId: string): Promise<CareerRoleDetail> {
  return apiClient<CareerRoleDetail>(`/api/v1/careers/${careerId}`);
}

export async function fetchCareerProjectIdeas(): Promise<CareerProjectIdea[]> {
  const careers = await fetchCareers();
  const careerDetails = await Promise.all(careers.map((career) => fetchCareerDetail(career.id)));

  return careerDetails.flatMap((career) =>
    career.example_projects.map((project) => ({
      ...project,
      career_id: career.id,
      career_slug: career.slug,
      career_title: career.title,
      career_category: career.category,
    })),
  );
}

export function fetchCareerAssessment(careerId: string): Promise<AssessmentPublic> {
  return apiClient<AssessmentPublic>(`/api/v1/careers/${careerId}/assessment`);
}

export function createAssessmentAttempt(assessmentId: string): Promise<AttemptCreateResponse> {
  return apiClient<AttemptCreateResponse>(`/api/v1/assessments/${assessmentId}/attempts`, {
    method: "POST",
  });
}

export function submitAssessmentAttempt(
  attemptId: string,
  answers: AnswerSubmissionItem[],
): Promise<AssessmentAttemptResult> {
  return apiClient<AssessmentAttemptResult>(`/api/v1/assessments/attempts/${attemptId}/submit`, {
    method: "POST",
    body: { answers },
  });
}

export function fetchAssessmentAttemptResult(attemptId: string): Promise<AssessmentAttemptResult> {
  return apiClient<AssessmentAttemptResult>(`/api/v1/assessments/attempts/${attemptId}`);
}

export function fetchMyAssessmentAttempts(): Promise<AssessmentAttemptSummary[]> {
  return apiClient<AssessmentAttemptSummary[]>("/api/v1/assessments/attempts");
}

export function fetchMySkills(): Promise<StudentSkill[]> {
  return apiClient<StudentSkill[]>("/api/v1/students/me/skills");
}

export function fetchAllSkills(): Promise<SkillPublic[]> {
  return apiClient<SkillPublic[]>("/api/v1/skills");
}

export function fetchMyCareerMatches(): Promise<CareerMatchesResponse> {
  return apiClient<CareerMatchesResponse>("/api/v1/students/me/career-matches");
}

export function fetchCareerSkillGaps(careerId: string): Promise<SkillGapAnalysisResponse> {
  return apiClient<SkillGapAnalysisResponse>(`/api/v1/students/me/career-matches/${careerId}/skill-gaps`);
}
