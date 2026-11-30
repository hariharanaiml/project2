import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  CheckCircle2,
  Compass,
  Filter,
  Layers,
  Search,
  Sparkles,
  Wrench,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { fetchCareers } from "@/lib/phase2Api";
import type { CareerRoleSummary } from "@/types/phase2";

const CATEGORIES = [
  "All",
  "Software Engineering",
  "Data & Analytics",
  "AI & Machine Learning",
  "Cloud & Infrastructure",
];

export function CareerExplorePage() {
  const [careers, setCareers] = useState<CareerRoleSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchTerm, setSearchTerm] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("All");

  useEffect(() => {
    let isMounted = true;
    setLoading(true);
    fetchCareers({
      search: searchTerm,
      category: selectedCategory,
    })
      .then((data) => {
        if (isMounted) {
          setCareers(data);
          setError(null);
        }
      })
      .catch((err) => {
        if (isMounted) {
          setError(err instanceof Error ? err.message : "Failed to load careers");
        }
      })
      .finally(() => {
        if (isMounted) setLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, [searchTerm, selectedCategory]);

  return (
    <div className="space-y-8">
      {/* Header section */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <Badge variant="default" className="gap-1">
              <Compass className="h-3 w-3" />
              Career Role Catalogue
            </Badge>
            <Badge variant="outline">6 Verified Roles</Badge>
          </div>
          <h1 className="mt-2 font-display text-2xl font-bold tracking-tight sm:text-3xl text-foreground">
            Explore Tech Careers
          </h1>
          <p className="mt-1 text-sm text-muted-foreground sm:text-base">
            Discover role responsibilities, realistic skill requirements, and benchmark your readiness.
          </p>
        </div>

        <div className="flex gap-2">
          <Link to="/career-matches">
            <Button variant="outline" size="sm" className="gap-1.5">
              <Sparkles className="h-4 w-4 text-primary" />
              My Career Matches
            </Button>
          </Link>
          <Link to="/skills">
            <Button variant="secondary" size="sm" className="gap-1.5">
              <Layers className="h-4 w-4" />
              My Skills
            </Button>
          </Link>
        </div>
      </div>

      {/* Filter and Search controls */}
      <div className="flex flex-col gap-4 rounded-xl border border-white/5 bg-navy-900/60 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            placeholder="Search roles, technologies, or skills (e.g. Python, React, Cloud)..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="pl-9 bg-navy-950/50"
          />
        </div>

        <div className="flex items-center gap-2 overflow-x-auto pb-1 sm:pb-0">
          <Filter className="h-4 w-4 text-muted-foreground shrink-0 hidden sm:block" />
          {CATEGORIES.map((cat) => (
            <Button
              key={cat}
              variant={selectedCategory === cat ? "default" : "outline"}
              size="sm"
              onClick={() => setSelectedCategory(cat)}
              className="text-xs whitespace-nowrap"
            >
              {cat}
            </Button>
          ))}
        </div>
      </div>

      {/* Loading state */}
      {loading && (
        <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <Card key={i} className="animate-pulse border-white/5 bg-navy-900/40">
              <CardHeader className="space-y-2">
                <div className="h-4 w-24 rounded bg-white/10" />
                <div className="h-6 w-3/4 rounded bg-white/10" />
                <div className="h-12 w-full rounded bg-white/5" />
              </CardHeader>
              <CardContent className="h-24 bg-white/5 rounded-md m-4" />
            </Card>
          ))}
        </div>
      )}

      {/* Error state */}
      {!loading && error && (
        <div className="rounded-xl border border-destructive/20 bg-destructive/10 p-6 text-center text-destructive">
          <p className="font-semibold">Unable to load career catalogue</p>
          <p className="mt-1 text-sm">{error}</p>
          <Button variant="outline" size="sm" onClick={() => window.location.reload()} className="mt-4">
            Retry
          </Button>
        </div>
      )}

      {/* Empty state */}
      {!loading && !error && careers.length === 0 && (
        <div className="rounded-xl border border-white/5 bg-navy-900/40 p-12 text-center">
          <Compass className="mx-auto h-12 w-12 text-muted-foreground/50" />
          <h3 className="mt-4 text-base font-semibold text-foreground">No careers match your search</h3>
          <p className="mt-1 text-sm text-muted-foreground">
            Try adjusting your search terms or selecting a different category filter.
          </p>
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setSearchTerm("");
              setSelectedCategory("All");
            }}
            className="mt-4"
          >
            Clear Filters
          </Button>
        </div>
      )}

      {/* Careers grid */}
      {!loading && !error && careers.length > 0 && (
        <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
          {careers.map((career) => (
            <Card
              key={career.id}
              className="flex flex-col border-white/5 bg-navy-900/60 transition-all duration-200 hover:border-primary/30 hover:shadow-glow-sm"
            >
              <CardHeader className="space-y-2">
                <div className="flex items-center justify-between">
                  <Badge variant="outline" className="text-xs">
                    {career.category}
                  </Badge>
                  {career.has_assessment && (
                    <Badge variant="success" className="text-[10px] gap-1">
                      <CheckCircle2 className="h-3 w-3" />
                      Assessment Ready
                    </Badge>
                  )}
                </div>
                <CardTitle className="font-display text-lg font-bold text-foreground">
                  {career.title}
                </CardTitle>
                <CardDescription className="line-clamp-2 text-xs leading-relaxed">
                  {career.description}
                </CardDescription>
              </CardHeader>

              <CardContent className="flex-1 space-y-4">
                {/* Top Required Skills */}
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-2 flex items-center gap-1.5">
                    <Layers className="h-3.5 w-3.5 text-primary" />
                    Key Skill Requirements
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {career.top_skills.map((s) => (
                      <span
                        key={s.skill_id}
                        className="inline-flex items-center gap-1 rounded-md border border-white/5 bg-secondary/60 px-2 py-0.5 text-xs text-foreground/90"
                      >
                        {s.skill_name}
                        <span className="text-[10px] text-primary/80 font-mono font-medium">
                          Lv.{s.required_proficiency}
                        </span>
                      </span>
                    ))}
                  </div>
                </div>

                {/* Typical Tools */}
                {career.typical_tools.length > 0 && (
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-1.5 flex items-center gap-1.5">
                      <Wrench className="h-3.5 w-3.5 text-muted-foreground" />
                      Typical Tools
                    </p>
                    <p className="text-xs text-muted-foreground line-clamp-1">
                      {career.typical_tools.join(" • ")}
                    </p>
                  </div>
                )}
              </CardContent>

              <CardFooter className="flex items-center justify-between border-t border-white/5 pt-4">
                <Link to={`/careers/${career.id}/skill-gaps`}>
                  <Button variant="ghost" size="sm" className="text-xs text-muted-foreground hover:text-foreground">
                    Compare Skills
                  </Button>
                </Link>

                <Link to={`/careers/${career.id}`}>
                  <Button size="sm" className="gap-1 text-xs">
                    View Details
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Button>
                </Link>
              </CardFooter>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
