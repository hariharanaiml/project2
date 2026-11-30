import { apiClient } from "@/lib/api";

export type HealthStatus = {
  status: string;
  service: string;
  environment: string;
  database?: string;
};

export function fetchLiveness() {
  return apiClient<HealthStatus>("/health");
}

export function fetchReadiness() {
  return apiClient<HealthStatus>("/api/v1/health/ready");
}
