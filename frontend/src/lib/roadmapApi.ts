import { apiClient } from "@/lib/api";
import type {
  RoadmapAdaptationLog,
  RoadmapDetail,
  RoadmapEventPage,
  RoadmapGeneratePayload,
  RoadmapItem,
  RoadmapItemStatusUpdatePayload,
  RoadmapPhase,
  RoadmapRevisionPage,
  RoadmapSummary,
} from "@/types/roadmap";

export function generateRoadmap(payload: RoadmapGeneratePayload): Promise<RoadmapDetail> {
  const headers: Record<string, string> = {};
  if (payload.idempotency_key) {
    headers["Idempotency-Key"] = payload.idempotency_key;
  }
  return apiClient<RoadmapDetail>("/api/v1/roadmaps/generate", {
    method: "POST",
    headers,
    body: payload,
  });
}

export function fetchMyRoadmaps(): Promise<RoadmapSummary[]> {
  return apiClient<RoadmapSummary[]>("/api/v1/roadmaps");
}

export function fetchActiveRoadmap(): Promise<RoadmapDetail> {
  return apiClient<RoadmapDetail>("/api/v1/roadmaps/active");
}

export function fetchRoadmapDetail(roadmapId: string): Promise<RoadmapDetail> {
  return apiClient<RoadmapDetail>(`/api/v1/roadmaps/${roadmapId}`);
}

export function fetchRoadmapPhases(roadmapId: string): Promise<RoadmapPhase[]> {
  return apiClient<RoadmapPhase[]>(`/api/v1/roadmaps/${roadmapId}/phases`);
}

export function updateRoadmapStatus(
  roadmapId: string,
  status: "draft" | "active" | "completed" | "archived",
): Promise<RoadmapDetail> {
  return apiClient<RoadmapDetail>(`/api/v1/roadmaps/${roadmapId}/status`, {
    method: "PATCH",
    body: { status },
  });
}

export function archiveRoadmap(roadmapId: string): Promise<RoadmapDetail> {
  return apiClient<RoadmapDetail>(`/api/v1/roadmaps/${roadmapId}/archive`, {
    method: "POST",
  });
}

export function fetchRoadmapTasks(
  roadmapId: string,
  params?: { status?: string; phase_id?: string },
): Promise<RoadmapItem[]> {
  const qs = new URLSearchParams();
  if (params?.status) qs.set("status", params.status);
  if (params?.phase_id) qs.set("phase_id", params.phase_id);
  const query = qs.toString();
  return apiClient<RoadmapItem[]>(`/api/v1/roadmaps/${roadmapId}/tasks${query ? `?${query}` : ""}`);
}

export function updateTaskStatus(
  itemId: string,
  payload: RoadmapItemStatusUpdatePayload,
): Promise<RoadmapItem> {
  return apiClient<RoadmapItem>(`/api/v1/roadmap-items/${itemId}/status`, {
    method: "PATCH",
    body: payload,
  });
}

export function completeTask(itemId: string): Promise<RoadmapItem> {
  return apiClient<RoadmapItem>(`/api/v1/roadmap-items/${itemId}/complete`, {
    method: "POST",
  });
}

export function adaptRoadmap(roadmapId: string, reason?: string): Promise<RoadmapDetail> {
  return apiClient<RoadmapDetail>(`/api/v1/roadmaps/${roadmapId}/adapt`, {
    method: "POST",
    body: { reason },
  });
}

export function fetchRoadmapHistory(roadmapId: string): Promise<RoadmapAdaptationLog[]> {
  return apiClient<RoadmapAdaptationLog[]>(`/api/v1/roadmaps/${roadmapId}/history`);
}

export function fetchRoadmapRevisions(
  roadmapId: string,
  params?: { limit?: number; offset?: number },
): Promise<RoadmapRevisionPage> {
  const qs = new URLSearchParams();
  if (params?.limit !== undefined) qs.set("limit", String(params.limit));
  if (params?.offset !== undefined) qs.set("offset", String(params.offset));
  const query = qs.toString();
  return apiClient<RoadmapRevisionPage>(
    `/api/v1/roadmaps/${roadmapId}/revisions${query ? `?${query}` : ""}`,
  );
}

export function fetchRoadmapEvents(
  roadmapId: string,
  params?: { limit?: number; offset?: number },
): Promise<RoadmapEventPage> {
  const qs = new URLSearchParams();
  if (params?.limit !== undefined) qs.set("limit", String(params.limit));
  if (params?.offset !== undefined) qs.set("offset", String(params.offset));
  const query = qs.toString();
  return apiClient<RoadmapEventPage>(
    `/api/v1/roadmaps/${roadmapId}/events${query ? `?${query}` : ""}`,
  );
}
