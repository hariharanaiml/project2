export interface ExampleProject {
  title: string;
  description: string;
  skills: string[];
}

export interface CareerProjectIdea extends ExampleProject {
  career_id: string;
  career_slug: string;
  career_title: string;
  career_category: string;
}

export interface RoleSkill {
  skill_id: string;
  skill_slug: string;
  skill_name: string;
  skill_category: string;
  required_proficiency: number;
  required_proficiency_label: string;
  importance_weight: number;
  importance_label: string;
}

export interface CareerRoleSummary {
  id: string;
  slug: string;
  title: string;
  category: string;
  description: string;
  typical_tools: string[];
  top_skills: RoleSkill[];
  has_assessment: boolean;
}

export interface CareerRoleDetail {
  id: string;
  slug: string;
  title: string;
  category: string;
  description: string;
  responsibilities: string[];
  recommended_beginner_knowledge: string[];
  typical_tools: string[];
  example_projects: ExampleProject[];
  required_skills: RoleSkill[];
  assessment_id: string | null;
  question_count: number;
}

export interface SkillPublic {
  id: string;
  slug: string;
  name: string;
  category: string;
  description: string;
}

export interface StudentSkill {
  skill_id: string;
  skill_slug: string;
  skill_name: string;
  skill_category: string;
  proficiency_level: number | null;
  proficiency_label: string;
  evidence_source: "assessment" | "self_reported" | "mixed" | "project" | "unknown";
  is_verified: boolean;
  assessment_score_pct: number | null;
  last_assessed_at: string | null;
}

export interface AssessmentQuestionPublic {
  id: string;
  skill_id: string;
  skill_name: string;
  prompt: string;
  options: string[];
  difficulty: number;
  order_index: number;
}

export interface AssessmentPublic {
  id: string;
  career_role_id: string;
  career_title: string;
  title: string;
  description: string;
  estimated_minutes: number;
  question_count: number;
  questions: AssessmentQuestionPublic[];
}

export interface AttemptCreateResponse {
  attempt_id: string;
  assessment_id: string;
  career_role_id: string;
  career_title: string;
  status: string;
  total_questions: number;
  started_at: string;
}

export interface AnswerSubmissionItem {
  question_id: string;
  selected_option_index: number;
}

export interface AssessmentAnswerResult {
  question_id: string;
  skill_id: string;
  skill_name: string;
  prompt: string;
  options: string[];
  selected_option_index: number;
  correct_option_index: number;
  is_correct: boolean;
  difficulty: number;
  explanation: string;
}

export interface SkillAssessmentBreakdown {
  skill_id: string;
  skill_name: string;
  correct_count: number;
  total_count: number;
  accuracy_pct: number;
  calculated_proficiency: number;
  proficiency_label: string;
}

export interface AssessmentSummaryInsights {
  summary: string;
  strongest_areas: string[];
  weakest_areas: string[];
  recommended_next_step: string;
  source: "llm" | "deterministic_fallback";
}

export interface AssessmentAttemptResult {
  attempt_id: string;
  assessment_id: string;
  career_role_id: string;
  career_title: string;
  status: string;
  score_percentage: number | null;
  correct_count: number | null;
  total_questions: number;
  started_at: string;
  submitted_at: string | null;
  skill_breakdown: SkillAssessmentBreakdown[];
  answers: AssessmentAnswerResult[];
  insights: AssessmentSummaryInsights | null;
}

export interface AssessmentAttemptSummary {
  attempt_id: string;
  assessment_id: string;
  career_role_id: string;
  career_title: string;
  status: string;
  score_percentage: number | null;
  correct_count: number | null;
  total_questions: number;
  started_at: string;
  submitted_at: string | null;
}

export interface ScoreBreakdown {
  skill_alignment_score: number;
  interest_alignment_score: number;
  preferred_career_bonus: number;
  skill_weight: number;
  interest_weight: number;
  preferred_career_weight: number;
}

export interface CareerMatchItem {
  career_role_id: string;
  slug: string;
  title: string;
  category: string;
  match_score: number;
  evidence_coverage_pct: number;
  confidence_level: "low" | "moderate" | "high";
  matching_skills: string[];
  missing_or_weak_skills: string[];
  unknown_skills: string[];
  score_breakdown: ScoreBreakdown;
  explanation: string;
  ai_insight: string | null;
  insight_source: string;
}

export interface CareerMatchesResponse {
  disclaimer: string;
  matches: CareerMatchItem[];
}

export interface SkillGapItem {
  skill_id: string;
  skill_slug: string;
  skill_name: string;
  skill_category: string;
  required_proficiency: number;
  required_proficiency_label: string;
  current_proficiency: number | null;
  current_proficiency_label: string;
  gap: number;
  importance_weight: number;
  importance_label: string;
  evidence_source: "assessment" | "self_reported" | "mixed" | "project" | "unknown";
  is_verified: boolean;
  status: "met" | "needs_improvement" | "unknown";
  priority_score: number;
}

export interface CareerGapInsight {
  summary: string;
  strongest_areas: string[];
  priority_focus_areas: string[];
  beginner_explanation: string;
  source: "llm" | "deterministic_fallback";
}

export interface StudentProjectSummary {
  id: string;
  career_role_id: string;
  career_title: string;
  project_template_id: string | null;
  title: string;
  description: string;
  difficulty: number;
  status: string;
  progress_pct: number;
  estimated_hours: number;
  tech_stack: string[];
  repository_url: string | null;
  demo_url: string | null;
  milestone_count: number;
  completed_milestone_count: number;
  created_at: string;
  updated_at: string;
}

export interface SkillGapAnalysisResponse {
  career_role_id: string;
  career_title: string;
  career_category: string;
  overall_gap_score: number;
  readiness_alignment_pct: number;
  evidence_coverage_pct: number;
  skills: SkillGapItem[];
  priority_skills: SkillGapItem[];
  insights: CareerGapInsight;
}
