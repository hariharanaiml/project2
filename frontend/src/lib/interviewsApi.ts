import { apiClient } from "@/lib/api";
import type {
  MockInterviewCreateRequest,
  MockInterviewSessionDetail,
  MockInterviewSessionSummary,
  MockInterviewSubmitRequest,
} from "@/types/interviews";

export function createInterviewSession(
  payload: MockInterviewCreateRequest,
): Promise<MockInterviewSessionDetail> {
  return apiClient<MockInterviewSessionDetail>("/api/v1/interviews/sessions", {
    method: "POST",
    body: payload,
  });
}

export function fetchInterviewSessions(): Promise<MockInterviewSessionSummary[]> {
  return apiClient<MockInterviewSessionSummary[]>("/api/v1/interviews/sessions");
}

export function fetchInterviewSessionDetail(sessionId: string): Promise<MockInterviewSessionDetail> {
  return apiClient<MockInterviewSessionDetail>(`/api/v1/interviews/sessions/${sessionId}`);
}

export function submitInterviewSession(
  sessionId: string,
  payload: MockInterviewSubmitRequest,
): Promise<MockInterviewSessionDetail> {
  return apiClient<MockInterviewSessionDetail>(`/api/v1/interviews/sessions/${sessionId}/submit`, {
    method: "POST",
    body: payload,
  });
}
