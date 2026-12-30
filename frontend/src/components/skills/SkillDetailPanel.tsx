import { Link } from "react-router-dom";
import {
  ArrowRight,
  Award,
  CheckCircle2,
  Compass,
  FileText,
  HelpCircle,
  ShieldAlert,
  TrendingUp,
  X,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import type {
  AssessmentAttemptSummary,
  CareerRoleSummary,
  RoleSkill,
  SkillGapItem,
  StudentSkill,
} from "@/types/phase2";

interface SkillDetailPanelProps {
  skill: StudentSkill;
  description?: string;
  relatedRoles: Array<{ career: CareerRoleSummary; req: RoleSkill }>;
  gapItem?: SkillGapItem;
  recentAttempts: AssessmentAttemptSummary[];
  onClose: () => void;
}

function formatEvidenceSource(source: StudentSkill["evidence_source"]): string {
  switch (source) {
    case "assessment":
      return "Verified Technical Assessment";
    case "self_reported":
      return "Self-Reported (Onboarding / Profile)";
    case "mixed":
      return "Mixed (Assessment + Self-Reported)";
    case "project":
      return "Verified Project Evidence";
    default:
      return "Insufficient Evidence";
  }
}

export function SkillDetailPanel({
  skill,
  description,
  relatedRoles,
  gapItem,
  recentAttempts,
  onClose,
}: SkillDetailPanelProps) {
  const hasProficiency = skill.proficiency_level !== null;
  const progressPct = hasProficiency ? Math.min(100, ((skill.proficiency_level ?? 0) / 5) * 100) : 0;

  return (
    <Card className="border-primary/30 bg-card shadow-sm" aria-label={`Skill details for ${skill.skill_name}`}>
      <CardHeader className="pb-4">
        <div className="flex items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="outline" className="text-xs">
                {skill.skill_category}
              </Badge>
              {skill.is_verified ? (
                <Badge variant="success" className="gap-1 text-xs">
                  <CheckCircle2 className="h-3 w-3" />
                  Verified Skill
                </Badge>
              ) : skill.evidence_source === "unknown" || !hasProficiency ? (
                <Badge variant="secondary" className="gap-1 text-xs">
                  <HelpCircle className="h-3 w-3" />
                  Insufficient Evidence
                </Badge>
              ) : (
                <Badge variant="warning" className="gap-1 text-xs">
                  <ShieldAlert className="h-3 w-3" />
                  Self-Reported
                </Badge>
              )}
            </div>

            <CardTitle className="font-display text-xl font-bold text-foreground">
              {skill.skill_name}
            </CardTitle>
            <CardDescription className="text-xs leading-relaxed">
              {description ||
                "Core technical competency tracked across CareerOS assessments and role benchmarks."}
            </CardDescription>
          </div>

          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label="Close skill detail panel"
            onClick={onClose}
            className="shrink-0"
          >
            <X className="h-4 w-4" />
          </Button>
        </div>
      </CardHeader>

      <CardContent className="grid gap-6 md:grid-cols-2">
        {/* Left: Proficiency & Evidence History */}
        <div className="space-y-4">
          <div className="rounded-xl border border-white/5 bg-secondary/30 p-4 space-y-2.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-muted-foreground">Current Proficiency</span>
              <span className="font-semibold text-foreground">
                {hasProficiency
                  ? `${skill.proficiency_level?.toFixed(1)} / 5.0 · ${skill.proficiency_label}`
                  : "Insufficient Evidence"}
              </span>
            </div>
            {hasProficiency ? (
              <Progress value={progressPct} className="h-2" />
            ) : (
              <p className="text-[11px] text-muted-foreground">
                No proficiency score is assigned until you record self-reported experience or complete an assessment.
              </p>
            )}
          </div>

          <div className="rounded-xl border border-white/5 bg-secondary/20 p-4 space-y-2 text-xs">
            <p className="flex items-center gap-1.5 font-semibold uppercase tracking-wider text-[11px] text-muted-foreground">
              <FileText className="h-3.5 w-3.5 text-primary" />
              Evidence & Assessment History
            </p>
            <div className="space-y-1.5 text-muted-foreground">
              <p>
                Evidence Type:{" "}
                <strong className="text-foreground">{formatEvidenceSource(skill.evidence_source)}</strong>
              </p>
              <p>
                Verification Status:{" "}
                <strong className="text-foreground">
                  {skill.is_verified ? "Verified by objective evidence" : "Unverified"}
                </strong>
              </p>
              {skill.assessment_score_pct !== null && (
                <p>
                  Latest Skill Assessment Score:{" "}
                  <strong className="text-emerald-700">{skill.assessment_score_pct.toFixed(1)}%</strong>
                </p>
              )}
              {skill.last_assessed_at && (
                <p>
                  Last Assessed:{" "}
                  <strong className="text-foreground">
                    {new Date(skill.last_assessed_at).toLocaleDateString()}
                  </strong>
                </p>
              )}
            </div>

            {recentAttempts.length > 0 && (
              <div className="mt-3 space-y-1.5 border-t border-white/5 pt-2.5">
                <p className="text-[11px] font-medium text-foreground">Recent Role Assessments</p>
                {recentAttempts.slice(0, 3).map((att) => (
                  <Link
                    key={att.attempt_id}
                    to={`/assessments/attempts/${att.attempt_id}`}
                    className="flex items-center justify-between rounded-lg border border-white/5 bg-navy-950/50 px-2.5 py-1.5 text-[11px] hover:border-primary/30"
                  >
                    <span className="truncate text-foreground">{att.career_title}</span>
                    <span className="shrink-0 font-mono text-primary">
                      {att.score_percentage !== null ? `${att.score_percentage.toFixed(0)}%` : att.status}
                    </span>
                  </Link>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Right: Related Career Requirements & Next Actions */}
        <div className="space-y-4">
          {gapItem && (
            <div className="rounded-xl border border-white/5 bg-secondary/25 p-4 space-y-2 text-xs">
              <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                <TrendingUp className="h-3.5 w-3.5 text-primary" />
                Target Career Benchmark
              </p>
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground">
                  Required: <strong className="text-foreground">{gapItem.required_proficiency}/5</strong> (
                  {gapItem.required_proficiency_label})
                </span>
                <Badge
                  variant={
                    gapItem.status === "met"
                      ? "success"
                      : gapItem.status === "unknown"
                      ? "warning"
                      : "destructive"
                  }
                  className="text-[10px]"
                >
                  {gapItem.status === "met"
                    ? "Target Met"
                    : gapItem.status === "unknown"
                    ? "Unassessed"
                    : `Gap ${gapItem.gap.toFixed(1)}`}
                </Badge>
              </div>
              <p className="text-[11px] text-muted-foreground">
                Importance: {gapItem.importance_label} ({(gapItem.importance_weight * 100).toFixed(0)}% weight)
              </p>
            </div>
          )}

          <div className="rounded-xl border border-white/5 bg-secondary/20 p-4 space-y-2.5 text-xs">
            <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              <Award className="h-3.5 w-3.5 text-primary" />
              Related Career Requirements
            </p>
            {relatedRoles.length > 0 ? (
              <div className="space-y-2">
                {relatedRoles.map(({ career, req }) => (
                  <div
                    key={career.id}
                    className="flex items-center justify-between gap-2 rounded-lg border border-white/5 bg-navy-950/50 px-3 py-2"
                  >
                    <div className="min-w-0">
                      <Link
                        to={`/careers/${career.id}`}
                        className="block truncate font-medium text-foreground hover:text-primary"
                      >
                        {career.title}
                      </Link>
                      <span className="text-[10px] text-muted-foreground">
                        Target Lv.{req.required_proficiency}/5 ({req.importance_label})
                      </span>
                    </div>
                    {career.has_assessment && (
                      <Link to={`/careers/${career.id}/assessment`} className="shrink-0">
                        <Button size="sm" variant="outline" className="h-7 px-2 text-[11px]">
                          Assess
                        </Button>
                      </Link>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-muted-foreground">
                Explore the career catalogue to see which roles prioritize {skill.skill_name}.
              </p>
            )}
          </div>

          <div className="flex flex-wrap gap-2">
            {relatedRoles[0]?.career.has_assessment ? (
              <Link to={`/careers/${relatedRoles[0].career.id}/assessment`}>
                <Button size="sm" className="gap-1.5 text-xs shadow-glow">
                  Verify via Role Assessment
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </Link>
            ) : (
              <Link to="/careers">
                <Button size="sm" className="gap-1.5 text-xs shadow-glow">
                  <Compass className="h-3.5 w-3.5" />
                  Browse Role Assessments
                </Button>
              </Link>
            )}
            <Link to="/roadmaps">
              <Button variant="outline" size="sm" className="text-xs">
                Open Learning Roadmap
              </Button>
            </Link>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
