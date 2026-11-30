export interface StudentProfile {
  id: string;
  user_id: string;
  full_name: string | null;
  education_level: string | null;
  degree: string | null;
  specialization: string | null;
  institution: string | null;
  graduation_year: number | null;
  current_year_of_study: number | null;
  interests: string[];
  self_reported_skills: string[];
  preferred_career: string | null;
  weekly_learning_hours: number | null;
  target_timeline: string | null;
  onboarding_completed: boolean;
  created_at: string;
  updated_at: string;
}

export interface OnboardingData {
  full_name: string;
  education_level: string;
  degree: string;
  specialization?: string;
  institution: string;
  graduation_year: number;
  current_year_of_study: number;
  interests: string[];
  self_reported_skills: string[];
  preferred_career: string;
  weekly_learning_hours: number;
  target_timeline: string;
}

export interface OnboardingStatus {
  has_profile: boolean;
  onboarding_completed: boolean;
}
