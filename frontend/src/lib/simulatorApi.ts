import { apiClient } from "@/lib/api";
import type {
  ReadinessSimulationRequest,
  ReadinessSimulationResponse,
  SavedSimulationScenario,
  ScenarioCompareRequest,
  ScenarioCompareResponse,
} from "@/types/simulator";

export function runReadinessSimulation(
  payload: ReadinessSimulationRequest,
): Promise<ReadinessSimulationResponse> {
  return apiClient<ReadinessSimulationResponse>("/api/v1/simulator/readiness", {
    method: "POST",
    body: payload,
  });
}

export function compareReadinessScenarios(
  payload: ScenarioCompareRequest,
): Promise<ScenarioCompareResponse> {
  return apiClient<ScenarioCompareResponse>("/api/v1/simulator/compare", {
    method: "POST",
    body: payload,
  });
}

export function fetchSavedScenarios(): Promise<SavedSimulationScenario[]> {
  return apiClient<SavedSimulationScenario[]>("/api/v1/simulator/scenarios");
}

export function deleteSavedScenario(scenarioId: string): Promise<void> {
  return apiClient<void>(`/api/v1/simulator/scenarios/${scenarioId}`, {
    method: "DELETE",
  });
}
