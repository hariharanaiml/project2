import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";

import { ProtectedRoute } from "@/components/auth/ProtectedRoute";
import { PublicOnlyRoute } from "@/components/auth/PublicOnlyRoute";
import { AppLayout } from "@/components/layout/AppLayout";
import { AuthProvider } from "@/context/AuthContext";
import { AssessmentResultsPage } from "@/pages/AssessmentResultsPage";
import { AssessmentsPage } from "@/pages/AssessmentsPage";
import { CareerAssessmentPage } from "@/pages/CareerAssessmentPage";
import { CareerDetailPage } from "@/pages/CareerDetailPage";
import { CareerExplorePage } from "@/pages/CareerExplorePage";
import { CareerMatchesPage } from "@/pages/CareerMatchesPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { LoginPage } from "@/pages/LoginPage";
import { MySkillsPage } from "@/pages/MySkillsPage";
import { OnboardingPage } from "@/pages/OnboardingPage";
import { OverviewPage } from "@/pages/OverviewPage";
import { ProfilePage } from "@/pages/ProfilePage";
import { ProjectsPage } from "@/pages/ProjectsPage";
import { RegisterPage } from "@/pages/RegisterPage";
import { RoadmapDashboardPage } from "@/pages/RoadmapDashboardPage";
import { RoadmapSetupPage } from "@/pages/RoadmapSetupPage";
import { RoadmapTimelinePage } from "@/pages/RoadmapTimelinePage";
import { SkillGapPage } from "@/pages/SkillGapPage";
const SkillPassportPage = lazy(() => import("@/pages/SkillPassportPage"));
const GitHubIntelligencePage = lazy(() => import("@/pages/GitHubIntelligencePage"));
const ProjectMentorPage = lazy(() => import("@/pages/ProjectMentorPage"));
const ReadinessSimulatorPage = lazy(() => import("@/pages/ReadinessSimulatorPage"));
const MockInterviewsPage = lazy(() => import("@/pages/MockInterviewsPage"));
const PortfolioPage = lazy(() => import("@/pages/PortfolioPage"));
const PublicPortfolioPage = lazy(() => import("@/pages/PublicPortfolioPage"));
import { SystemPage } from "@/pages/SystemPage";

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        {/* Standalone Public Academic Broadsheet Landing Page */}
        <Route path="/" element={<OverviewPage />} />

        {/* Standalone Public Evidence Portfolio Viewer */}
        <Route
          path="/p/:shareToken"
          element={
            <Suspense fallback={<div className="p-8 text-sm text-muted-foreground">Loading...</div>}>
              <PublicPortfolioPage />
            </Suspense>
          }
        />

        <Route element={<AppLayout />}>
          {/* Public System Diagnostics */}
          <Route path="/system" element={<SystemPage />} />

          {/* Auth pages (only accessible when not logged in) */}
          <Route
            path="/login"
            element={
              <PublicOnlyRoute>
                <LoginPage />
              </PublicOnlyRoute>
            }
          />
          <Route
            path="/register"
            element={
              <PublicOnlyRoute>
                <RegisterPage />
              </PublicOnlyRoute>
            }
          />

          {/* Protected Onboarding (accessible only when authenticated) */}
          <Route
            path="/onboarding"
            element={
              <ProtectedRoute requireOnboarded={false}>
                <OnboardingPage />
              </ProtectedRoute>
            }
          />

          {/* Protected Application pages (require completed onboarding) */}
          <Route
            path="/dashboard"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <DashboardPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/profile"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <ProfilePage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/careers"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <CareerExplorePage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/careers/:careerId"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <CareerDetailPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/careers/:careerId/assessment"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <CareerAssessmentPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/assessments"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <AssessmentsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/assessments/attempts/:attemptId"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <AssessmentResultsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/skills"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <MySkillsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/skill-passport"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <Suspense fallback={<div className="p-8 text-sm text-muted-foreground">Loading...</div>}>
                  <SkillPassportPage />
                </Suspense>
              </ProtectedRoute>
            }
          />
          <Route
            path="/career-matches"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <CareerMatchesPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/careers/:careerId/skill-gaps"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <SkillGapPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/career-matches/:careerId/skill-gaps"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <SkillGapPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/roadmaps"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <RoadmapDashboardPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/roadmaps/setup"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <RoadmapSetupPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/roadmaps/:roadmapId"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <RoadmapDashboardPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/roadmaps/:roadmapId/timeline"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <RoadmapTimelinePage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/projects"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <ProjectsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/project-mentor"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <Suspense fallback={<div className="p-8 text-sm text-muted-foreground">Loading...</div>}>
                  <ProjectMentorPage />
                </Suspense>
              </ProtectedRoute>
            }
          />
          <Route
            path="/github"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <Suspense fallback={<div className="p-8 text-sm text-muted-foreground">Loading...</div>}>
                  <GitHubIntelligencePage />
                </Suspense>
              </ProtectedRoute>
            }
          />
          <Route
            path="/simulator"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <Suspense fallback={<div className="p-8 text-sm text-muted-foreground">Loading...</div>}>
                  <ReadinessSimulatorPage />
                </Suspense>
              </ProtectedRoute>
            }
          />
          <Route
            path="/interviews"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <Suspense fallback={<div className="p-8 text-sm text-muted-foreground">Loading...</div>}>
                  <MockInterviewsPage />
                </Suspense>
              </ProtectedRoute>
            }
          />
          <Route
            path="/portfolio"
            element={
              <ProtectedRoute requireOnboarded={true}>
                <Suspense fallback={<div className="p-8 text-sm text-muted-foreground">Loading...</div>}>
                  <PortfolioPage />
                </Suspense>
              </ProtectedRoute>
            }
          />

          {/* Catch-all */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </AuthProvider>
  );
}
