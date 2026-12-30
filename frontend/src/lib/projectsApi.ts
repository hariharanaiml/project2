import { apiClient } from "@/lib/api";
import type { StudentProjectSummary } from "@/types/phase2";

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