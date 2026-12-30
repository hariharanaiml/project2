import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Menu, X } from "lucide-react";

import { useAuth } from "@/context/AuthContext";

const NAV_LINKS = [
  { href: "#career-intelligence", label: "Intelligence" },
  { href: "#skill-passport", label: "Skill Passport" },
  { href: "#learning-roadmap", label: "Roadmap" },
  { href: "#readiness-simulator", label: "Simulator" },
  { href: "#institutions", label: "Institutions" },
];

export function LandingNavbar() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const { isAuthenticated } = useAuth();

  useEffect(() => {
    if (!mobileOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMobileOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileOpen]);

  return (
    <header className="sticky top-0 z-30 border-b-2 border-[#111418] bg-[#F7F4EC]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-2 focus:z-50 focus:border-2 focus:border-[#111418] focus:bg-[#FFFFFF] focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-[#111418]"
      >
        Skip to main content
      </a>

      <div className="mx-auto flex max-w-[1280px] items-center justify-between gap-4 px-4 py-3 sm:px-6 lg:px-10">
        {/* Geometric Registrar Mark — zero sparkles, zero glow */}
        <Link
          to="/"
          className="inline-flex min-h-[44px] items-center gap-3 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F4C81]"
        >
          <span
            aria-hidden="true"
            className="grid h-9 w-9 grid-cols-2 grid-rows-2 border-2 border-[#111418] bg-[#FFFFFF]"
          >
            <span className="bg-[#0F4C81]" />
            <span className="border-l border-[#111418] bg-[#F7F4EC]" />
            <span className="border-t border-[#111418] bg-[#EFECE3]" />
            <span className="border-l border-t border-[#111418] bg-[#B91C1C]" />
          </span>
          <span>
            <span className="block font-editorial text-lg font-bold leading-none tracking-tight text-[#111418]">
              CareerOS AI
            </span>
            <span className="mt-0.5 block font-mono text-xs font-medium text-[#2B323C]">
              CAREER EVIDENCE FOLIO
            </span>
          </span>
        </Link>

        {/* Desktop Anchor Navigation */}
        <nav aria-label="Primary sections" className="hidden items-center gap-1 lg:flex">
          {NAV_LINKS.map((item) => (
            <a
              key={item.href}
              href={item.href}
              className="inline-flex min-h-[44px] items-center px-3 text-sm font-medium text-[#111418] underline-offset-4 hover:text-[#0F4C81] hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F4C81]"
            >
              {item.label}
            </a>
          ))}
        </nav>

        {/* Primary Auth / Workspace Actions */}
        <div className="hidden items-center gap-3 md:flex">
          {isAuthenticated ? (
            <Link
              to="/dashboard"
              className="inline-flex min-h-[44px] items-center gap-2 border-2 border-[#111418] bg-[#0F4C81] px-4 py-2 text-sm font-semibold text-[#FFFFFF] transition-colors hover:bg-[#0A365C] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F4C81]"
            >
              Open Workspace
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
          ) : (
            <>
              <Link
                to="/login"
                className="inline-flex min-h-[44px] items-center border border-[#111418] bg-[#FFFFFF] px-4 py-2 text-sm font-semibold text-[#111418] transition-colors hover:bg-[#EFECE3] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F4C81]"
              >
                Sign in
              </Link>
              <Link
                to="/register"
                className="inline-flex min-h-[44px] items-center gap-2 border-2 border-[#111418] bg-[#0F4C81] px-4 py-2 text-sm font-semibold text-[#FFFFFF] transition-colors hover:bg-[#0A365C] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F4C81]"
              >
                Start Your Career Journey
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            </>
          )}
        </div>

        {/* Mobile Drawer Trigger */}
        <button
          type="button"
          className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center border border-[#111418] bg-[#FFFFFF] text-[#111418] lg:hidden focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F4C81]"
          aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
          aria-expanded={mobileOpen}
          aria-controls="landing-mobile-nav"
          onClick={() => setMobileOpen((prev) => !prev)}
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      {/* Responsive Mobile Menu */}
      {mobileOpen && (
        <div
          id="landing-mobile-nav"
          role="dialog"
          aria-modal="true"
          aria-label="Site navigation"
          className="border-t-2 border-[#111418] bg-[#EFECE3] px-4 py-4 lg:hidden"
        >
          <nav className="flex flex-col divide-y divide-[#C7BFB0]" aria-label="Mobile sections">
            {NAV_LINKS.map((item) => (
              <a
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className="flex min-h-[44px] items-center justify-between py-2 text-sm font-semibold text-[#111418] hover:text-[#0F4C81]"
              >
                <span>{item.label}</span>
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </a>
            ))}
          </nav>

          <div className="mt-4 flex flex-col gap-2 border-t border-[#111418] pt-4 sm:flex-row">
            {isAuthenticated ? (
              <Link
                to="/dashboard"
                onClick={() => setMobileOpen(false)}
                className="inline-flex min-h-[44px] flex-1 items-center justify-center gap-2 border-2 border-[#111418] bg-[#0F4C81] px-4 py-2 text-sm font-semibold text-[#FFFFFF]"
              >
                Open Workspace
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            ) : (
              <>
                <Link
                  to="/login"
                  onClick={() => setMobileOpen(false)}
                  className="inline-flex min-h-[44px] flex-1 items-center justify-center border border-[#111418] bg-[#FFFFFF] px-4 py-2 text-sm font-semibold text-[#111418]"
                >
                  Sign in
                </Link>
                <Link
                  to="/register"
                  onClick={() => setMobileOpen(false)}
                  className="inline-flex min-h-[44px] flex-1 items-center justify-center gap-2 border-2 border-[#111418] bg-[#0F4C81] px-4 py-2 text-sm font-semibold text-[#FFFFFF]"
                >
                  Start Your Career Journey
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </Link>
              </>
            )}
          </div>
        </div>
      )}
    </header>
  );
}
