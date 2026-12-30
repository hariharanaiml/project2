export interface SkillEvidenceRecord {
  id: string;
  user_id: string;
  skill_id: string;
  skill_slug: string;
  skill_name: string;
  skill_category: string;
  evidence_source: string;
  verification_status: string;
  proficiency_level: number | null;
  proficiency_label: string;
  confidence: number;
  related_assessment_attempt_id: string | null;
  related_project_id: string | null;
  evidence_reference: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface SkillPassportSummary {
  total_records: number;
  verified_skills_count: number;
  candidate_evidence_count: number;
  self_reported_count: number;
  records: SkillEvidenceRecord[];
}

export interface SkillEvidenceHistoryResponse {
  skill_id: string;
  skill_slug: string;
  skill_name: string;
  skill_category: string;
  current_proficiency: number | null;
  proficiency_label: string;
  is_verified: boolean;
  evidence_source: string;
  records: SkillEvidenceRecord[];
}

export interface EvidenceVerifyRequest {
  related_project_id?: string | null;
  related_assessment_attempt_id?: string | null;
  verification_notes?: string;
}

export interface EvidenceRejectRequest {
  reason?: string;
}