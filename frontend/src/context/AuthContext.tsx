import { createContext, useContext, useEffect, useState, useCallback, type ReactNode } from "react";
import { apiClient, getStoredToken, setStoredToken } from "@/lib/api";
import type { LoginCredentials, RegisterData, TokenResponse, User } from "@/types/auth";
import type { OnboardingData, StudentProfile } from "@/types/student";

interface AuthContextType {
  user: User | null;
  profile: StudentProfile | null;
  token: string | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  isOnboarded: boolean;
  login: (credentials: LoginCredentials) => Promise<void>;
  register: (data: RegisterData) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  refreshProfile: () => Promise<void>;
  completeOnboarding: (data: OnboardingData) => Promise<StudentProfile>;
  updateProfile: (data: Partial<StudentProfile>) => Promise<StudentProfile>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider = ({ children }: { children: ReactNode }) => {
  const [token, setTokenState] = useState<string | null>(getStoredToken());
  const [user, setUser] = useState<User | null>(null);
  const [profile, setProfile] = useState<StudentProfile | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);

  const setAuthToken = (newToken: string | null) => {
    setStoredToken(newToken);
    setTokenState(newToken);
  };

  const fetchProfile = useCallback(async (authToken: string): Promise<StudentProfile | null> => {
    try {
      return await apiClient<StudentProfile>("/api/v1/students/me", { token: authToken });
    } catch {
      return null;
    }
  }, []);

  const initAuth = useCallback(async () => {
    const stored = getStoredToken();
    if (!stored) {
      setUser(null);
      setProfile(null);
      setIsLoading(false);
      return;
    }

    try {
      const userData = await apiClient<User>("/api/v1/auth/me", { token: stored });
      setUser(userData);
      const profileData = await fetchProfile(stored);
      setProfile(profileData);
    } catch {
      // Invalid or expired token
      setAuthToken(null);
      setUser(null);
      setProfile(null);
    } finally {
      setIsLoading(false);
    }
  }, [fetchProfile]);

  useEffect(() => {
    void initAuth();
  }, [initAuth]);

  const login = async (credentials: LoginCredentials) => {
    const res = await apiClient<TokenResponse>("/api/v1/auth/login", {
      method: "POST",
      body: credentials,
    });
    setAuthToken(res.access_token);
    if (res.user) {
      setUser(res.user);
    } else {
      const u = await apiClient<User>("/api/v1/auth/me", { token: res.access_token });
      setUser(u);
    }
    const prof = await fetchProfile(res.access_token);
    setProfile(prof);
  };

  const register = async (data: RegisterData) => {
    await apiClient<User>("/api/v1/auth/register", {
      method: "POST",
      body: data,
    });
    // Auto-login after registration
    await login({ email: data.email, password: data.password });
  };

  const logout = async () => {
    try {
      await apiClient("/api/v1/auth/logout", { method: "POST" });
    } catch {
      // ignore network errors on logout
    } finally {
      setAuthToken(null);
      setUser(null);
      setProfile(null);
    }
  };

  const refreshUser = async () => {
    if (!token) return;
    const userData = await apiClient<User>("/api/v1/auth/me");
    setUser(userData);
  };

  const refreshProfile = async () => {
    if (!token) return;
    const prof = await fetchProfile(token);
    setProfile(prof);
  };

  const completeOnboarding = async (data: OnboardingData): Promise<StudentProfile> => {
    const res = await apiClient<StudentProfile>("/api/v1/students/me/complete-onboarding", {
      method: "POST",
      body: data,
    });
    setProfile(res);
    setUser((prev) => (prev ? { ...prev, onboarding_completed: true, full_name: res.full_name } : null));
    return res;
  };

  const updateProfile = async (data: Partial<StudentProfile>): Promise<StudentProfile> => {
    const res = await apiClient<StudentProfile>("/api/v1/students/me", {
      method: "PUT",
      body: data,
    });
    setProfile(res);
    if (res.full_name) {
      setUser((prev) => (prev ? { ...prev, full_name: res.full_name } : null));
    }
    return res;
  };

  const isAuthenticated = !!token && !!user;
  const isOnboarded = !!profile?.onboarding_completed || !!user?.onboarding_completed;

  return (
    <AuthContext.Provider
      value={{
        user,
        profile,
        token,
        isLoading,
        isAuthenticated,
        isOnboarded,
        login,
        register,
        logout,
        refreshUser,
        refreshProfile,
        completeOnboarding,
        updateProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = (): AuthContextType => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
};

export const useOptionalAuth = (): AuthContextType | undefined => {
  return useContext(AuthContext);
};
