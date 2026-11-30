import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

const upcoming = [
  {
    title: "Skill graph",
    copy: "Map verified skills against target roles and surface the shortest learning path.",
  },
  {
    title: "Employability score",
    copy: "Combine profile strength, evidence, and market demand into a single adaptive signal.",
  },
  {
    title: "Opportunity matching",
    copy: "Rank internships and roles using fit, readiness, and trajectory rather than keyword dumps.",
  },
];

export function OverviewPage() {
  return (
    <div className="space-y-8">
      <section className="rounded-2xl border border-white/5 bg-gradient-to-br from-violet-500/15 via-navy-800/40 to-transparent p-8 shadow-glow">
        <Badge>Platform foundation</Badge>
        <h1 className="mt-4 max-w-2xl font-display text-3xl font-semibold tracking-tight sm:text-4xl">
          Adaptive career intelligence, built as a modular monolith.
        </h1>
        <p className="mt-3 max-w-2xl text-sm leading-relaxed text-muted-foreground sm:text-base">
          CareerOS AI helps candidates understand where they stand, what to improve, and which opportunities they can
          realistically win. This release establishes auth, data, and interface scaffolding — not mock product data.
        </p>
      </section>

      <section className="grid gap-4 md:grid-cols-3">
        {upcoming.map((item) => (
          <Card key={item.title}>
            <CardHeader>
              <CardTitle>{item.title}</CardTitle>
              <CardDescription>{item.copy}</CardDescription>
            </CardHeader>
            <CardContent>
              <Badge variant="outline">Planned</Badge>
            </CardContent>
          </Card>
        ))}
      </section>
    </div>
  );
}
