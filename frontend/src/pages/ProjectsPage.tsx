import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import useSWR from "swr";
import { ArrowRight, FolderKanban, Sparkles } from "lucide-react";

import { ProjectIdeaCard } from "@/components/ProjectIdeaCard";
import { ProjectIdeaFilters } from "@/components/ProjectIdeaFilters";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchCareerProjectIdeas } from "@/lib/phase2Api";
import type { CareerProjectIdea } from "@/types/phase2";

const ALL_CATEGORIES = "All";

export function ProjectsPage() {
  const [searchTerm, setSearchTerm] = useState("");
  const [selectedCategory, setSelectedCategory] = useState(ALL_CATEGORIES);
  const { data, error, isLoading, mutate } = useSWR<CareerProjectIdea[]>(
    "career-project-ideas",
    fetchCareerProjectIdeas,
  );

  const ideas = data ?? [];
  const categories = useMemo(
    () => [ALL_CATEGORIES, ...new Set(ideas.map((idea) => idea.career_category))],
    [ideas],
  );
  const filteredIdeas = useMemo(() => {
    const normalizedSearch = searchTerm.trim().toLowerCase();

    return ideas.filter((idea) => {
      const matchesCategory = selectedCategory === ALL_CATEGORIES || idea.career_category === selectedCategory;
      const searchableText = [
        idea.title,
        idea.description,
        idea.career_title,
        idea.career_category,
        ...idea.skills,
      ].join(" ").toLowerCase();

      return matchesCategory && (!normalizedSearch || searchableText.includes(normalizedSearch));
    });
  }, [ideas, searchTerm, selectedCategory]);

  const resultLabel = isLoading
    ? "Loading project ideas…"
    : `${filteredIdeas.length} ${filteredIdeas.length === 1 ? "project idea" : "project ideas"}`;
  const briefLabel = isLoading
    ? "Loading briefs"
    : `${ideas.length} ${ideas.length === 1 ? "brief" : "briefs"}`;

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={
          <>
            <Badge variant="default"><FolderKanban data-icon="inline-start" />Project library</Badge>
            <Badge variant="outline">{briefLabel}</Badge>
          </>
        }
        title="Projects that turn skills into proof"
        description="Explore portfolio prompts from CareerOS&apos;s career catalog, each mapped to the skills it demonstrates. Project progress tracking is not available yet."
        actions={
          <Link to="/careers" className={buttonVariants({ variant: "outline", size: "sm" })}>
            <Sparkles data-icon="inline-start" />Explore careers
          </Link>
        }
      />

      <ProjectIdeaFilters
        categories={categories}
        selectedCategory={selectedCategory}
        searchTerm={searchTerm}
        resultLabel={resultLabel}
        onCategoryChange={setSelectedCategory}
        onSearchChange={setSearchTerm}
      />

      {isLoading && (
        <div role="status" aria-busy="true" aria-label="Loading project ideas" className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
          <span className="sr-only">Loading project ideas</span>
          {Array.from({ length: 6 }, (_, index) => (
            <Card key={index} aria-hidden="true" className="flex h-full flex-col gap-5 border-border bg-card p-5">
              <div className="flex items-center justify-between">
                <Skeleton className="size-10" />
                <Skeleton className="h-5 w-28" />
              </div>
              <div className="flex flex-col gap-3">
                <Skeleton className="h-6 w-3/4" />
                <Skeleton className="h-4 w-full" />
                <Skeleton className="h-4 w-5/6" />
              </div>
              <div className="mt-auto flex gap-2">
                <Skeleton className="h-6 w-20" />
                <Skeleton className="h-6 w-24" />
                <Skeleton className="h-6 w-16" />
              </div>
            </Card>
          ))}
        </div>
      )}

      {!isLoading && error && !data && (
        <Card role="alert" className="border-destructive/20 bg-card">
          <CardHeader>
            <CardTitle>Project ideas are unavailable</CardTitle>
            <CardDescription>We couldn&apos;t load the career catalog right now. Please try again.</CardDescription>
          </CardHeader>
          <CardFooter>
            <Button type="button" variant="outline" onClick={() => void mutate()}>
              Try again <ArrowRight data-icon="inline-end" />
            </Button>
          </CardFooter>
        </Card>
      )}

      {!isLoading && !error && ideas.length === 0 && (
        <Card className="border-dashed border-border bg-card">
          <CardContent className="flex flex-col items-center gap-3 py-12 text-center">
            <span className="flex size-12 items-center justify-center rounded-2xl bg-secondary text-muted-foreground">
              <FolderKanban className="size-5" aria-hidden="true" />
            </span>
            <div className="flex flex-col gap-1">
              <h2 className="font-semibold text-foreground">No project briefs yet</h2>
              <p className="max-w-md text-sm leading-6 text-muted-foreground">
                Project ideas will appear here when they are available in the career catalog.
              </p>
            </div>
            <Link to="/careers" className="text-sm font-semibold text-primary hover:underline">
              Explore career paths
            </Link>
          </CardContent>
        </Card>
      )}

      {!isLoading && !error && ideas.length > 0 && filteredIdeas.length === 0 && (
        <Card className="border-dashed border-border bg-card">
          <CardContent className="flex flex-col items-center gap-3 py-12 text-center">
            <span className="flex size-12 items-center justify-center rounded-2xl bg-secondary text-muted-foreground">
              <Sparkles className="size-5" aria-hidden="true" />
            </span>
            <div className="flex flex-col gap-1">
              <h2 className="font-semibold text-foreground">No ideas match these filters</h2>
              <p className="text-sm text-muted-foreground">Try another category or search term.</p>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                setSearchTerm("");
                setSelectedCategory(ALL_CATEGORIES);
              }}
            >
              Clear filters
            </Button>
          </CardContent>
        </Card>
      )}

      {!isLoading && !error && filteredIdeas.length > 0 && (
        <section aria-label="Career project ideas" className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
          {filteredIdeas.map((idea) => (
            <ProjectIdeaCard key={`${idea.career_id}-${idea.title}`} idea={idea} />
          ))}
        </section>
      )}
    </div>
  );
}
