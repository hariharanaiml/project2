import { apiClient } from "@/lib/api";
import type { StudentProjectSummary } from "@/types/phase2";
import type {
  ProjectCreateRequest,
  ProjectEvidenceSubmission,
  ProjectEvidenceSubmitRequest,
  ProjectMentorLog,
  ProjectMentorRequest,
  ProjectMilestone,
  ProjectMilestoneUpdateRequest,
  ProjectRecommendationsResponse,
  ProjectStatusUpdateRequest,
  StudentProjectDetail,
} from "@/types/projects";

export function fetchMyProjects(params?: {
  status?: string;
  limit?: number;
  offset?: number;
}): Promise<StudentProjectSummary[]> {
  const qs = new URLSearchParams();
  if (params?.status) qs.set("status", params.status);
  if (params?.limit !== undefined) qs.set("limit", String(params.limit));
  if (params?.offset !== undefined) qs.set("offset", String(params.offset));
  const query = qs.toString();
  return apiClient<StudentProjectSummary[]>(
    `/api/v1/projects${query ? `?${query}` : ""}`,
  );
}

export function fetchProjectRecommendations(careerRoleId?: string): Promise<ProjectRecommendationsResponse> {
  const qs = new URLSearchParams();
  if (careerRoleId) qs.set("career_role_id", careerRoleId);
  const query = qs.toString();
  return apiClient<ProjectRecommendationsResponse>(
    `/api/v1/projects/recommendations${query ? `?${query}` : ""}`,
  );
}

export function createProject(payload: ProjectCreateRequest): Promise<StudentProjectDetail> {
  return apiClient<StudentProjectDetail>("/api/v1/projects", {
    method: "POST",
    body: payload,
  });
}

export function fetchProjectDetail(projectId: string): Promise<StudentProjectDetail> {
  return apiClient<StudentProjectDetail>(`/api/v1/projects/${projectId}`);
}

export function updateProjectStatus(
  projectId: string,
  payload: ProjectStatusUpdateRequest,
): Promise<StudentProjectDetail> {
  return apiClient<StudentProjectDetail>(`/api/v1/projects/${projectId}/status`, {
    method: "PATCH",
    body: payload,
  });
}

export function updateProjectMilestone(
  milestoneId: string,
  payload: ProjectMilestoneUpdateRequest,
): Promise<ProjectMilestone> {
  return apiClient<ProjectMilestone>(`/api/v1/project-milestones/${milestoneId}`, {
    method: "PATCH",
    body: payload,
  });
}

export function submitProjectEvidence(
  projectId: string,
  payload: ProjectEvidenceSubmitRequest,
): Promise<ProjectEvidenceSubmission> {
  return apiClient<ProjectEvidenceSubmission>(`/api/v1/projects/${projectId}/evidence`, {
    method: "POST",
    body: payload,
  });
}

export function askProjectMentor(
  projectId: string,
  payload: ProjectMentorRequest,
): Promise<ProjectMentorLog> {
  return apiClient<ProjectMentorLog>(`/api/v1/projects/${projectId}/mentor`, {
    method: "POST",
    body: payload,
  });
}

export function fetchProjectMentorHistory(
  projectId: string,
  limit = 20,
  offset = 0,
): Promise<ProjectMentorLog[]> {
  return apiClient<ProjectMentorLog[]>(
    `/api/v1/projects/${projectId}/mentor/history?limit=${limit}&offset=${offset}`,
  );
}
