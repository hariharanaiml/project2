import { useCallback, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  Bot,
  ChevronRight,
  CircleHelp,
  ClipboardCheck,
  Compass,
  FileBadge2,
  FolderKanban,
  GitBranch,
  Layers,
  LayoutDashboard,
  LogIn,
  LogOut,
  Map,
  Menu,
  MessagesSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  ShieldCheck,
  Sliders,
  Sparkles,
  X,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { useAuth } from "@/context/AuthContext";
import { cn } from "@/lib/utils";

const availableNavItems = [
  { to: "/careers", label: "Explore Careers", icon: Compass },
  { to: "/skills", label: "Skill Intelligence", icon: Layers },
  { to: "/skill-passport", label: "Skill Passport", icon: ShieldCheck },
  { to: "/assessments", label: "Assessments", icon: ClipboardCheck },
  { to: "/roadmaps", label: "Learning Roadmap", icon: Map },
  { to: "/projects", label: "Projects", icon: FolderKanban },
  { to: "/project-mentor", label: "AI Project Mentor", icon: Bot },
  { to: "/github", label: "GitHub Intelligence", icon: GitBranch },
  { to: "/simulator", label: "Readiness Simulator", icon: Sliders },
  { to: "/interviews", label: "Mock Interviews", icon: MessagesSquare },
  { to: "/portfolio", label: "Evidence Portfolio", icon: FileBadge2 },
];

const upcomingNavItems: Array<{ label: string; icon: typeof Sparkles }> = [];

function initials(name: string) {
  return name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("") || "S";
}

function currentPageLabel(pathname: string) {
  if (pathname === "/" || pathname === "/dashboard") return "Overview";
  if (pathname === "/careers") return "Explore Careers";
  if (pathname.startsWith("/careers/") && pathname.endsWith("/skill-gaps")) return "Skill gap analysis";
  if (pathname.startsWith("/careers/") && pathname.endsWith("/assessment")) return "Assessment";
  if (pathname.startsWith("/careers/")) return "Career details";
  if (pathname === "/career-matches") return "Career matches";
  if (pathname === "/skills") return "Skill intelligence";
  if (pathname === "/skill-passport") return "Skill Passport";
  if (pathname === "/assessments") return "Assessments";
  if (pathname.startsWith("/assessments/attempts/")) return "Assessment results";
  if (pathname === "/roadmaps/setup") return "Create a roadmap";
  if (pathname.endsWith("/timeline")) return "Roadmap timeline";
  if (pathname.startsWith("/roadmaps")) return "Learning roadmap";
  if (pathname === "/projects") return "Projects";
  if (pathname === "/project-mentor") return "AI Project Mentor";
  if (pathname === "/github") return "GitHub Intelligence";
  if (pathname === "/simulator") return "Readiness Simulator";
  if (pathname === "/interviews") return "Mock Interviews";
  if (pathname === "/portfolio") return "Evidence Portfolio";
  if (pathname === "/profile") return "Settings";
  if (pathname === "/system") return "System status";
  if (pathname === "/login") return "Sign in";
  if (pathname === "/register") return "Create account";
  return "CareerOS";
}

interface SidebarProps {
  collapsed: boolean;
  authenticated: boolean;
  name: string;
  email?: string;
  onNavigate?: () => void;
  onLogout: () => void;
}

function SidebarContents({ collapsed, authenticated, name, email, onNavigate, onLogout }: SidebarProps) {
  const overviewPath = authenticated ? "/dashboard" : "/";
  const items = [
    { to: overviewPath, label: "Overview", icon: LayoutDashboard, end: true },
    ...availableNavItems.map((item) => ({ ...item, end: false })),
  ];

  return (
    <>
      <nav aria-label="Main navigation" className="min-h-0 flex-1 overflow-y-auto">
        <p className={cn("mb-2 px-3 text-[11px] font-semibold uppercase tracking-[0.14em] text-muted-foreground", collapsed && "sr-only")}>
          Workspace
        </p>
        <div className="flex flex-col gap-1">
          {items.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              onClick={onNavigate}
              title={collapsed ? label : undefined}
              aria-label={collapsed ? label : undefined}
              className={({ isActive }) => cn(
                "group flex min-h-10 items-center gap-3 rounded-xl px-3 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
                collapsed && "justify-center px-0",
                isActive
                  ? "bg-primary/10 text-primary shadow-sm"
                  : "text-slate-600 hover:bg-secondary hover:text-foreground",
              )}
            >
              <Icon className="size-[18px] shrink-0" aria-hidden="true" />
              <span className={cn("truncate", collapsed && "sr-only")}>{label}</span>
              {!collapsed && <ChevronRight className="ml-auto size-3.5 text-transparent transition-colors group-hover:text-muted-foreground" aria-hidden="true" />}
            </NavLink>
          ))}
        </div>

        {authenticated && upcomingNavItems.length > 0 && (
          <div className="mt-7">
            <p className={cn("mb-2 px-3 text-[11px] font-semibold uppercase tracking-[0.14em] text-muted-foreground", collapsed && "sr-only")}>
              Coming soon
            </p>
            <div className="flex flex-col gap-1">
              {upcomingNavItems.map(({ label, icon: Icon }) => (
                <div
                  key={label}
                  aria-disabled="true"
                  title={`${label} is not available yet`}
                  className={cn("flex min-h-10 cursor-not-allowed items-center gap-3 rounded-xl px-3 text-sm text-muted-foreground/70", collapsed && "justify-center px-0")}
                >
                  <Icon className="size-[18px] shrink-0" aria-hidden="true" />
                  <span className={cn("truncate", collapsed && "sr-only")}>{label}</span>
                  {!collapsed && <span className="ml-auto text-[10px] font-medium">Soon</span>}
                </div>
              ))}
            </div>
          </div>
        )}

        {!authenticated && (
          <div className={cn("mt-6 rounded-2xl border border-border bg-secondary/70 p-4", collapsed && "border-transparent bg-transparent p-0 text-center")}>
            {collapsed ? (
              <Link to="/login" aria-label="Sign in" title="Sign in" onClick={onNavigate} className="inline-flex size-10 items-center justify-center rounded-xl bg-primary text-primary-foreground">
                <LogIn className="size-4" aria-hidden="true" />
              </Link>
            ) : (
              <>
                <p className="text-sm font-semibold text-foreground">Your next chapter starts here.</p>
                <p className="mt-1 text-xs leading-5 text-muted-foreground">Sign in to build a career plan around your skills.</p>
                <Link to="/login" onClick={onNavigate} className="mt-3 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
                  Sign in <ChevronRight className="size-4" aria-hidden="true" />
                </Link>
              </>
            )}
          </div>
        )}
      </nav>

      <div className="mt-6 border-t border-border pt-4">
        {authenticated && (
          <NavLink
            to="/profile"
            onClick={onNavigate}
            title={collapsed ? "Settings" : undefined}
            aria-label={collapsed ? "Settings" : undefined}
            className={({ isActive }) => cn(
              "flex min-h-10 items-center gap-3 rounded-xl px-3 text-sm font-medium transition-colors",
              collapsed && "justify-center px-0",
              isActive ? "bg-secondary text-foreground" : "text-slate-600 hover:bg-secondary hover:text-foreground",
            )}
          >
            <Settings className="size-[18px] shrink-0" aria-hidden="true" />
            <span className={cn(collapsed && "sr-only")}>Settings</span>
          </NavLink>
        )}
        <button
          type="button"
          disabled
          title="Help and support is not configured yet"
          className={cn("mt-1 flex min-h-10 w-full cursor-not-allowed items-center gap-3 rounded-xl px-3 text-left text-sm text-muted-foreground/70", collapsed && "justify-center px-0")}
        >
          <CircleHelp className="size-[18px] shrink-0" aria-hidden="true" />
          <span className={cn(collapsed && "sr-only")}>Help &amp; Support</span>
          {!collapsed && <span className="ml-auto text-[10px]">Soon</span>}
        </button>
        {authenticated ? (
          <div className={cn("mt-4 flex items-center gap-3 rounded-2xl bg-secondary/75 p-3", collapsed && "justify-center bg-transparent px-0")}>
            <div className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-xs font-semibold text-primary" aria-hidden="true">
              {initials(name)}
            </div>
            <div className={cn("min-w-0 flex-1", collapsed && "sr-only")}>
              <p className="truncate text-xs font-semibold text-foreground">{name}</p>
              <p className="truncate text-[10px] text-muted-foreground">{email || "CareerOS member"}</p>
            </div>
            <Button
              variant="ghost"
              size="icon"
              aria-label="Sign out"
              title="Sign out"
              onClick={onLogout}
              className={cn("size-8 shrink-0 text-muted-foreground hover:text-destructive", collapsed && "hidden")}
            >
              <LogOut className="size-4" aria-hidden="true" />
            </Button>
          </div>
        ) : (
          <NavLink
            to="/system"
            onClick={onNavigate}
            title={collapsed ? "System status" : undefined}
            aria-label={collapsed ? "System status" : undefined}
            className={({ isActive }) => cn(
              "mt-2 flex min-h-10 items-center gap-3 rounded-xl px-3 text-sm font-medium transition-colors",
              collapsed && "justify-center px-0",
              isActive ? "bg-secondary text-foreground" : "text-slate-600 hover:bg-secondary hover:text-foreground",
            )}
          >
            <Activity className="size-[18px] shrink-0" aria-hidden="true" />
            <span className={cn(collapsed && "sr-only")}>System status</span>
          </NavLink>
        )}
      </div>
    </>
  );
}

