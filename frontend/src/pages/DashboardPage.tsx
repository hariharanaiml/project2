import { Link } from "react-router-dom";
import {
  ArrowRight,
  Briefcase,
  CheckCircle2,
  Clock,
  Compass,
  GraduationCap,
  Sparkles,
  User,
  Wrench,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/context/AuthContext";

export function DashboardPage() {
  const { user, profile } = useAuth();

  const studentName = profile?.full_name || user?.full_name || "Student";
  const isOnboarded = profile?.onboarding_completed || user?.onboarding_completed;

  return (
    <div className="space-y-8">
      {/* Welcome Banner */}
      <section className="relative overflow-hidden rounded-2xl border border-white/5 bg-gradient-to-br from-violet-600/20 via-navy-800/40 to-transparent p-6 sm:p-8 shadow-glow">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <Badge variant="default" className="gap-1">
                <Sparkles className="h-3 w-3" />
                Phase 3 Active • AI Learning Roadmaps
              </Badge>
              {isOnboarded ? (
                <Badge variant="success" className="gap-1">
                  <CheckCircle2 className="h-3 w-3" />
                  Onboarding Complete
                </Badge>
              ) : (
                <Badge variant="warning">Onboarding Pending</Badge>
              )}
            </div>
            <h1 className="mt-3 font-display text-2xl font-bold tracking-tight sm:text-3xl">
              Welcome, {studentName}
            </h1>
            <p className="mt-1 text-sm text-muted-foreground sm:text-base">
              {profile?.institution ? `${profile.institution} • ` : ""}
              Targeting: <span className="font-medium text-foreground">{profile?.preferred_career || "Software Career"}</span>
            </p>
          </div>

          <div className="flex flex-wrap gap-2.5">
            <Link
              to="/careers"
              className="inline-flex items-center justify-center gap-1.5 rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground shadow-glow hover:bg-primary/90 transition-colors"
            >
              <Compass className="mr-1.5 h-3.5 w-3.5" />
              Explore Careers
            </Link>
            <Link
              to="/roadmaps"
              className="inline-flex items-center justify-center gap-1.5 rounded-md border border-border bg-secondary/60 px-3 py-1.5 text-xs font-medium hover:bg-secondary transition-colors"
            >
              <Sparkles className="mr-1.5 h-3.5 w-3.5 text-primary" />
              My Roadmap
            </Link>
            <Link
              to="/career-matches"
              className="inline-flex items-center justify-center gap-1.5 rounded-md border border-border bg-secondary/60 px-3 py-1.5 text-xs font-medium hover:bg-secondary transition-colors"
            >
              <Sparkles className="mr-1.5 h-3.5 w-3.5 text-primary" />
              My Career Matches
            </Link>
            <Link
              to="/profile"
              className="inline-flex items-center justify-center gap-1.5 rounded-md border border-border bg-transparent px-3 py-1.5 text-xs font-medium hover:bg-secondary transition-colors"
            >
              <User className="mr-1.5 h-3.5 w-3.5" />
              Full Profile
            </Link>
          </div>
        </div>
      </section>

      {/* Grid of Real Profile Information */}
      <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
        {/* Career Objective Card */}
        <Card className="border-white/5 bg-navy-900/60 shadow-sm">
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle className="flex items-center gap-2 text-base font-semibold">
                <Briefcase className="h-4 w-4 text-primary" />
                Target Role
              </CardTitle>
              <Badge variant="outline" className="text-[10px]">Active Goal</Badge>
            </div>
            <CardDescription>Your declared career trajectory</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-xl font-bold text-foreground">
              {profile?.preferred_career || "Not specified"}
            </p>
            <div className="flex items-center gap-4 text-xs text-muted-foreground">
              <div className="flex items-center gap-1.5">
                <Clock className="h-3.5 w-3.5 text-primary" />
                <span>{profile?.weekly_learning_hours || 0} hrs / week</span>
              </div>
              <div className="flex items-center gap-1.5">
                <Compass className="h-3.5 w-3.5 text-primary" />
                <span>Timeline: {profile?.target_timeline || "Flexible"}</span>
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Academic Card */}
        <Card className="border-white/5 bg-navy-900/60 shadow-sm">
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle className="flex items-center gap-2 text-base font-semibold">
                <GraduationCap className="h-4 w-4 text-primary" />
                Academic Affiliation
              </CardTitle>
              <Badge variant="outline" className="text-[10px]">Education</Badge>
            </div>
            <CardDescription>Academic institution & status</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            <p className="font-semibold text-foreground">
              {profile?.institution || "Academic institution not set"}
            </p>
            <p className="text-xs text-muted-foreground">
              {profile?.degree || "Degree"} {profile?.specialization ? `(${profile.specialization})` : ""}
            </p>
            <p className="text-xs text-muted-foreground">
              Graduation: {profile?.graduation_year || "—"} (Year {profile?.current_year_of_study || "—"})
            </p>
          </CardContent>
        </Card>

        {/* Account Security Card */}
        <Card className="border-white/5 bg-navy-900/60 shadow-sm">
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle className="flex items-center gap-2 text-base font-semibold">
                <User className="h-4 w-4 text-primary" />
                Account Security
              </CardTitle>
              <Badge variant="success" className="text-[10px]">Verified Hash</Badge>
            </div>
            <CardDescription>Authenticated identity info</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs text-muted-foreground">
            <p>Email: <span className="text-foreground">{user?.email}</span></p>
            <p>Auth Type: <span className="text-foreground">Argon2 + JWT Bearer</span></p>
            <p>Status: <span className="text-emerald-400 font-medium">Active Student Account</span></p>
          </CardContent>
        </Card>
      </div>

      {/* Self-Reported Skills Section */}
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="font-display text-lg font-semibold tracking-tight">Self-Reported Technical Skills</h2>
            <p className="text-xs text-muted-foreground">
              Baseline inventory reported during onboarding. Verified scoring unlocks in Phase 3.
            </p>
          </div>
          <Badge variant="outline" className="border-amber-500/30 text-amber-300 bg-amber-500/10 text-xs">
            Self-Reported • Unverified
          </Badge>
        </div>

        <Card className="border-white/5 bg-navy-900/40 p-4">
          <div className="flex flex-wrap gap-2">
            {profile?.self_reported_skills && profile.self_reported_skills.length > 0 ? (
              profile.self_reported_skills.map((skill) => (
                <div
                  key={skill}
                  className="flex items-center gap-1.5 rounded-lg border border-white/5 bg-secondary/50 px-3 py-1.5 text-xs font-medium"
                >
                  <Wrench className="h-3 w-3 text-primary" />
                  <span>{skill}</span>
                </div>
              ))
            ) : (
              <p className="text-xs text-muted-foreground">No baseline technical skills reported yet.</p>
            )}
          </div>
        </Card>
      </section>

      {/* Domain Interests Section */}
      <section className="space-y-4">
        <div>
          <h2 className="font-display text-lg font-semibold tracking-tight">Selected Domains of Interest</h2>
          <p className="text-xs text-muted-foreground">Focus areas that will guide your upcoming career recommendations</p>
        </div>

        <Card className="border-white/5 bg-navy-900/40 p-4">
          <div className="flex flex-wrap gap-2">
            {profile?.interests && profile.interests.length > 0 ? (
              profile.interests.map((interest) => (
                <Badge key={interest} variant="default" className="text-xs">
                  {interest}
                </Badge>
              ))
            ) : (
              <p className="text-xs text-muted-foreground">No interest domains selected.</p>
            )}
          </div>
        </Card>
      </section>

      {/* Upcoming Roadmap Card (Honest Hackathon Preview) */}
      <Card className="rounded-2xl border border-white/5 bg-secondary/20 p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <Badge variant="outline">Coming in Phase 2 & 3</Badge>
            <h3 className="font-display text-base font-semibold">Adaptive Career Intelligence Engine</h3>
            <p className="max-w-xl text-xs text-muted-foreground">
              Next phases will introduce the Role Taxonomy graph, Skill Gap Analysis, and adaptive coding quizzes
              to measure verified technical proficiency.
            </p>
          </div>
          <Link
            to="/profile"
            className="inline-flex items-center gap-1.5 rounded-md bg-secondary px-3 py-1.5 text-xs font-medium text-secondary-foreground hover:bg-secondary/80 transition-colors shrink-0"
          >
            Update Profile Info
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </Card>
    </div>
  );
}
