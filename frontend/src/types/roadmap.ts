export interface RoadmapResource {
  id: string;
  roadmap_item_id: string;
  title: string;
  resource_type: "documentation" | "course" | "tutorial" | "practice" | "article" | "project_spec";
  url: string | null;
  description: string;
  is_verified: boolean;
  verification_status?: "verified" | "unverified" | "suggested";
}

export interface RoadmapItem {
  id: string;
  roadmap_phase_id: string;
  title: string;
  description: string;
  related_skill_id: string | null;
  related_skill_name: string | null;
  learning_objective: string;
  task_type: "concept" | "practice" | "assessment" | "project";
  estimated_hours: number;
  difficulty: number;
  sequence_number: number;
  due_date: string | null;
  status: "pending" | "in_progress" | "completed" | "skipped";
  completed_at: string | null;
  skipped_reason: string | null;
  resources: RoadmapResource[];
}

export interface RoadmapPhase {
  id: string;
  roadmap_id: string;
  phase_title: string;
  description: string;
  sequence_number: number;
  start_week: number;
  end_week: number;
  status: "pending" | "in_progress" | "completed";
  items: RoadmapItem[];
  total_hours: number;
  completed_hours: number;
  completed_items_count: number;
  total_items_count: number;
}

export interface RoadmapProgressStats {
  total_items: number;
  completed_items: number;
  in_progress_items: number;
  pending_items: number;
  skipped_items: number;
  completion_percentage: number;
  total_estimated_hours: number;
  completed_hours: number;
  remaining_hours: number;
  weekly_workload_hours: number;
  active_phase_index: number;
}

export interface RoadmapAdaptationLog {
  id: string;
  roadmap_id: string;
  reason: string;
  trigger_type: string;
  changes_summary: string;
  affected_skills: string[];
  created_at: string;
}

export interface RoadmapSummary {
  id: string;
  career_role_id: string;
  career_title: string;
  career_category: string;
  title: string;
  status: "draft" | "active" | "completed" | "archived";
  duration_weeks: number;
  weekly_learning_hours: number;
  completion_percentage: number;
  completed_items: number;
  total_items: number;
  created_at: string;
}

export interface RoadmapRevision {
  id: string;
  roadmap_id: string;
  revision_number: number;
  change_reason: string;
  previous_snapshot: Record<string, unknown>;
  updated_snapshot: Record<string, unknown>;
  created_at: string;
}

export interface RoadmapEvent {
  id: string;
  roadmap_id: string;
  roadmap_item_id: string | null;
  event_type: string;
  event_metadata: Record<string, unknown>;
  created_at: string;
}

export interface RoadmapRevisionPage {
  items: RoadmapRevision[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface RoadmapEventPage {
  items: RoadmapEvent[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface RoadmapDetail {
  id: string;
  user_id: string;
  career_role_id: string;
  career_title: string;
  career_category: string;
  title: string;
  description: string;
  duration_weeks: number;
  weekly_learning_hours: number;
  status: "draft" | "active" | "completed" | "archived";
  generation_method: string;
  generation_version?: number;
  ai_metadata?: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
  phases: RoadmapPhase[];
  stats: RoadmapProgressStats;
  latest_adaptation: RoadmapAdaptationLog | null;
  revisions?: RoadmapRevision[];
  recent_events?: RoadmapEvent[];
  revisions_total?: number;
  revisions_limit?: number;
  revisions_has_more?: boolean;
  events_total?: number;
  events_limit?: number;
  events_has_more?: boolean;
}

export interface RoadmapGeneratePayload {
  career_role_id: string;
  weekly_learning_hours?: number;
  target_timeline_weeks?: number;
  idempotency_key?: string;
}

export interface RoadmapItemStatusUpdatePayload {
  status: "pending" | "in_progress" | "completed" | "skipped";
  skipped_reason?: string;
}
