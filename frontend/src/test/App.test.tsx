import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import App from "@/App";

describe("CareerOS shell and landing broadsheet", () => {
  it("renders all ten broadsheet sections and interactive previews on /", () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <App />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole("heading", { name: /build skills\. prove readiness\. shape your career\./i }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /adaptive career intelligence/i })).toBeInTheDocument();
    expect(screen.getAllByText(/CareerOS AI/).length).toBeGreaterThan(0);

    // Key sections and guardrails present
    expect(screen.getByText(/Evidence Verification Ledger/i)).toBeInTheDocument();
    expect(screen.getByText(/Transparent Career Readiness Simulator/i)).toBeInTheDocument();
    expect(screen.getByText(/Built for Instructors, Advisors, and Campus Career Centers/i)).toBeInTheDocument();
    expect(
      screen.getByRole("heading", {
        name: /your career journey should be backed by evidence\./i,
      }),
    ).toBeInTheDocument();

    // Interactive Career Intelligence tabs switch roles cleanly
    const dataEngineerTab = screen.getByRole("tab", { name: /04 · Data Infrastructure/i });
    fireEvent.click(dataEngineerTab);
    expect(screen.getByText(/Data Engineer — Competency Comparison/i)).toBeInTheDocument();

    // Interactive Roadmap weekly budget toggle recalculates horizon
    fireEvent.click(screen.getByRole("button", { name: "8 hrs / week" }));
    expect(screen.getByText(/EST\. HORIZON: 6 WEEKS/i)).toBeInTheDocument();

    // Interactive Readiness Simulator updates projected readiness
    const switches = screen.getAllByRole("switch");
    fireEvent.click(switches[1]);
    expect(screen.getByText("78%")).toBeInTheDocument();
  });

  it("renders system navigation", () => {
    render(
      <MemoryRouter initialEntries={["/system"]}>
        <App />
      </MemoryRouter>,
    );

    expect(screen.getByRole("heading", { name: /system status/i })).toBeInTheDocument();
  });
});
