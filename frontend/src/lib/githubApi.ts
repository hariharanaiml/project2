import { apiClient } from "@/lib/api";
import type {
  GitHubAnalyzeRequest,
  GitHubAuthorizeResponse,
  GitHubCallbackRequest,
  GitHubConnectionPublic,
  GitHubRepoListResponse,
  ProjectAnalysisPublic,
} from "@/types/github";

export function fetchGitHubAuthorizeUrl(includePrivateRepos = false): Promise<GitHubAuthorizeResponse> {
  return apiClient<GitHubAuthorizeResponse>(
    `/api/v1/github/oauth/authorize?include_private_repos=${includePrivateRepos}`,
  );
}

export function completeGitHubOAuthCallback(payload: GitHubCallbackRequest): Promise<GitHubConnectionPublic> {
  return apiClient<GitHubConnectionPublic>("/api/v1/github/oauth/callback", {
    method: "POST",
    body: payload,
  });
}

export function fetchGitHubConnection(): Promise<GitHubConnectionPublic> {
  return apiClient<GitHubConnectionPublic>("/api/v1/github/connection");
}

export function disconnectGitHub(): Promise<{ disconnected: boolean; revoked_at: string | null }> {
  return apiClient<{ disconnected: boolean; revoked_at: string | null }>("/api/v1/github/connection", {
    method: "DELETE",
  });
}

export function fetchGitHubRepositories(page = 1, perPage = 20): Promise<GitHubRepoListResponse> {
  return apiClient<GitHubRepoListResponse>(
    `/api/v1/github/repositories?page=${page}&per_page=${perPage}`,
  );
}

export function analyzeGitHubRepository(payload: GitHubAnalyzeRequest): Promise<ProjectAnalysisPublic> {
  return apiClient<ProjectAnalysisPublic>("/api/v1/github/analyze", {
    method: "POST",
    body: payload,
  });
}

export function fetchGitHubAnalyses(limit = 20, offset = 0): Promise<ProjectAnalysisPublic[]> {
  return apiClient<ProjectAnalysisPublic[]>(
    `/api/v1/github/analyses?limit=${limit}&offset=${offset}`,
  );
}

export function fetchGitHubAnalysisDetail(analysisId: string): Promise<ProjectAnalysisPublic> {
  return apiClient<ProjectAnalysisPublic>(`/api/v1/github/analyses/${analysisId}`);
}
