import { Search } from "lucide-react";

import { Input } from "@/components/ui/input";

interface ProjectIdeaFiltersProps {
  categories: string[];
  selectedCategory: string;
  searchTerm: string;
  resultLabel: string;
  onCategoryChange: (category: string) => void;
  onSearchChange: (searchTerm: string) => void;
}

export function ProjectIdeaFilters({
  categories,
  selectedCategory,
  searchTerm,
  resultLabel,
  onCategoryChange,
  onSearchChange,
}: ProjectIdeaFiltersProps) {
  return (
    <section aria-label="Project idea filters" className="flex flex-col gap-4 rounded-2xl border border-border bg-card p-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="grid min-w-0 flex-1 gap-4 sm:grid-cols-[minmax(0,1fr)_240px]">
        <div className="relative min-w-0">
          <label htmlFor="project-search" className="sr-only">Search project ideas</label>
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input
            id="project-search"
            type="search"
            value={searchTerm}
            onChange={(event) => onSearchChange(event.target.value)}
            placeholder="Search briefs, roles, or skills"
            className="pl-9"
          />
        </div>

        <div className="flex flex-col gap-1.5">
          <label htmlFor="project-category" className="text-xs font-medium text-muted-foreground">Career category</label>
          <select
            id="project-category"
            value={selectedCategory}
            onChange={(event) => onCategoryChange(event.target.value)}
            className="h-10 w-full rounded-lg border border-input bg-background px-3 text-sm text-foreground shadow-sm outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring"
          >
            {categories.map((category) => (
              <option key={category} value={category}>
                {category === "All" ? "All categories" : category}
              </option>
            ))}
          </select>
        </div>
      </div>

      <p aria-live="polite" className="shrink-0 text-xs text-muted-foreground">{resultLabel}</p>
    </section>
  );
}
