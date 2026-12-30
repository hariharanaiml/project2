export interface MockInterviewCreateRequest {
  career_role_id: string;
  student_project_id?: string | null;
  difficulty?: "foundational" | "standard" | "advanced";
  question_count?: number;
  idempotency_key?: string | null;
}

export interface MockInterviewQuestion {
  id: string;
  sequence_number: number;
  question_type: string;
  target_skill_id: string | null;
  target_skill_name: string | null;
  difficulty: number;
  prompt: string;
  max_score: number;
}

export interface MockInterviewAnswerInput {
  question_id: string;
  answer_text: string;
}

export interface MockInterviewSubmitRequest {
  answers: MockInterviewAnswerInput[];
}

export interface RubricBreakdown {
  technical_correctness: number;
  conceptual_understanding: number;
  problem_solving: number;
  practical_application: number;
  communication_clarity: number;
  project_understanding: number;
}

export interface MockInterviewAnswerEvaluation {
  question_id: string;
  sequence_number: number;
  question_type: string;
  target_skill_name: string | null;
  prompt: string;
  expected_key_points: string[];
  answer_text: string;
  rubric_scores: RubricBreakdown;
  question_score: number;
  feedback: string;
  improvement_suggestions: string[];
  evaluated_at: string;
}

export interface MockInterviewSessionSummary {
  id: string;
  career_role_id: string;
  career_title: string;
  student_project_id: string | null;
  difficulty: string;
  status: string;
  question_count: number;
  overall_score: number | null;
  started_at: string;
  submitted_at: string | null;
  evaluated_at: string | null;
}

export interface MockInterviewSessionDetail {
  id: string;
  user_id: string;
  career_role_id: string;
  career_title: string;
  student_project_id: string | null;
  difficulty: string;
  status: string;
  question_count: number;
  overall_score: number | null;
  rubric_summary: RubricBreakdown | null;
  weak_competencies: string[];
  recommended_learning_tasks: string[];
  overall_feedback: string | null;
  ai_metadata: Record<string, unknown>;
  questions: MockInterviewQuestion[];
  evaluations: MockInterviewAnswerEvaluation[];
  started_at: string;
  submitted_at: string | null;
  evaluated_at: string | null;
}
