export interface SimulatedSkillInput {
  skill_id?: string | null;
  skill_slug?: string | null;
  target_proficiency: number;
  simulated_evidence_source?: "assessment" | "project";
}

export interface ReadinessSimulationRequest {
  career_role_id: string;
  scenario_title?: string;
  skill_adjustments: SimulatedSkillInput[];
  simulated_project_template_ids?: string[];
  save_scenario?: boolean;
}

export interface SimulatedSkillDelta {
  skill_id: string;
  skill_slug: string;
  skill_name: string;
  importance_weight: number;
  required_proficiency: number;
  current_proficiency: number | null;
  simulated_proficiency: number | null;
  proficiency_delta: number;
  readiness_contribution_pct: number;
  evidence_before: string;
  evidence_after: string;
  confidence_before: number;
  confidence_after: number;
  status_before: string;
  status_after: string;
}

export interface ReadinessSimulationResponse {
  scenario_id: string | null;
  scenario_title: string;
  career_role_id: string;
  career_title: string;
  disclaimer: string;
  mutates_real_evidence: boolean;
  current_readiness_pct: number;
  projected_readiness_pct: number;
  readiness_delta_pct: number;
  current_gap_score: number;
  projected_gap_score: number;
  current_evidence_coverage_pct: number;
  projected_evidence_coverage_pct: number;
  current_match_score: number;
  projected_match_score: number;
  skill_changes: SimulatedSkillDelta[];
  remaining_gaps: string[];
  assumptions: string[];
  calculation_explanation: string;
}

export interface ScenarioCompareRequest {
  career_role_id: string;
  scenarios: ReadinessSimulationRequest[];
}

export interface ScenarioCompareResponse {
  career_role_id: string;
  career_title: string;
  disclaimer: string;
  results: ReadinessSimulationResponse[];
}

export interface SavedSimulationScenario {
  id: string;
  career_role_id: string;
  title: string;
  baseline_readiness_pct: number;
  projected_readiness_pct: number;
  assumptions: Record<string, unknown>;
  result_payload: Record<string, unknown>;
  created_at: string;
}
