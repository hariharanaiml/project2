import { apiClient } from "@/lib/api";
import type {
  EvidenceRejectRequest,
  EvidenceVerifyRequest,
  SkillEvidenceHistoryResponse,
  SkillEvidenceRecord,
  SkillPassportSummary,
} from "@/types/skillPassport";

export function fetchSkillPassport(params?: {
  limit?: number;
  offset?: number;
}): Promise<SkillPassportSummary> {
  const qs = new URLSearchParams();
  if (params?.limit !== undefined) qs.set("limit", String(params.limit));
  if (params?.offset !== undefined) qs.set("offset", String(params.offset));
  const query = qs.toString();
  return apiClient<SkillPassportSummary>(
    `/api/v1/students/me/skill-passport${query ? `?${query}` : ""}`,
  );
}

export function fetchSkillEvidenceHistory(
  skillId: string,
  params?: { limit?: number; offset?: number },
): Promise<SkillEvidenceHistoryResponse> {
  const qs = new URLSearchParams();
  if (params?.limit !== undefined) qs.set("limit", String(params.limit));
  if (params?.offset !== undefined) qs.set("offset", String(params.offset));
  const query = qs.toString();
  return apiClient<SkillEvidenceHistoryResponse>(
    `/api/v1/students/me/skill-passport/skills/${skillId}${query ? `?${query}` : ""}`,
  );
}

export function verifySkillEvidence(
  recordId: string,
  payload: EvidenceVerifyRequest,
): Promise<SkillEvidenceRecord> {
  return apiClient<SkillEvidenceRecord>(
    `/api/v1/students/me/skill-passport/records/${recordId}/verify`,
    {
      method: "POST",
      body: payload,
    },
  );
}

export function rejectSkillEvidence(
  recordId: string,
  payload: EvidenceRejectRequest,
): Promise<SkillEvidenceRecord> {
  return apiClient<SkillEvidenceRecord>(
    `/api/v1/students/me/skill-passport/records/${recordId}/reject`,
    {
      method: "POST",
      body: payload,
    },
  );
}