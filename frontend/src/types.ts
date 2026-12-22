export type TaskCategory =
  | 'Academics'
  | 'Personal Growth'
  | 'Technical Skills'
  | 'Health & Fitness'
  | 'Career Development'
  | 'Projects'
  | 'Hobbies & Interests'
  | 'Daily Routine'
  | 'Other';

export const TASK_CATEGORIES: TaskCategory[] = [
  'Academics',
  'Personal Growth',
  'Technical Skills',
  'Health & Fitness',
  'Career Development',
  'Projects',
  'Hobbies & Interests',
  'Daily Routine',
  'Other',
];

export type TaskStatus = 'pending' | 'in_progress' | 'completed' | 'delayed' | 'skipped';

export interface NotificationSettings {
  enabled: boolean;
  lead_minutes: 5 | 10 | 15 | 30 | 60;
  snooze_minutes: number;
  sound: boolean;
  vibration?: boolean;
  require_interaction?: boolean;
  quiet_start: string;
  quiet_end: string;
  urgent_during_quiet: boolean;
  types?: Record<string, boolean>;
  categories: Record<string, boolean>;
}

export type AppTheme =
  | 'light'
  | 'ocean-light'
  | 'sage-light'
  | 'rose-light'
  | 'dark'
  | 'forest-dark'
  | 'sunset-dark'
  | 'amoled';

export interface Profile {
  id: string;
  email?: string;
  full_name: string;
  role: 'student' | 'professional';
  interests: string[];
  hobbies: string[];
  goals: string[];
  timezone: string;
  language: 'en' | 'kn' | 'hi';
  voice_enabled: boolean;
  theme: AppTheme;
  wake_time: string;
  sleep_time: string;
  preferred_start: string;
  preferred_end: string;
  min_session_minutes: number;
  max_session_minutes: number;
  break_minutes: number;
  learning_enabled: boolean;
  learning_reset_at?: string | null;
  notification_settings: NotificationSettings;
  schedule_version: number;
  learning_summary?: {
    enabled: boolean;
    evidence_count: number;
    evidence_window_start: string | null;
    bucket_rates: Record<string, number | null>;
  };
}

export interface AvailabilityWindow {
  id?: string;
  weekday: number;
  start_time: string;
  end_time: string;
  is_available: boolean;
  label: string;
}

export interface FixedCommitment {
  id?: string;
  title: string;
  start_at: string;
  end_at: string;
  recurrence_rule?: string | null;
  is_active: boolean;
}

export interface Task {
  id: string;
  user_id: string;
  name: string;
  description: string;
  category: TaskCategory;
  daily_hours: number;
  estimated_minutes: number;
  remaining_minutes: number;
  start_date: string;
  deadline: string;
  priority: number;
  status: TaskStatus;
  progress_percent: number;
  timer_started_at?: string | null;
  timer_elapsed_seconds?: number;
  created_at: string;
  updated_at: string;
}

export interface ScheduleSession {
  id: string;
  task_id: string | null;
  task_name: string;
  category: string;
  priority: number;
  start_at: string;
  end_at: string;
  local_start: string;
  local_end: string;
  planned_minutes: number;
  actual_minutes?: number | null;
  status: 'planned' | 'in_progress' | 'completed' | 'skipped' | 'cancelled';
  source: 'scheduler' | 'fixed' | 'manual';
  task_status?: TaskStatus;
  progress_percent?: number;
}

export interface ProposalChange {
  task_id: string;
  task_name: string;
  old_start: string | null;
  old_end: string | null;
  new_start: string | null;
  new_end: string | null;
  reason: string;
}

export interface UnallocatedItem {
  task_id: string;
  task_name: string;
  unallocated_minutes: number;
  deadline: string;
  reason: string;
  suggested_next_date: string;
}

export interface ScheduleProposal {
  proposal_id: string;
  status: 'pending' | 'approved' | 'rejected' | 'expired';
  based_on_version: number;
  reason_summary: string;
  trigger_reason: string;
  changes: ProposalChange[];
  proposed_sessions: Array<{
    id: string;
    task_id: string;
    task_name: string;
    start_at: string;
    end_at: string;
    planned_minutes: number;
    reasons: string[];
  }>;
  unchanged_count: number;
  reason_codes: string[];
  unallocated_work: UnallocatedItem[];
  unallocated_minutes: number;
  requires_approval: boolean;
}

export interface DailyScheduleResponse {
  date: string;
  timezone: string;
  schedule_version: number;
  sessions: ScheduleSession[];
  fixed_commitments: Array<{
    id: string;
    title: string;
    local_start: string;
    local_end: string;
    recurrence_rule?: string | null;
    source: string;
  }>;
  overdue_tasks: Task[];
  pending_proposal: ScheduleProposal | null;
}

export interface WeeklyReportResponse {
  week_start: string;
  week_end: string;
  date_range_label: string;
  kpis: {
    tasks_completed: { count: number; percent: number };
    tasks_pending: { count: number; percent: number };
    tasks_delayed: { count: number; percent: number };
    goal_progress: { percent: number; delta_percent: number };
  };
  daily_completion: Array<{
    day: string;
    date: string;
    percent: number;
    completed: number;
    total: number;
  }>;
  task_distribution: {
    total: number;
    completed: number;
    pending: number;
    delayed: number;
  };
  weekly_productivity_trend: Array<{
    label: string;
    week_start: string;
    percent: number;
  }>;
  key_insights: string[];
  top_productive_time_slots: Array<{
    bucket: string;
    label: string;
    completion_rate: number;
    sample_count: number;
  }>;
  learning_evidence: {
    enabled: boolean;
    evidence_count: number;
    evidence_window_start: string | null;
  };
  evaluation_metrics: {
    schedule_adherence: number;
    task_overrun_rate: number;
    task_completion_rate: number;
    session_sample_count: number;
  };
}

export interface RagSource {
  id: string;
  kind: string;
  title: string;
  snippet: string;
  score?: number;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  detected_language: 'en' | 'kn' | 'hi';
  intent?: string | null;
  sources?: RagSource[];
  created_at: string;
}

export interface AppNotification {
  id: string;
  task_id?: string | null;
  type: string;
  title: string;
  body: string;
  scheduled_for: string;
  sent_at?: string | null;
  read_at?: string | null;
  status: 'queued' | 'sent' | 'read' | 'dismissed' | 'failed';
  created_at: string;
}

export type NavTab = 'home' | 'progress' | 'chatbot' | 'tasks' | 'profile';
