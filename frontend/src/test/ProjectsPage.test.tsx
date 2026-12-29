import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ProjectsPage } from "@/pages/ProjectsPage";
import type { CareerProjectIdea } from "@/types/phase2";

const { useSWRMock } = vi.hoisted(() => ({ useSWRMock: vi.fn() }));

vi.mock("swr", () => ({ default: useSWRMock }));

const projectIdeas: CareerProjectIdea[] = [
  {
    title: "Analytics Storyboard",
    description: "Build an interactive report that explains trends in a public dataset.",
    skills: ["SQL", "Tableau"],
    career_id: "career-data-1",
    career_slug: "data-analyst",
    career_title: "Data Analyst",
    career_category: "Data & Analytics",
  },
  {
    title: "Accessible Job Board",
    description: "Create a full-stack role directory with accessible search and filtering.",
    skills: ["React", "PostgreSQL"],
    career_id: "career-web-1",
    career_slug: "full-stack-developer",
    career_title: "Full Stack Developer",
    career_category: "Software Engineering",
  },
];

function renderProjectsPage() {
  return render(
    <MemoryRouter>
      <ProjectsPage />
    </MemoryRouter>,
  );
}

describe("ProjectsPage", () => {
  beforeEach(() => {
    useSWRMock.mockReturnValue({
      data: projectIdeas,
      error: undefined,
      isLoading: false,
      mutate: vi.fn(),
    });
  });

  it("shows real project briefs with links to their career details", () => {
    renderProjectsPage();

    expect(screen.getByText("Analytics Storyboard")).toBeInTheDocument();
    expect(screen.getByText("Accessible Job Board")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Explore Data Analyst career details" })).toHaveAttribute(
      "href",
      "/careers/career-data-1",
    );
  });

  it("filters project briefs by category and searchable skills", () => {
    renderProjectsPage();

    fireEvent.change(screen.getByLabelText("Career category"), {
      target: { value: "Data & Analytics" },
    });
    expect(screen.getByText("Analytics Storyboard")).toBeInTheDocument();
    expect(screen.queryByText("Accessible Job Board")).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Search project ideas"), {
      target: { value: "tableau" },
    });
    expect(screen.getByText("Analytics Storyboard")).toBeInTheDocument();
  });
});
