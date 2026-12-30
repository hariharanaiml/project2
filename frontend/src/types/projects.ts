export interface DefaultMilestoneSpec {
  title: string;
  description: string;
  target_skill_slug: string | null;
  estimated_hours: number;
}

export interface ProjectRecommendationItem {
  template_id: string;
  slug: string;
  title: string;
  description: string;
  difficulty: number;
  difficulty_label: string;
  career_role_id: string;
  career_title: string;
  career_relevance_score: number;
  gap_alignment_score: number;
  required_skills: string[];
  skills_developed: string[];
  target_gap_skills: string[];
  learning_outcomes: string[];
  estimated_hours: number;
  suggested_tech_stack: string[];
  milestones: DefaultMilestoneSpec[];
  why_recommended: string;
  explanation_source: string;
  already_selected: boolean;
}

export interface ProjectRecommendationsResponse {
  career_role_id: string;
  career_title: string;
  experience_level: string;
  recommendations: ProjectRecommendationItem[];
}

export interface ProjectMilestone {
  id: string;
  student_project_id: string;
  sequence_number: number;
  title: string;
  description: string;
  status: "pending" | "in_progress" | "completed" | "skipped";
  target_skill_id: string | null;
  target_skill_name: string | null;
  estimated_hours: number;
  completion_notes: string | null;
  completed_at: string | null;
}

export interface ProjectEvidenceSubmission {
  id: string;
  student_project_id: string;
  user_id: string;
  submission_type: string;
  repository_url: string | null;
  demo_url: string | null;
  summary: string;
  artifacts: string[];
  verification_status: string;
  reviewer_notes: string | null;
  submitted_at: string;
  verified_at: string | null;
}

export interface StudentProjectDetail {
  id: string;
  user_id: string;
  career_role_id: string;
  career_title: string;
  career_category: string;
  project_template_id: string | null;
  title: string;
  description: string;
  difficulty: number;
  status: string;
  progress_pct: number;
  estimated_hours: number;
  tech_stack: string[];
  target_skill_slugs: string[];
  learning_outcomes: string[];
  repository_url: string | null;
  demo_url: string | null;
  started_at: string | null;
  submitted_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  milestones: ProjectMilestone[];
  evidence_submissions: ProjectEvidenceSubmission[];
}

export interface ProjectCreateRequest {
  project_template_id?: string | null;
  career_role_id?: string | null;
  title?: string | null;
  description?: string | null;
  difficulty?: number;
  estimated_hours?: number;
  tech_stack?: string[];
  target_skill_slugs?: string[];
  learning_outcomes?: string[];
  repository_url?: string | null;
  demo_url?: string | null;
  start_immediately?: boolean;
  idempotency_key?: string | null;
}

export interface ProjectStatusUpdateRequest {
  status: "planned" | "active" | "submitted" | "completed" | "archived";
  repository_url?: string | null;
  demo_url?: string | null;
}

export interface ProjectMilestoneUpdateRequest {
  status: "pending" | "in_progress" | "completed" | "skipped";
  completion_notes?: string | null;
}

export interface ProjectEvidenceSubmitRequest {
  submission_type?: "completion" | "milestone" | "repository_snapshot";
  repository_url?: string | null;
  demo_url?: string | null;
  summary: string;
  artifacts?: string[];
  idempotency_key?: string | null;
}

export type MentorTopic =
  | "project_understanding"
  | "requirements"
  | "architecture"
  | "technology_selection"
  | "database_design"
  | "api_design"
  | "implementation_plan"
  | "milestone_breakdown"
  | "testing_strategy"
  | "debugging"
  | "deployment"
  | "project_review";

export interface ProjectMentorRequest {
  topic: MentorTopic;
  question: string;
}

export interface ProjectMentorGuidanceOutput {
  summary: string;
  recommendations: string[];
  architecture_notes: string[];
  implementation_steps: string[];
  testing_checklist: string[];
  warnings: string[];
  next_milestone_focus: string | null;
}

export interface ProjectMentorLog {
  id: string;
  student_project_id: string;
  mentor_topic: string;
  question: string;
  guidance: ProjectMentorGuidanceOutput;
  ai_metadata: Record<string, unknown>;
  created_at: string;
}
