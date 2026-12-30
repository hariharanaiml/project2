import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AlertCircle, CheckCircle2, FileBadge2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { fetchPublicPortfolio } from "@/lib/portfolioApi";
import type { PublicPortfolioView } from "@/types/portfolio";

export function PublicPortfolioPage() {
  const { shareToken } = useParams<{ shareToken: string }>();
  const [portfolio, setPortfolio] = useState<PublicPortfolioView | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!shareToken) return;
    let active = true;
    setLoading(true);
    fetchPublicPortfolio(shareToken)
      .then((data) => {
        if (active) {
          setPortfolio(data);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Portfolio unavailable or expired.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [shareToken]);

  if (loading) {
    return (
      <div className="mx-auto max-w-4xl px-4 py-12">
        <div className="h-48 animate-pulse rounded-2xl bg-secondary" />
      </div>
    );
  }

  if (error || !portfolio) {
    return (
      <div className="mx-auto max-w-xl px-4 py-16 text-center">
        <div className="rounded-2xl border border-destructive/20 bg-destructive/10 p-8 text-destructive">
          <AlertCircle className="mx-auto size-10" aria-hidden="true" />
          <h1 className="mt-3 text-lg font-bold">Portfolio Unavailable</h1>
          <p className="mt-1 text-sm">{error || "This share link is invalid, revoked, or expired."}</p>
          <Link to="/" className="mt-4 inline-block text-sm font-medium text-primary underline">
            Return to CareerOS AI
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-6 px-4 py-10">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="default" className="gap-1">
              <FileBadge2 className="size-3.5" aria-hidden="true" />
              Verified Career Evidence Portfolio
            </Badge>
          </div>
          <CardTitle className="mt-2 font-display text-2xl">{portfolio.student_display_name}</CardTitle>
          <CardDescription className="text-base text-foreground/90">{portfolio.headline}</CardDescription>
          {portfolio.bio && <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{portfolio.bio}</p>}
        </CardHeader>
      </Card>

      {portfolio.verified_skills.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Verified Skills</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {portfolio.verified_skills.map((skill) => (
              <Badge key={skill.skill_name} variant="success" className="gap-1">
                <CheckCircle2 className="size-3" aria-hidden="true" />
                {skill.skill_name} · {skill.proficiency_label}
              </Badge>
            ))}
          </CardContent>
        </Card>
      )}

      {portfolio.completed_projects.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Completed Projects</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {portfolio.completed_projects.map((proj) => (
              <div key={proj.title} className="rounded-xl border border-border bg-secondary/20 p-4 text-sm">
                <p className="font-semibold text-foreground">{proj.title}</p>
                <p className="mt-1 text-xs text-muted-foreground">{proj.description}</p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {proj.tech_stack.map((t) => (
                    <Badge key={t} variant="secondary">
                      {t}
                    </Badge>
                  ))}
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {portfolio.assessments.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Verified Assessments</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            {portfolio.assessments.map((a, idx) => (
              <div key={idx} className="flex items-center justify-between rounded-lg border border-border px-3 py-2">
                <span>{a.career_title}</span>
                <Badge variant="secondary">
                  {a.score_percentage !== null ? `${a.score_percentage.toFixed(0)}%` : "Pending"}
                </Badge>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

export default PublicPortfolioPage;
