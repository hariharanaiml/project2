import { useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  Activity,
  Compass,
  Layers,
  LayoutDashboard,
  LogIn,
  LogOut,
  Map,
  Menu,
  Sparkles,
  TrendingUp,
  User as UserIcon,
  UserPlus,
  X,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/context/AuthContext";
import { cn } from "@/lib/utils";

export function AppLayout() {
  const [open, setOpen] = useState(false);
  const { user, profile, isAuthenticated, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const navItems = [
    { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
    ...(isAuthenticated
      ? [
          { to: "/dashboard", label: "Dashboard", icon: Sparkles, end: false },
          { to: "/careers", label: "Careers", icon: Compass, end: false },
          { to: "/career-matches", label: "Matches", icon: TrendingUp, end: false },
          { to: "/skills", label: "Skills", icon: Layers, end: false },
          { to: "/roadmaps", label: "Roadmap", icon: Map, end: false },
          { to: "/profile", label: "Profile", icon: UserIcon, end: false },
        ]
      : [
          { to: "/login", label: "Sign In", icon: LogIn, end: false },
          { to: "/register", label: "Register", icon: UserPlus, end: false },
        ]),
    { to: "/system", label: "System", icon: Activity, end: false },
  ];

  const renderNavLinks = (onNavigate?: () => void) => (
    <nav className="flex flex-col gap-1">
      {navItems.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.end}
          onClick={onNavigate}
          className={({ isActive }) =>
            cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              isActive
                ? "bg-primary/15 text-primary"
                : "text-muted-foreground hover:bg-secondary hover:text-foreground",
            )
          }
        >
          <item.icon className="h-4 w-4" />
          {item.label}
        </NavLink>
      ))}

      <div className="mt-2 flex items-center gap-3 rounded-lg px-3 py-2 text-sm text-muted-foreground/60">
        <Map className="h-4 w-4" />
        AI Roadmaps
        <span className="ml-auto rounded-full border border-white/10 px-2 py-0.5 text-[10px] uppercase tracking-wide">
          Phase 3
        </span>
      </div>
    </nav>
  );

  const studentDisplayName = profile?.full_name || user?.full_name || user?.email || "Student";

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[260px_1fr]">
      {/* Desktop Sidebar */}
      <aside className="hidden border-r border-white/5 bg-navy-900/80 lg:flex lg:flex-col lg:p-5">
        <div className="mb-8 flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary/20 text-primary shadow-glow">
            <Sparkles className="h-5 w-5" />
          </div>
          <div>
            <p className="font-display text-sm font-semibold tracking-tight">CareerOS AI</p>
            <p className="text-xs text-muted-foreground">Adaptive Intelligence</p>
          </div>
        </div>

        {renderNavLinks()}

        <div className="mt-auto space-y-4">
          {isAuthenticated && (
            <div className="rounded-xl border border-white/5 bg-secondary/40 p-3 space-y-2">
              <div className="flex items-center gap-2">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/20 text-primary">
                  <UserIcon className="h-4 w-4" />
                </div>
                <div className="overflow-hidden">
                  <p className="truncate text-xs font-semibold text-foreground">{studentDisplayName}</p>
                  <p className="truncate text-[10px] text-muted-foreground">{user?.email}</p>
                </div>
              </div>
              <Button
                variant="ghost"
                size="sm"
                className="w-full justify-start text-xs text-muted-foreground hover:text-destructive"
                onClick={handleLogout}
              >
                <LogOut className="mr-2 h-3.5 w-3.5" />
                Sign out
              </Button>
            </div>
          )}

          <div className="rounded-xl border border-white/5 bg-secondary/30 p-3">
            <div className="flex items-center justify-between">
              <p className="text-[11px] font-medium text-foreground">Phase 1 Complete</p>
              <Badge variant="success" className="text-[9px] px-1.5 py-0">Verified</Badge>
            </div>
            <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
              Auth, PostgreSQL profiles, and onboarding wizard fully active.
            </p>
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex min-h-screen flex-col">
        {/* Top Header */}
        <header className="sticky top-0 z-20 flex items-center justify-between border-b border-white/5 bg-navy-950/80 px-4 py-3 backdrop-blur-md lg:px-8">
          <div className="flex items-center gap-3">
            <Button
              variant="ghost"
              size="icon"
              className="lg:hidden"
              aria-label="Open navigation"
              onClick={() => setOpen(true)}
            >
              <Menu className="h-5 w-5" />
            </Button>
            <div className="lg:hidden flex items-center gap-2">
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-primary/20 text-primary">
                <Sparkles className="h-4 w-4" />
              </div>
              <p className="font-display text-sm font-semibold">CareerOS AI</p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {isAuthenticated ? (
              <div className="flex items-center gap-2">
                <span className="hidden text-xs text-muted-foreground sm:inline-block">
                  Signed in as <strong className="text-foreground">{studentDisplayName}</strong>
                </span>
                <Button variant="ghost" size="sm" onClick={handleLogout} className="text-xs">
                  <LogOut className="mr-1.5 h-3.5 w-3.5" />
                  Sign out
                </Button>
              </div>
            ) : (
              <div className="flex items-center gap-2">
                <Link
                  to="/login"
                  className="rounded-md px-3 py-1.5 text-xs font-medium text-muted-foreground hover:bg-secondary hover:text-foreground transition-colors"
                >
                  Sign in
                </Link>
                <Link
                  to="/register"
                  className="rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground shadow-glow hover:bg-primary/90 transition-colors"
                >
                  Register
                </Link>
              </div>
            )}
          </div>
        </header>

        {/* Mobile Navigation Drawer */}
        {open && (
          <div className="fixed inset-0 z-30 lg:hidden">
            <button
              className="absolute inset-0 bg-black/60 backdrop-blur-sm"
              aria-label="Close navigation overlay"
              onClick={() => setOpen(false)}
            />
            <aside className="relative flex h-full w-72 flex-col border-r border-white/10 bg-navy-900 p-5 shadow-2xl">
              <div className="mb-6 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Sparkles className="h-5 w-5 text-primary" />
                  <p className="font-display font-semibold">CareerOS AI</p>
                </div>
                <Button variant="ghost" size="icon" aria-label="Close navigation" onClick={() => setOpen(false)}>
                  <X className="h-5 w-5" />
                </Button>
              </div>

              {renderNavLinks(() => setOpen(false))}

              {isAuthenticated && (
                <div className="mt-auto pt-4 border-t border-white/10">
                  <p className="truncate text-xs font-semibold text-foreground">{studentDisplayName}</p>
                  <p className="truncate text-[10px] text-muted-foreground">{user?.email}</p>
                  <Button
                    variant="outline"
                    size="sm"
                    className="mt-3 w-full justify-start text-xs text-destructive hover:bg-destructive/10"
                    onClick={() => {
                      setOpen(false);
                      void handleLogout();
                    }}
                  >
                    <LogOut className="mr-2 h-3.5 w-3.5" />
                    Sign out
                  </Button>
                </div>
              )}
            </aside>
          </div>
        )}

        {/* Page View Body */}
        <main className="flex-1 p-4 lg:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
