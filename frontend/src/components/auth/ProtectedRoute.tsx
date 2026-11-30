import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";
import { Sparkles } from "lucide-react";

interface ProtectedRouteProps {
  children?: ReactNode;
  requireOnboarded?: boolean;
}

export const ProtectedRoute = ({
  children,
  requireOnboarded = true,
}: ProtectedRouteProps) => {
  const { isAuthenticated, isOnboarded, isLoading } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return (
      <div className="flex min-h-[60vh] flex-col items-center justify-center gap-4">
        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-primary/20 text-primary shadow-glow animate-pulse">
          <Sparkles className="h-6 w-6" />
        </div>
        <p className="text-sm text-muted-foreground animate-pulse">Loading CareerOS AI...</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (requireOnboarded && !isOnboarded) {
    return <Navigate to="/onboarding" replace />;
  }

  return children ? <>{children}</> : null;
};
