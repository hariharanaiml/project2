import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  CheckCircle2,
  ExternalLink,
  GitBranch,
  Link2,
  Loader2,
  Lock,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Unlink,
} from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api";
import {
  analyzeGitHubRepository,
  disconnectGitHub,
  fetchGitHubAnalyses,
  fetchGitHubAuthorizeUrl,
  fetchGitHubConnection,
  fetchGitHubRepositories,
} from "@/lib/githubApi";
import type {
  GitHubAuthorizeResponse,
  GitHubConnectionPublic,
  GitHubRepoSummary,
  ProjectAnalysisPublic,
} from "@/types/github";

export function GitHubIntelligencePage() {
  const [connection, setConnection] = useState<GitHubConnectionPublic | null>(null);
  const [repositories, setRepositories] = useState<GitHubRepoSummary[]>([]);
  const [analyses, setAnalyses] = useState<ProjectAnalysisPublic[]>([]);
  const [oauthInfo, setOauthInfo] = useState<GitHubAuthorizeResponse | null>(null);
  const [selectedAnalysis, setSelectedAnalysis] = useState<ProjectAnalysisPublic | null>(null);

  const [repoInput, setRepoInput] = useState("");
  const [includePrivate, setIncludePrivate] = useState(false);

  const [loading, setLoading] = useState(true);
  const [reposLoading, setReposLoading] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    const [connRes, analysesRes] = await Promise.allSettled([
      fetchGitHubConnection(),
      fetchGitHubAnalyses(20, 0),
    ]);

    if (connRes.status === "fulfilled") {
      setConnection(connRes.value);
      setReposLoading(true);
      try {
        const repoData = await fetchGitHubRepositories(1, 20);
        setRepositories(repoData.repositories);
      } catch {
        setRepositories([]);
      } finally {
        setReposLoading(false);
      }
    } else {
      if (connRes.reason instanceof ApiError && connRes.reason.status === 404) {
        setConnection(null);
      } else {
        setConnection(null);
      }
      setRepositories([]);
    }

    if (analysesRes.status === "fulfilled") {
      setAnalyses(analysesRes.value);
      if (analysesRes.value.length > 0 && !selectedAnalysis) {
        setSelectedAnalysis(analysesRes.value[0]);
      }
    } else if (analysesRes.reason instanceof Error) {
      setError(analysesRes.reason.message);
    }

    setLoading(false);
  }, [selectedAnalysis]);

  useEffect(() => {
    void loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleConnect = async () => {
    setConnecting(true);
    setError(null);
    setActionMessage(null);
    try {
      const info = await fetchGitHubAuthorizeUrl(includePrivate);
      setOauthInfo(info);
      if (info.configured && info.authorization_url) {
        window.location.assign(info.authorization_url);
      } else {
        setActionMessage(
          info.setup_instructions ||
            "GitHub OAuth is not configured on this server yet. You can still analyze public GitHub repositories below.",
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to initiate GitHub authorization");
    } finally {
      setConnecting(false);
    }
  };

  const handleDisconnect = async () => {
    setDisconnecting(true);
    setError(null);
    setActionMessage(null);
    try {
      await disconnectGitHub();
      setConnection(null);
      setRepositories([]);
      setActionMessage("GitHub account disconnected and stored encrypted credentials wiped.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to disconnect GitHub account");
    } finally {
      setDisconnecting(false);
    }
  };

  const handleAnalyze = async (repoFullName: string) => {
    const trimmed = repoFullName.trim();
    if (!trimmed) return;
    setAnalyzing(true);
    setError(null);
    setActionMessage(null);
    try {
      const result = await analyzeGitHubRepository({ repo_full_name: trimmed });
      setAnalyses((prev) => [result, ...prev.filter((item) => item.id !== result.id)]);
      setSelectedAnalysis(result);
      setRepoInput("");
      setActionMessage(
        `Analyzed ${result.repo_full_name}. Detected skill signals were recorded as candidate evidence in your Skill Passport.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to analyze repository");
    } finally {
      setAnalyzing(false);
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={
          <Badge variant="default" className="gap-1.5">
            <GitBranch className="size-3.5" aria-hidden="true" />
            GitHub Project Intelligence
          </Badge>
        }
        title="GitHub Project Intelligence"
        description="Run read-only repository analyses to inspect languages, technologies, tests, CI, and documentation. Detected signals enter your Skill Passport as candidate evidence and are never auto-promoted to verified."
        actions={
          <div className="flex flex-wrap gap-2">
            <Link to="/skill-passport">
              <Button variant="outline" size="sm" className="gap-1.5">
                <ShieldCheck className="size-4 text-primary" aria-hidden="true" />
                Skill Passport
              </Button>
            </Link>
            <Button variant="outline" size="sm" className="gap-1.5" onClick={() => void loadData()} disabled={loading}>
              <RefreshCw className={`size-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
              Refresh
            </Button>
          </div>
        }
      />

      {error && (
        <div role="alert" className="flex items-start gap-2 rounded-xl border border-destructive/20 bg-destructive/10 p-4 text-sm text-destructive">
          <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}

      {actionMessage && (
        <div role="status" className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
          <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-700" aria-hidden="true" />
          <span>{actionMessage}</span>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        {/* Connection Status */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Link2 className="size-4 text-primary" aria-hidden="true" />
              GitHub Account Connection
            </CardTitle>
            <CardDescription>
              Read-only access using encrypted backend credentials. Tokens are never exposed to the browser.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {loading ? (
              <div className="h-20 animate-pulse rounded-xl bg-secondary" />
            ) : connection ? (
              <div className="space-y-3 rounded-xl border border-emerald-200 bg-emerald-50/60 p-4 text-sm">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <p className="font-semibold text-foreground">@{connection.github_username}</p>
                    <p className="text-xs text-muted-foreground">
                      Connected {new Date(connection.connected_at).toLocaleDateString()}
                    </p>
                  </div>
                  <Badge variant="success">Connected</Badge>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {connection.scopes.map((scope) => (
                    <Badge key={scope} variant="outline" className="bg-white text-[11px]">
                      {scope}
                    </Badge>
                  ))}
                  {connection.include_private_repos && (
                    <Badge variant="secondary" className="gap-1 text-[11px]">
                      <Lock className="size-3" aria-hidden="true" />
                      Private access enabled
                    </Badge>
                  )}
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  className="gap-1.5 text-destructive hover:bg-destructive/10"
                  onClick={() => void handleDisconnect()}
                  disabled={disconnecting}
                >
                  <Unlink className="size-3.5" aria-hidden="true" />
                  {disconnecting ? "Disconnecting..." : "Disconnect GitHub"}
                </Button>
              </div>
            ) : (
              <div className="space-y-3">
                <p className="text-sm text-muted-foreground">
                  No GitHub account connected. You can connect for repository listing or analyze any public repository directly.
                </p>
                <label className="flex items-center gap-2 text-xs text-foreground">
                  <input
                    type="checkbox"
                    checked={includePrivate}
                    onChange={(e) => setIncludePrivate(e.target.checked)}
                    className="rounded border-border"
                  />
                  Request read-only private repository access (requires GitHub App configuration)
                </label>
                <Button size="sm" className="gap-1.5" onClick={() => void handleConnect()} disabled={connecting}>
                  {connecting ? <Loader2 className="size-4 animate-spin" /> : <GitBranch className="size-4" />}
                  {connecting ? "Checking OAuth..." : "Connect GitHub Account"}
                </Button>
                {oauthInfo && !oauthInfo.configured && (
                  <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                    OAuth credentials are not configured on this environment. Public repository analysis remains available.
                  </p>
                )}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Analyze Repository Form */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Sparkles className="size-4 text-primary" aria-hidden="true" />
              Analyze Repository
            </CardTitle>
            <CardDescription>
              Enter <code className="font-mono text-xs">owner/repo</code> or an <code className="font-mono text-xs">https://github.com/owner/repo</code> URL.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <form
              className="flex flex-col gap-2 sm:flex-row"
              onSubmit={(e) => {
                e.preventDefault();
                void handleAnalyze(repoInput);
              }}
            >
              <Input
                aria-label="GitHub repository URL or owner/repo"
                placeholder="owner/repository or https://github.com/owner/repo"
                value={repoInput}
                onChange={(e) => setRepoInput(e.target.value)}
                disabled={analyzing}
              />
              <Button type="submit" disabled={analyzing || !repoInput.trim()} className="shrink-0 gap-1.5">
                {analyzing ? <Loader2 className="size-4 animate-spin" /> : <GitBranch className="size-4" />}
                {analyzing ? "Analyzing..." : "Analyze"}
              </Button>
            </form>
            <p className="text-xs leading-5 text-muted-foreground">
              Analysis is strictly read-only. Detected skills are stored with{" "}
              <strong className="text-foreground">candidate</strong> status until corroborated by an assessment or completed project in your Skill Passport.
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Connected Repositories */}
      {connection && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Accessible Repositories</CardTitle>
            <CardDescription>Select a repository to run read-only intelligence analysis.</CardDescription>
          </CardHeader>
          <CardContent>
            {reposLoading ? (
              <div className="h-24 animate-pulse rounded-xl bg-secondary" />
            ) : repositories.length === 0 ? (
              <p className="text-sm text-muted-foreground">No repositories returned for this connection.</p>
            ) : (
              <div className="grid gap-3 md:grid-cols-2">
                {repositories.map((repo) => (
                  <div
                    key={repo.full_name}
                    className="flex items-start justify-between gap-3 rounded-xl border border-border bg-secondary/30 p-3.5"
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="truncate text-sm font-semibold text-foreground">{repo.full_name}</p>
                        {repo.private && (
                          <Badge variant="outline" className="gap-1 text-[10px]">
                            <Lock className="size-2.5" aria-hidden="true" />
                            Private
                          </Badge>
                        )}
                      </div>
                      {repo.description && (
                        <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">{repo.description}</p>
                      )}
                      <p className="mt-1.5 text-[11px] text-muted-foreground">
                        {repo.language || "Language undetected"} · ★ {repo.stargazers_count}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={analyzing}
                      onClick={() => void handleAnalyze(repo.full_name)}
                    >
                      Analyze
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Analysis History & Detail */}
      <div className="grid gap-5 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Analysis History ({analyses.length})</CardTitle>
            <CardDescription>Previously analyzed repositories and timestamps.</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <div className="h-28 animate-pulse rounded-xl bg-secondary" />
            ) : analyses.length === 0 ? (
              <div className="rounded-xl border border-dashed border-border bg-secondary/30 p-6 text-center">
                <GitBranch className="mx-auto size-8 text-muted-foreground" aria-hidden="true" />
                <p className="mt-2 text-sm font-semibold text-foreground">No repository analyses yet</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Analyze a repository above to extract technologies and candidate skill evidence.
                </p>
              </div>
            ) : (
              <div className="space-y-2">
                {analyses.map((analysis) => {
                  const isSelected = selectedAnalysis?.id === analysis.id;
                  return (
                    <button
                      key={analysis.id}
                      type="button"
                      onClick={() => setSelectedAnalysis(analysis)}
                      className={`w-full rounded-xl border p-3.5 text-left transition-colors ${
                        isSelected
                          ? "border-primary bg-primary/5"
                          : "border-border bg-card hover:bg-secondary/40"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-sm font-semibold text-foreground">
                          {analysis.repo_full_name}
                        </span>
                        <Badge variant="outline" className="text-[10px]">
                          {analysis.analysis_status}
                        </Badge>
                      </div>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {new Date(analysis.analyzed_at).toLocaleString()} ·{" "}
                        {analysis.detected_technologies.length} technologies
                      </p>
                    </button>
                  );
                })}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Analysis Breakdown</CardTitle>
            <CardDescription>
              {selectedAnalysis
                ? `Evidence signals extracted from ${selectedAnalysis.repo_full_name}`
                : "Select a repository analysis to inspect its findings."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {!selectedAnalysis ? (
              <p className="py-10 text-center text-sm text-muted-foreground">
                No analysis selected.
              </p>
            ) : (
              <div className="space-y-4 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <a
                    href={selectedAnalysis.repo_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 font-semibold text-primary hover:underline"
                  >
                    {selectedAnalysis.repo_full_name}
                    <ExternalLink className="size-3.5" aria-hidden="true" />
                  </a>
                  <div className="flex flex-wrap gap-1.5">
                    <Badge variant={selectedAnalysis.has_tests ? "success" : "warning"}>
                      {selectedAnalysis.has_tests ? "Tests detected" : "No tests"}
                    </Badge>
                    <Badge variant={selectedAnalysis.has_ci ? "success" : "outline"}>
                      {selectedAnalysis.has_ci ? "CI detected" : "No CI"}
                    </Badge>
                    <Badge variant={selectedAnalysis.has_docs ? "success" : "warning"}>
                      {selectedAnalysis.has_docs ? "Docs detected" : "No README/docs"}
                    </Badge>
                  </div>
                </div>

                {selectedAnalysis.detected_technologies.length > 0 && (
                  <div>
                    <p className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                      Detected Technologies
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {selectedAnalysis.detected_technologies.map((tech) => (
                        <Badge key={tech} variant="secondary">
                          {tech}
                        </Badge>
                      ))}
                    </div>
                  </div>
                )}

                <div>
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Candidate Skill Signals ({selectedAnalysis.detected_skill_candidates.length})
                  </p>
                  {selectedAnalysis.detected_skill_candidates.length === 0 ? (
                    <p className="text-xs text-muted-foreground">No skill candidates extracted.</p>
                  ) : (
                    <div className="space-y-2">
                      {selectedAnalysis.detected_skill_candidates.map((cand) => (
                        <div
                          key={cand.skill_slug}
                          className="rounded-lg border border-border bg-secondary/30 p-3 text-xs"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-foreground">{cand.skill_name}</span>
                            <div className="flex items-center gap-2">
                              <Badge variant="warning" className="text-[10px]">
                                {cand.verification_status}
                              </Badge>
                              <span className="font-mono text-muted-foreground">
                                {Math.round(cand.confidence * 100)}% conf.
                              </span>
                            </div>
                          </div>
                          {cand.signals.length > 0 && (
                            <p className="mt-1 text-[11px] text-muted-foreground">
                              Signals: {cand.signals.join(", ")}
                            </p>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {selectedAnalysis.untrusted_warnings.length > 0 && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                    <p className="font-semibold">Warnings</p>
                    <ul className="mt-1 list-disc pl-4">
                      {selectedAnalysis.untrusted_warnings.map((w, idx) => (
                        <li key={idx}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default GitHubIntelligencePage;
