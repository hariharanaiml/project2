import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Copy,
  ExternalLink,
  FileBadge2,
  Link2,
  Loader2,
  RefreshCw,
  Save,
  Trash2,
} from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  createShareLink,
  fetchMyPortfolio,
  revokeShareLink,
  syncMyPortfolio,
  updateMyPortfolio,
} from "@/lib/portfolioApi";
import type {
  PortfolioVisibilitySettings,
  PrivatePortfolioResponse,
  ShareLinkCreatedResponse,
} from "@/types/portfolio";

export function PortfolioPage() {
  const [portfolio, setPortfolio] = useState<PrivatePortfolioResponse | null>(null);
  const [headline, setHeadline] = useState("");
  const [bio, setBio] = useState("");
  const [isPublic, setIsPublic] = useState(false);
  const [visibility, setVisibility] = useState<PortfolioVisibilitySettings>({
    show_verified_skills: true,
    show_self_reported_skills: false,
    show_assessments: true,
    show_completed_projects: true,
    show_github_evidence: true,
    show_roadmap_progress: true,
    show_readiness_summary: true,
  });

  const [shareLabel, setShareLabel] = useState("Recruiter Share Link");
  const [expiresDays, setExpiresDays] = useState(30);
  const [newShareLink, setNewShareLink] = useState<ShareLinkCreatedResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [creatingLink, setCreatingLink] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const applyPortfolio = (data: PrivatePortfolioResponse) => {
    setPortfolio(data);
    setHeadline(data.headline);
    setBio(data.bio ?? "");
    setIsPublic(data.is_public);
    setVisibility(data.visibility_settings);
  };

  const loadPortfolio = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchMyPortfolio();
      applyPortfolio(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load portfolio");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPortfolio();
  }, [loadPortfolio]);

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    setMessage(null);
    try {
      const updated = await updateMyPortfolio({
        headline: headline.trim(),
        bio: bio.trim() || null,
        is_public: isPublic,
        visibility_settings: visibility,
      });
      applyPortfolio(updated);
      setMessage("Portfolio settings saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save portfolio settings");
    } finally {
      setSaving(false);
    }
  };

  const handleSync = async () => {
    setSyncing(true);
    setError(null);
    setMessage(null);
    try {
      const updated = await syncMyPortfolio();
      applyPortfolio(updated);
      setMessage("Portfolio synchronized with your latest verified skills, assessments, and projects.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to sync portfolio");
    } finally {
      setSyncing(false);
    }
  };

  const handleCreateLink = async () => {
    setCreatingLink(true);
    setError(null);
    setMessage(null);
    try {
      const created = await createShareLink({
        label: shareLabel.trim() || "Recruiter Share Link",
        expires_in_days: expiresDays,
      });
      setNewShareLink(created);
      await loadPortfolio();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create share link");
    } finally {
      setCreatingLink(false);
    }
  };

  const handleRevoke = async (linkId: string) => {
    setError(null);
    try {
      await revokeShareLink(linkId);
      await loadPortfolio();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to revoke share link");
    }
  };

  const publicUrl = newShareLink ? `${window.location.origin}/p/${newShareLink.share_token}` : null;

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={
          <Badge variant="default" className="gap-1.5">
            <FileBadge2 className="size-3.5" aria-hidden="true" />
            Career Evidence Portfolio
          </Badge>
        }
        title="Career Evidence Portfolio"
        description="Assemble a privacy-filtered portfolio backed by real assessments, projects, and verified skills. Share links expose zero emails, credentials, or internal IDs."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" className="gap-1.5" onClick={() => void handleSync()} disabled={syncing || loading}>
              <RefreshCw className={`size-4 ${syncing ? "animate-spin" : ""}`} aria-hidden="true" />
              {syncing ? "Syncing..." : "Sync Evidence"}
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

      {message && (
        <div role="status" className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
          <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-700" aria-hidden="true" />
          <span>{message}</span>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        {/* Settings + Share Links */}
        <div className="space-y-5">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Portfolio Settings & Privacy</CardTitle>
              <CardDescription>Control exactly which evidence sections appear on shared views.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {loading ? (
                <div className="h-40 animate-pulse rounded-xl bg-secondary" />
              ) : (
                <>
                  <div className="space-y-1">
                    <label htmlFor="pf-headline" className="text-xs font-medium text-foreground">
                      Headline
                    </label>
                    <Input id="pf-headline" value={headline} onChange={(e) => setHeadline(e.target.value)} />
                  </div>
                  <div className="space-y-1">
                    <label htmlFor="pf-bio" className="text-xs font-medium text-foreground">
                      Bio
                    </label>
                    <textarea
                      id="pf-bio"
                      rows={3}
                      value={bio}
                      onChange={(e) => setBio(e.target.value)}
                      className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    />
                  </div>
                  <label className="flex items-center gap-2 text-xs font-medium text-foreground">
                    <input
                      type="checkbox"
                      checked={isPublic}
                      onChange={(e) => setIsPublic(e.target.checked)}
                    />
                    Enable public sharing via share links
                  </label>
                  <div className="grid gap-2 border-t border-border pt-3 text-xs sm:grid-cols-2">
                    {(
                      [
                        ["show_verified_skills", "Verified skills"],
                        ["show_self_reported_skills", "Self-reported skills"],
                        ["show_assessments", "Assessments"],
                        ["show_completed_projects", "Completed projects"],
                        ["show_github_evidence", "GitHub evidence"],
                        ["show_roadmap_progress", "Roadmap progress"],
                        ["show_readiness_summary", "Readiness summary"],
                      ] as const
                    ).map(([key, label]) => (
                      <label key={key} className="flex items-center gap-2 text-foreground">
                        <input
                          type="checkbox"
                          checked={visibility[key]}
                          onChange={(e) =>
                            setVisibility((prev) => ({ ...prev, [key]: e.target.checked }))
                          }
                        />
                        {label}
                      </label>
                    ))}
                  </div>
                  <Button onClick={() => void handleSave()} disabled={saving} className="gap-1.5">
                    {saving ? <Loader2 className="size-4 animate-spin" /> : <Save className="size-4" />}
                    {saving ? "Saving..." : "Save Settings"}
                  </Button>
                </>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Link2 className="size-4 text-primary" aria-hidden="true" />
                Share Links
              </CardTitle>
              <CardDescription>Create revocable, expiring recruiter share links.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex flex-col gap-2 sm:flex-row">
                <Input
                  aria-label="Share link label"
                  value={shareLabel}
                  onChange={(e) => setShareLabel(e.target.value)}
                  placeholder="Label (e.g., Recruiter Link)"
                />
                <Input
                  aria-label="Expiration days"
                  type="number"
                  min={1}
                  max={365}
                  value={expiresDays}
                  onChange={(e) => setExpiresDays(Math.max(1, Math.min(365, Number(e.target.value) || 30)))}
                  className="sm:w-24"
                />
                <Button onClick={() => void handleCreateLink()} disabled={creatingLink} className="shrink-0">
                  {creatingLink ? "Creating..." : "Create"}
                </Button>
              </div>

              {publicUrl && (
                <div className="space-y-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs">
                  <p className="font-semibold text-emerald-900">Share link created (copy now):</p>
                  <div className="flex items-center gap-2">
                    <code className="flex-1 truncate rounded bg-white px-2 py-1 font-mono text-[11px]">
                      {publicUrl}
                    </code>
                    <Button
                      size="icon"
                      variant="outline"
                      aria-label="Copy share link"
                      onClick={() => void navigator.clipboard?.writeText(publicUrl)}
                    >
                      <Copy className="size-3.5" />
                    </Button>
                    <a
                      href={publicUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex h-9 items-center rounded-md border border-border bg-white px-2.5 text-primary hover:bg-secondary"
                      aria-label="Open public portfolio"
                    >
                      <ExternalLink className="size-3.5" />
                    </a>
                  </div>
                </div>
              )}

              <div className="space-y-2">
                {(portfolio?.share_links ?? []).map((link) => (
                  <div key={link.id} className="flex items-center justify-between gap-2 rounded-lg border border-border bg-secondary/20 p-3 text-xs">
                    <div>
                      <p className="font-semibold text-foreground">{link.label}</p>
                      <p className="text-[11px] text-muted-foreground">
                        {link.token_preview} · {link.access_count} views
                      </p>
                    </div>
                    {link.is_revoked ? (
                      <Badge variant="outline">Revoked</Badge>
                    ) : (
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={`Revoke ${link.label}`}
                        onClick={() => void handleRevoke(link.id)}
                        className="text-destructive hover:bg-destructive/10"
                      >
                        <Trash2 className="size-4" />
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </div>

        {/* Live Evidence Preview */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Synchronized Evidence Preview</CardTitle>
            <CardDescription>
              {portfolio?.last_synced_at
                ? `Last synced ${new Date(portfolio.last_synced_at).toLocaleString()}`
                : "Click Sync Evidence to snapshot your latest achievements."}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            {!portfolio ? (
              <p className="py-10 text-center text-sm text-muted-foreground">Loading preview...</p>
            ) : (
              <>
                <div>
                  <p className="mb-1.5 font-semibold uppercase tracking-wider text-muted-foreground">
                    Verified Skills ({portfolio.contents.verified_skills.length})
                  </p>
                  {portfolio.contents.verified_skills.length === 0 ? (
                    <p className="text-muted-foreground">No verified skills synced yet.</p>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {portfolio.contents.verified_skills.map((s) => (
                        <Badge key={s.skill_name} variant="success">
                          {s.skill_name} ({s.proficiency_label})
                        </Badge>
                      ))}
                    </div>
                  )}
                </div>

                <div>
                  <p className="mb-1.5 font-semibold uppercase tracking-wider text-muted-foreground">
                    Completed Projects ({portfolio.contents.completed_projects.length})
                  </p>
                  {portfolio.contents.completed_projects.length === 0 ? (
                    <p className="text-muted-foreground">No completed projects synced yet.</p>
                  ) : (
                    <div className="space-y-2">
                      {portfolio.contents.completed_projects.map((p) => (
                        <div key={p.title} className="rounded-lg border border-border bg-secondary/20 p-3">
                          <p className="font-semibold text-foreground">{p.title}</p>
                          <p className="mt-0.5 text-muted-foreground">{p.description}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div>
                  <p className="mb-1.5 font-semibold uppercase tracking-wider text-muted-foreground">
                    Assessments ({portfolio.contents.assessments.length})
                  </p>
                  {portfolio.contents.assessments.length === 0 ? (
                    <p className="text-muted-foreground">No assessments synced yet.</p>
                  ) : (
                    <div className="space-y-1.5">
                      {portfolio.contents.assessments.map((a, idx) => (
                        <div key={idx} className="flex items-center justify-between rounded-lg border border-border bg-secondary/20 px-3 py-2">
                          <span className="font-medium text-foreground">{a.career_title}</span>
                          <Badge variant="secondary">
                            {a.score_percentage !== null ? `${a.score_percentage.toFixed(0)}%` : "Pending"}
                          </Badge>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default PortfolioPage;
