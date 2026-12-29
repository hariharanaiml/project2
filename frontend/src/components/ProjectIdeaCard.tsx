import { ArrowUpRight, FolderKanban } from "lucide-react";
import { Link } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import type { CareerProjectIdea } from "@/types/phase2";

interface ProjectIdeaCardProps {
  idea: CareerProjectIdea;
}

export function ProjectIdeaCard({ idea }: ProjectIdeaCardProps) {
  return (
    <Card className="flex h-full flex-col border-border bg-card transition-all hover:border-primary/40 hover:shadow-glow-sm">
      <CardHeader className="gap-4">
        <div className="flex items-start justify-between gap-3">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-accent text-accent-foreground">
            <FolderKanban className="size-5" aria-hidden="true" />
          </span>
          <Badge variant="outline" className="max-w-[70%] text-right">
            {idea.career_category}
          </Badge>
        </div>
        <div className="flex flex-col gap-2">
          <CardTitle className="font-display text-lg font-semibold leading-snug">{idea.title}</CardTitle>
          <CardDescription className="line-clamp-3 text-sm leading-6">{idea.description}</CardDescription>
        </div>
      </CardHeader>

      <CardContent className="flex-1">
        <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Skills in focus</p>
        {idea.skills.length > 0 ? (
          <div className="flex flex-wrap gap-2">
            {idea.skills.map((skill) => (
              <Badge key={`${idea.career_id}-${skill}`} variant="secondary" className="font-normal">
                {skill}
              </Badge>
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">No skill tags have been provided for this brief.</p>
        )}
      </CardContent>

      <CardFooter className="mt-5 border-t border-border bg-secondary/40">
        <Link
          to={`/careers/${idea.career_id}`}
          aria-label={`Explore ${idea.career_title} career details`}
          className="inline-flex min-h-9 items-center gap-2 rounded-md text-sm font-semibold text-primary transition-colors hover:text-primary/80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        >
          <span>Explore {idea.career_title}</span>
          <ArrowUpRight className="size-4" aria-hidden="true" />
        </Link>
      </CardFooter>
    </Card>
  );
}
