import { ArrowRight, ClipboardCheck, Compass, Layers, Map, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";

const workspaceFeatures = [
  {
    title: "Explore careers",
    copy: "Compare real role requirements and find paths that fit your interests.",
    href: "/careers",
    action: "Browse career paths",
    icon: Compass,
  },
  {
    title: "Understand your skills",
    copy: "Separate verified skills from self-reported evidence and see proficiency clearly.",
    href: "/skills",
    action: "View skill profile",
    icon: Layers,
  },
  {
    title: "Assess your readiness",
    copy: "Use role-specific assessments to surface strengths and practical skill gaps.",
    href: "/assessments",
    action: "View assessments",
    icon: ClipboardCheck,
  },
  {
    title: "Build a learning plan",
    copy: "Turn the gaps in your selected career path into a structured roadmap.",
    href: "/roadmaps",
    action: "Open your roadmap",
    icon: Map,
  },
];

export function OverviewPage() {
  const { user, profile, isAuthenticated } = useAuth();
  const memberName = profile?.full_name || user?.full_name;
  const firstName = memberName?.trim().split(/\s+/)[0];

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-8 pb-8">
      <section className="overflow-hidden rounded-3xl border border-border bg-gradient-to-br from-primary/[0.07] via-white to-sky-50 p-6 shadow-sm sm:p-8 lg:p-10">
        <div className="grid items-center gap-8 lg:grid-cols-[minmax(0,1.3fr)_minmax(17rem,0.7fr)] lg:gap-12">
          <div>
            <Badge variant="secondary" className="gap-1.5 rounded-full px-3 py-1 text-primary">
              <Sparkles className="size-3.5" aria-hidden="true" /> Career intelligence workspace
            </Badge>
            <h1 className="mt-5 max-w-3xl font-display text-3xl font-semibold leading-tight tracking-tight text-foreground sm:text-4xl lg:text-5xl">
              {isAuthenticated && firstName ? `Welcome back, ${firstName}.` : "Make your next career move measurable."}
            </h1>
            <p className="mt-4 max-w-2xl text-sm leading-6 text-muted-foreground sm:text-base sm:leading-7">
              Explore career paths, understand your skills against real role requirements, and build a focused learning plan—all in one clear workspace.
            </p>
            <div className="mt-6 flex flex-wrap items-center gap-3">
              <Link
                to={isAuthenticated ? "/dashboard" : "/register"}
                className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-primary px-5 text-sm font-semibold text-primary-foreground shadow-glow transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
              >
                {isAuthenticated ? "Open your workspace" : "Create your free account"}
                <ArrowRight className="size-4" aria-hidden="true" />
              </Link>
              <Link
                to={isAuthenticated ? "/careers" : "/login"}
                className="inline-flex min-h-11 items-center justify-center rounded-xl px-4 text-sm font-semibold text-muted-foreground transition-colors hover:bg-white hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
              >
                {isAuthenticated ? "Explore careers" : "Sign in"}
              </Link>
            </div>
          </div>

          <aside aria-label="CareerOS learning flow" className="rounded-2xl border border-white/80 bg-white/85 p-5 shadow-sm backdrop-blur-sm sm:p-6">
            <div className="flex items-center gap-3 border-b border-border pb-4">
              <span className="flex size-10 items-center justify-center rounded-xl bg-primary/10 text-primary">
                <Sparkles className="size-5" aria-hidden="true" />
              </span>
              <div>
                <p className="text-sm font-semibold text-foreground">Your path, made clearer</p>
                <p className="mt-0.5 text-xs text-muted-foreground">A connected career workflow</p>
              </div>
            </div>
            <ol className="mt-5 flex flex-col gap-4">
              {[
                { label: "Explore a direction", icon: Compass },
                { label: "Assess your skills", icon: ClipboardCheck },
                { label: "Follow a roadmap", icon: Map },
              ].map(({ label, icon: Icon }, index) => (
                <li key={label} className="flex items-center gap-3">
                  <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-secondary text-xs font-semibold text-foreground">{index + 1}</span>
                  <Icon className="size-4 text-primary" aria-hidden="true" />
                  <span className="text-sm font-medium text-foreground">{label}</span>
                  {index < 2 && <ArrowRight className="ml-auto size-3.5 text-muted-foreground" aria-hidden="true" />}
                </li>
              ))}
            </ol>
            <p className="mt-5 border-t border-border pt-4 text-xs leading-5 text-muted-foreground">
              Recommendations and progress are based on your own profile and assessment data—not sample metrics.
            </p>
          </aside>
        </div>
      </section>

      <section aria-labelledby="workspace-tools-heading">
        <div className="mb-4 flex flex-col gap-1 sm:mb-5">
          <h2 id="workspace-tools-heading" className="font-display text-xl font-semibold tracking-tight text-foreground sm:text-2xl">A focused toolkit for your next step</h2>
          <p className="text-sm leading-6 text-muted-foreground">Start with the part of your career journey you want to work on today.</p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          {workspaceFeatures.map(({ title, copy, href, action, icon: Icon }) => (
            <Link key={title} to={href} className="group rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2">
              <Card className="h-full transition-all duration-200 group-hover:-translate-y-0.5 group-hover:border-primary/25 group-hover:shadow-md">
                <CardContent className="flex h-full min-h-44 flex-col p-5 sm:p-6">
                  <div className="flex items-start justify-between gap-4">
                    <span className="flex size-10 items-center justify-center rounded-xl bg-secondary text-primary transition-colors group-hover:bg-primary/10">
                      <Icon className="size-5" aria-hidden="true" />
                    </span>
                    <ArrowRight className="size-4 text-muted-foreground transition-transform group-hover:translate-x-1 group-hover:text-primary" aria-hidden="true" />
                  </div>
                  <h3 className="mt-5 font-display text-base font-semibold text-foreground">{title}</h3>
                  <p className="mt-2 flex-1 text-sm leading-6 text-muted-foreground">{copy}</p>
                  <span className="mt-4 text-xs font-semibold text-primary">{action}</span>
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}
