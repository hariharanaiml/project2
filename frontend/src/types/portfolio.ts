export interface PortfolioVisibilitySettings {
  show_verified_skills: boolean;
  show_self_reported_skills: boolean;
  show_assessments: boolean;
  show_completed_projects: boolean;
  show_github_evidence: boolean;
  show_roadmap_progress: boolean;
  show_readiness_summary: boolean;
}

export interface PortfolioUpdateRequest {
  headline?: string | null;
  bio?: string | null;
  target_career_id?: string | null;
  is_public?: boolean | null;
  visibility_settings?: PortfolioVisibilitySettings | null;
}

export interface ShareLinkCreateRequest {
  label?: string;
  expires_in_days?: number | null;
}

export interface ShareLinkPublic {
  id: string;
  label: string;
  token_preview: string;
  is_revoked: boolean;
  expires_at: string | null;
  last_accessed_at: string | null;
  access_count: number;
  created_at: string;
  revoked_at: string | null;
}

export interface ShareLinkCreatedResponse extends ShareLinkPublic {
  share_token: string;
  share_path: string;
}

export interface PortfolioSkillEntry {
  skill_name: string;
  skill_category: string;
  proficiency_level: number | null;
  proficiency_label: string;
  evidence_source: string;
  is_verified: boolean;
}

export interface PortfolioAssessmentEntry {
  career_title: string;
  score_percentage: number | null;
  correct_count: number;
  total_questions: number;
  submitted_at: string | null;
}

export interface PortfolioProjectEntry {
  title: string;
  career_title: string;
  description: string;
  difficulty: number;
  tech_stack: string[];
  repository_url: string | null;
  demo_url: string | null;
  completed_milestones: number;
  total_milestones: number;
  verified_evidence_submitted: boolean;
  completed_at: string | null;
}

export interface PortfolioGitHubEntry {
  repo_full_name: string;
  repo_url: string;
  is_private: boolean;
  detected_technologies: string[];
  has_tests: boolean;
  has_ci: boolean;
  has_docs: boolean;
  verification_status: string;
  analyzed_at: string;
}

export interface PortfolioRoadmapSummary {
  career_title: string;
  completion_percentage: number;
  completed_items: number;
  total_items: number;
  completed_phases: number;
  total_phases: number;
}

export interface PortfolioReadinessSummary {
  career_title: string;
  readiness_alignment_pct: number;
  evidence_coverage_pct: number;
  overall_gap_score: number;
  disclaimer: string;
}

export interface PortfolioContentsSnapshot {
  verified_skills: PortfolioSkillEntry[];
  unverified_skills: PortfolioSkillEntry[];
  assessments: PortfolioAssessmentEntry[];
  completed_projects: PortfolioProjectEntry[];
  github_evidence: PortfolioGitHubEntry[];
  roadmap_progress: PortfolioRoadmapSummary[];
  readiness_summary: PortfolioReadinessSummary | null;
}

export interface PrivatePortfolioResponse {
  id: string;
  user_id: string;
  headline: string;
  bio: string | null;
  target_career_id: string | null;
  is_public: boolean;
  visibility_settings: PortfolioVisibilitySettings;
  contents: PortfolioContentsSnapshot;
  share_links: ShareLinkPublic[];
  last_synced_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PublicPortfolioView {
  student_display_name: string;
  headline: string;
  bio: string | null;
  verified_skills: PortfolioSkillEntry[];
  unverified_skills: PortfolioSkillEntry[];
  assessments: PortfolioAssessmentEntry[];
  completed_projects: PortfolioProjectEntry[];
  github_evidence: PortfolioGitHubEntry[];
  roadmap_progress: PortfolioRoadmapSummary[];
  readiness_summary: PortfolioReadinessSummary | null;
  last_synced_at: string | null;
}
