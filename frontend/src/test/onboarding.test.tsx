import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi, beforeEach } from "vitest";

import { OnboardingPage } from "@/pages/OnboardingPage";
import { AuthProvider } from "@/context/AuthContext";

describe("Onboarding Wizard", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders Step 1 with personal and educational fields", () => {
    render(
      <MemoryRouter initialEntries={["/onboarding"]}>
        <AuthProvider>
          <OnboardingPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(screen.getByRole("heading", { name: /student profile & baseline intelligence/i })).toBeInTheDocument();
    expect(screen.getByText(/step 1 of 6/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/full name/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/college \/ institution/i)).toBeInTheDocument();
  });

  it("validates required fields before proceeding to Step 2", async () => {
    render(
      <MemoryRouter initialEntries={["/onboarding"]}>
        <AuthProvider>
          <OnboardingPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    // Clear required fields
    fireEvent.change(screen.getByLabelText(/full name/i), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: /continue/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/please provide your full name/i);
    });
  });

  it("navigates from Step 1 to Step 2 when valid data is provided", async () => {
    render(
      <MemoryRouter initialEntries={["/onboarding"]}>
        <AuthProvider>
          <OnboardingPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    fireEvent.change(screen.getByLabelText(/full name/i), { target: { value: "Alex Chen" } });
    fireEvent.change(screen.getByLabelText(/college \/ institution/i), { target: { value: "State University" } });
    fireEvent.change(screen.getByLabelText(/degree program/i), { target: { value: "B.S. in Computer Science" } });

    fireEvent.click(screen.getByRole("button", { name: /continue/i }));

    await waitFor(() => {
      expect(screen.getByText(/step 2 of 6/i)).toBeInTheDocument();
      expect(screen.getByRole("heading", { name: /academic timeline/i })).toBeInTheDocument();
    });
  });

  it("supports Back button navigation", async () => {
    render(
      <MemoryRouter initialEntries={["/onboarding"]}>
        <AuthProvider>
          <OnboardingPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    // Fill Step 1
    fireEvent.change(screen.getByLabelText(/full name/i), { target: { value: "Alex Chen" } });
    fireEvent.change(screen.getByLabelText(/college \/ institution/i), { target: { value: "State University" } });
    fireEvent.click(screen.getByRole("button", { name: /continue/i }));

    await waitFor(() => {
      expect(screen.getByText(/step 2 of 6/i)).toBeInTheDocument();
    });

    // Click Back
    fireEvent.click(screen.getByRole("button", { name: /back/i }));

    await waitFor(() => {
      expect(screen.getByText(/step 1 of 6/i)).toBeInTheDocument();
    });
  });
});