export function AppLayout() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const { user, profile, isAuthenticated, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const mobileDialogRef = useRef<HTMLDivElement>(null);
  const profileMenuRef = useRef<HTMLDetailsElement>(null);
  const studentDisplayName = profile?.full_name || user?.full_name || user?.email || "Student";
  const pageLabel = currentPageLabel(location.pathname);

  const handleLogout = async () => {
    await logout();
    setMobileOpen(false);
    navigate("/login", { replace: true });
  };

  const closeMobileNavigation = useCallback(() => {
    setMobileOpen(false);
    window.requestAnimationFrame(() => menuButtonRef.current?.focus());
  }, []);

  useEffect(() => {
    if (!mobileOpen) return;
    closeButtonRef.current?.focus();
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        closeMobileNavigation();
        return;
      }
      if (event.key !== "Tab") return;

      const focusable = Array.from(
        mobileDialogRef.current?.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])'
        ) ?? []
      );
      if (focusable.length === 0) return;

      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && (document.activeElement === first || !mobileDialogRef.current?.contains(document.activeElement))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (document.activeElement === last || !mobileDialogRef.current?.contains(document.activeElement))) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [mobileOpen, closeMobileNavigation]);

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  return (
    <div className={cn("min-h-screen min-[960px]:grid", collapsed ? "min-[960px]:grid-cols-[5rem_minmax(0,1fr)]" : "min-[960px]:grid-cols-[17rem_minmax(0,1fr)]")}>
      <aside className={cn("sticky top-0 hidden h-screen flex-col border-r border-border bg-white px-4 py-5 min-[960px]:flex", collapsed && "px-3")}>
        <div className={cn("mb-8 flex min-h-12 items-center gap-3", collapsed && "justify-center")}>
          <Link to={isAuthenticated ? "/dashboard" : "/"} aria-label="CareerOS home" className="flex min-w-0 items-center gap-3 rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-glow">
              <Sparkles className="size-5" aria-hidden="true" />
            </span>
            <span className={cn("min-w-0", collapsed && "sr-only")}>
              <span className="block truncate font-display text-sm font-bold tracking-tight text-foreground">CareerOS AI</span>
              <span className="mt-0.5 block text-[10px] text-muted-foreground">Your Career, Intelligently Planned.</span>
            </span>
          </Link>
          <Button
            variant="ghost"
            size="icon"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => setCollapsed((value) => !value)}
            className={cn("ml-auto size-8 shrink-0 text-muted-foreground", collapsed && "absolute -right-3 top-8 rounded-full border border-border bg-white shadow-sm")}
          >
            {collapsed ? <PanelLeftOpen className="size-4" aria-hidden="true" /> : <PanelLeftClose className="size-4" aria-hidden="true" />}
          </Button>
        </div>
        <SidebarContents collapsed={collapsed} authenticated={isAuthenticated} name={studentDisplayName} email={user?.email} onLogout={() => void handleLogout()} />
      </aside>

      <div className="flex min-h-screen min-w-0 flex-col">
        <header className="sticky top-0 z-20 flex min-h-[68px] items-center justify-between gap-3 border-b border-border bg-white/90 px-4 backdrop-blur-xl sm:px-6 min-[960px]:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <Button ref={menuButtonRef} variant="ghost" size="icon" className="shrink-0 min-[960px]:hidden" aria-label="Open navigation" aria-expanded={mobileOpen} aria-controls="mobile-navigation" onClick={() => setMobileOpen(true)}>
              <Menu className="size-5" aria-hidden="true" />
            </Button>
            <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-2 text-sm">
              <Link to={isAuthenticated ? "/dashboard" : "/"} className="hidden shrink-0 font-medium text-muted-foreground hover:text-foreground sm:inline">
                Workspace
              </Link>
              <ChevronRight className="hidden size-3.5 shrink-0 text-muted-foreground sm:block" aria-hidden="true" />
              <span aria-current="page" className="truncate font-semibold text-foreground">{pageLabel}</span>
            </nav>
          </div>

          {isAuthenticated ? (
            <details
              ref={profileMenuRef}
              className="group relative shrink-0"
              onBlur={(event) => {
                const nextTarget = event.relatedTarget;
                if (!(nextTarget instanceof Node) || !event.currentTarget.contains(nextTarget)) {
                  event.currentTarget.removeAttribute("open");
                }
              }}
            >
              <summary aria-controls="account-actions" aria-label={`Open account menu for ${studentDisplayName}`} className="flex min-h-10 cursor-pointer list-none items-center gap-2 rounded-full p-1 pr-2 transition-colors hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
                <span className="flex size-8 items-center justify-center rounded-full bg-primary/10 text-[11px] font-semibold text-primary" aria-hidden="true">{initials(studentDisplayName)}</span>
                <span className="hidden max-w-32 truncate text-xs font-medium text-foreground sm:block">{studentDisplayName}</span>
                <ChevronRight className="hidden size-3.5 text-muted-foreground transition-transform group-open:rotate-90 sm:block" aria-hidden="true" />
              </summary>
              <div id="account-actions" className="absolute right-0 top-full z-30 mt-2 w-56 rounded-2xl border border-border bg-white p-2 shadow-xl">
                <p className="truncate px-3 py-2 text-xs font-semibold text-muted-foreground">{studentDisplayName}</p>
                <Link to="/profile" onClick={() => profileMenuRef.current?.removeAttribute("open")} className="flex min-h-10 items-center gap-2 rounded-xl px-3 text-sm font-medium text-foreground transition-colors hover:bg-secondary">
                  <Settings className="size-4 text-muted-foreground" aria-hidden="true" /> Settings
                </Link>
                <button type="button" onClick={() => void handleLogout()} className="flex min-h-10 w-full items-center gap-2 rounded-xl px-3 text-left text-sm font-medium text-destructive transition-colors hover:bg-destructive/5">
                  <LogOut className="size-4" aria-hidden="true" /> Sign out
                </button>
              </div>
            </details>
          ) : (
            <div className="flex shrink-0 items-center gap-2">
              <Link to="/login" className="rounded-lg px-3 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground">Sign in</Link>
              <Link to="/register" className="rounded-lg bg-primary px-3 py-2 text-sm font-medium text-primary-foreground shadow-glow transition-colors hover:bg-primary/90">Create account</Link>
            </div>
          )}
        </header>

        <main className="mx-auto w-full max-w-[1480px] flex-1 p-4 sm:p-6 xl:p-8">
          <Outlet />
        </main>
      </div>

      {mobileOpen && (
        <div ref={mobileDialogRef} id="mobile-navigation" role="dialog" aria-modal="true" aria-label="Main navigation" className="fixed inset-0 z-40 min-[960px]:hidden">
          <button className="absolute inset-0 bg-slate-950/30 backdrop-blur-[2px]" aria-label="Close navigation overlay" onClick={closeMobileNavigation} />
          <aside className="relative flex h-full w-[min(19rem,88vw)] flex-col border-r border-border bg-white p-5 shadow-2xl">
            <div className="mb-7 flex items-center justify-between gap-3">
              <Link to={isAuthenticated ? "/dashboard" : "/"} onClick={closeMobileNavigation} className="flex min-w-0 items-center gap-3">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-primary text-primary-foreground"><Sparkles className="size-5" aria-hidden="true" /></span>
                <span className="min-w-0"><span className="block font-display text-sm font-bold text-foreground">CareerOS AI</span><span className="mt-0.5 block truncate text-[10px] text-muted-foreground">Your Career, Intelligently Planned.</span></span>
              </Link>
              <Button ref={closeButtonRef} variant="ghost" size="icon" aria-label="Close navigation" onClick={closeMobileNavigation}>
                <X className="size-5" aria-hidden="true" />
              </Button>
            </div>
            <SidebarContents collapsed={false} authenticated={isAuthenticated} name={studentDisplayName} email={user?.email} onNavigate={closeMobileNavigation} onLogout={() => void handleLogout()} />
          </aside>
        </div>
      )}
    </div>
  );
}
