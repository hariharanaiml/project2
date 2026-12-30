export interface GitHubAuthorizeResponse {
  configured: boolean;
  authorization_url: string | null;
  state: string | null;
  requested_scopes: string[];
  include_private_repos: boolean;
  installation_url: string | null;
  setup_instructions: string | null;
}

export interface GitHubCallbackRequest {
  code: string;
  state: string;
}

export interface GitHubConnectionPublic {
  id: string;
  github_user_id: string;
  github_username: string;
  scopes: string[];
  include_private_repos: boolean;
  is_active: boolean;
  connected_at: string;
  revoked_at: string | null;
}

export interface GitHubRepoSummary {
  full_name: string;
  name: string;
  html_url: string;
  description: string | null;
  private: boolean;
  default_branch: string;
  language: string | null;
  stargazers_count: number;
  forks_count: number;
  updated_at: string | null;
}

export interface GitHubRepoListResponse {
  page: number;
  per_page: number;
  repositories: GitHubRepoSummary[];
}

export interface GitHubAnalyzeRequest {
  repo_full_name: string;
  student_project_id?: string | null;
}

export interface DetectedSkillCandidate {
  skill_slug: string;
  skill_name: string;
  confidence: number;
  verification_status: string;
  signals: string[];
}

export interface ProjectAnalysisPublic {
  id: string;
  user_id: string;
  student_project_id: string | null;
  repo_full_name: string;
  repo_url: string;
  is_private: boolean;
  analysis_status: string;
  metadata_summary: Record<string, unknown>;
  languages: Record<string, number>;
  detected_technologies: string[];
  directory_summary: string[];
  has_tests: boolean;
  has_ci: boolean;
  has_docs: boolean;
  test_coverage_pct: number | null;
  detected_skill_candidates: DetectedSkillCandidate[];
  untrusted_warnings: string[];
  analyzed_at: string;
}
