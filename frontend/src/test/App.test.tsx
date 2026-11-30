import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import App from "@/App";

describe("CareerOS shell", () => {
  it("renders the overview heading", () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <App />
      </MemoryRouter>,
    );

    expect(screen.getByRole("heading", { name: /make your next career move measurable/i })).toBeInTheDocument();
    expect(screen.getAllByText(/CareerOS AI/).length).toBeGreaterThan(0);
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
