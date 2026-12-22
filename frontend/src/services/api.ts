import {
  cacheUserRead,
  enqueueMutation,
  getOfflineQueue,
  readCachedUserRead,
  removeQueuedMutation,
} from '../pwa/offlineQueue';
import { getFreshFirebaseIdToken, isFirebaseConfigured } from '../firebase/firebase';
import type {
  AppNotification,
  AvailabilityWindow,
  ChatMessage,
  DailyScheduleResponse,
  FixedCommitment,
  Profile,
  ScheduleProposal,
  Task,
  WeeklyReportResponse,
} from '../types';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api/v1';

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function getToken(): string | null {
  return localStorage.getItem('al_access_token');
}

function getStoredUserId(): string | null {
  return localStorage.getItem('al_user_id');
}

async function rawRequest<T>(
  path: string,
  options: RequestInit & { cacheKey?: string; allowOfflineCache?: boolean } = {}
): Promise<T> {
  let token = getToken();
  if (isFirebaseConfigured && token) {
    const fresh = await getFreshFirebaseIdToken();
    if (fresh) {
      token = fresh;
      localStorage.setItem('al_access_token', fresh);
    }
  }
  const userId = getStoredUserId();
  const headers = new Headers(options.headers || {});
  if (!headers.has('Content-Type') && options.body && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json');
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  headers.set('X-Request-Id', crypto.randomUUID());

  try {
    const resp = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
    });
    if (!resp.ok) {
      let msg = `Request failed (${resp.status})`;
      try {
        const errJson = await resp.json();
        msg = errJson.detail || msg;
      } catch {
        // ignore
      }
      throw new ApiError(resp.status, msg);
    }
    const data = (await resp.json()) as T;
    if (options.allowOfflineCache && userId && options.cacheKey) {
      cacheUserRead(userId, options.cacheKey, data);
    }
    return data;
  } catch (err) {
    if (err instanceof ApiError) {
      throw err;
    }
    if (options.allowOfflineCache && userId && options.cacheKey) {
      const cached = readCachedUserRead<T>(userId, options.cacheKey);
      if (cached !== null) {
        return cached;
      }
    }
    throw new ApiError(0, 'Network unavailable. Showing offline status.');
  }
}

async function mutateWithOfflineQueue<T>(
  method: 'POST' | 'PATCH',
  path: string,
  body: unknown,
  label: string
): Promise<{ data?: T; queued?: boolean }> {
  const userId = getStoredUserId();
  if (!navigator.onLine && userId) {
    enqueueMutation({ userId, method, path, body, label });
    return { queued: true };
  }
  try {
    const data = await rawRequest<T>(path, {
      method,
      body: JSON.stringify(body),
    });
    return { data };
  } catch (err) {
    if (err instanceof ApiError && err.status === 0 && userId) {
      enqueueMutation({ userId, method, path, body, label });
      return { queued: true };
    }
    throw err;
  }
}

export async function flushOfflineQueue(userId: string): Promise<{ synced: number; conflictError: string | null }> {
  const queue = getOfflineQueue(userId);
  let synced = 0;
  for (const item of queue) {
    try {
      await rawRequest(item.path, {
        method: item.method,
        headers: { 'Idempotency-Key': item.idempotencyKey },
        body: JSON.stringify(item.body),
      });
      removeQueuedMutation(userId, item.id);
      synced += 1;
    } catch (err) {
      if (err instanceof ApiError && (err.status === 409 || err.status === 422 || err.status === 404)) {
        removeQueuedMutation(userId, item.id);
        return { synced, conflictError: `Sync conflict on "${item.label}": ${err.message}` };
      }
      return { synced, conflictError: null };
    }
  }
  return { synced, conflictError: null };
}

export const api = {
  health: () => rawRequest<{ status: string; database_mode: string }>('/health'),

  register: (payload: { email: string; password: string; full_name: string }) =>
    rawRequest<{ access_token: string; user: { id: string; email: string }; profile: Profile }>('/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  requestRegisterOtp: (payload: { email: string; password: string; full_name: string }) =>
    rawRequest<{
      sent: boolean;
      email_configured: boolean;
      resend_after_seconds: number;
      expires_in_seconds: number;
      message: string;
    }>('/auth/register/request-otp', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  verifyRegisterOtp: (payload: { email: string; otp: string; password: string; full_name: string }) =>
    rawRequest<{ access_token: string; user: { id: string; email: string }; profile: Profile }>(
      '/auth/register/verify-otp',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),

  login: (payload: { email: string; password: string }) =>
    rawRequest<{ access_token: string; user: { id: string; email: string }; profile: Profile }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  recover: (payload: { email: string; new_password: string }) =>
    rawRequest<{ recovered: boolean; message: string }>('/auth/recover', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  requestOtp: (email: string) =>
    rawRequest<{
      sent: boolean;
      email_configured: boolean;
      resend_after_seconds: number;
      expires_in_seconds: number;
      message: string;
    }>('/auth/otp/request', {
      method: 'POST',
      body: JSON.stringify({ email }),
    }),

  verifyOtp: (payload: { email: string; otp: string }) =>
    rawRequest<{ access_token: string; user: { id: string; email: string }; profile: Profile }>('/auth/otp/verify', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getMe: () => rawRequest<Profile>('/me', { cacheKey: 'me', allowOfflineCache: true }),

  updateMe: (payload: Partial<Profile>) =>
    rawRequest<Profile>('/me', { method: 'PUT', body: JSON.stringify(payload) }),

  resetLearning: () => rawRequest<{ reset: boolean }>('/learning/reset', { method: 'POST' }),

  getAvailability: () =>
    rawRequest<{ windows: AvailabilityWindow[]; fixed_commitments: FixedCommitment[] }>('/availability', {
      cacheKey: 'availability',
      allowOfflineCache: true,
    }),

  updateAvailability: (payload: { windows: AvailabilityWindow[]; fixed_commitments: FixedCommitment[] }) =>
    rawRequest<{ windows: AvailabilityWindow[]; fixed_commitments: FixedCommitment[] }>('/availability', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  listTasks: (params?: { status?: string; category?: string }) => {
    const q = new URLSearchParams();
    if (params?.status) q.set('status', params.status);
    if (params?.category) q.set('category', params.category);
    const qs = q.toString() ? `?${q.toString()}` : '';
    return rawRequest<{ items: Task[]; count: number }>(`/tasks${qs}`, {
      cacheKey: `tasks_${qs}`,
      allowOfflineCache: true,
    });
  },

  getTaskDetail: (taskId: string) =>
    rawRequest<{
      task: Task;
      events: Array<{ id: string; event_type: string; note: string; occurred_at: string }>;
      sessions: Array<{ id: string; start_at: string; end_at: string; planned_minutes: number; status: string }>;
      feedback: Array<{ id: string; rating: number; comment: string; created_at: string }>;
      suggestions: string[];
    }>(`/tasks/${taskId}`, { cacheKey: `task_${taskId}`, allowOfflineCache: true }),

  createTask: (payload: {
    name: string;
    description: string;
    category: string;
    daily_hours: number;
    start_date: string;
    deadline: string;
    priority: number;
  }) =>
    mutateWithOfflineQueue<{ task: Task; proposal: ScheduleProposal | null }>(
      'POST',
      '/tasks',
      payload,
      `Add task "${payload.name}"`
    ),

  updateTask: (taskId: string, payload: Partial<Task>) =>
    mutateWithOfflineQueue<{ task: Task; proposal: ScheduleProposal | null }>(
      'PATCH',
      `/tasks/${taskId}`,
      payload,
      `Update task`
    ),

  deleteTask: (taskId: string) =>
    rawRequest<{ deleted: boolean; proposal: ScheduleProposal | null }>(`/tasks/${taskId}`, {
      method: 'DELETE',
    }),

  taskAction: (
    taskId: string,
    payload: {
      action: 'start' | 'pause' | 'sync_timer' | 'complete' | 'delay' | 'skip' | 'update_progress';
      session_id?: string;
      actual_minutes?: number;
      delay_minutes?: number;
      progress_percent?: number;
      reason?: string;
    }
  ) =>
    mutateWithOfflineQueue<{ task: Task; proposal: ScheduleProposal | null }>(
      'POST',
      `/tasks/${taskId}/actions`,
      payload,
      `Task ${payload.action}`
    ),

  getDailySchedule: (dateStr?: string) => {
    const qs = dateStr ? `?date=${dateStr}` : '';
    return rawRequest<DailyScheduleResponse>(`/schedule/daily${qs}`, {
      cacheKey: `sched_daily_${dateStr || 'today'}`,
      allowOfflineCache: true,
    });
  },

  getWeeklySchedule: (weekStart?: string) => {
    const qs = weekStart ? `?week_start=${weekStart}` : '';
    return rawRequest<{ week_start: string; week_end: string; days: DailyScheduleResponse[] }>(
      `/schedule/weekly${qs}`,
      {
        cacheKey: `sched_weekly_${weekStart || 'current'}`,
        allowOfflineCache: true,
      }
    );
  },

  generateProposal: (triggerReason = 'Manual schedule optimization') =>
    rawRequest<ScheduleProposal>('/schedule/proposals', {
      method: 'POST',
      body: JSON.stringify({ trigger_reason: triggerReason, horizon_days: 7 }),
    }),

  approveProposal: (proposalId: string) => {
    if (!navigator.onLine) {
      return Promise.reject(
        new ApiError(0, 'Schedule approval requires an active connection to validate schedule version.')
      );
    }
    return rawRequest<ScheduleProposal & { new_schedule_version?: number }>(
      `/schedule/proposals/${proposalId}/approve`,
      { method: 'POST', body: JSON.stringify({}) }
    );
  },

  rejectProposal: (proposalId: string) =>
    rawRequest<ScheduleProposal>(`/schedule/proposals/${proposalId}/reject`, {
      method: 'POST',
      body: JSON.stringify({}),
    }),

  getDailyReport: (dateStr?: string) => {
    const qs = dateStr ? `?date=${dateStr}` : '';
    return rawRequest<{
      date: string;
      tasks_total: number;
      tasks_completed: number;
      tasks_pending: number;
      tasks_delayed: number;
      sessions_planned: number;
      sessions_completed: number;
      sessions_skipped: number;
      planned_minutes: number;
      completed_minutes: number;
      schedule_adherence: number;
      task_overrun_rate: number;
    }>(`/reports/daily${qs}`, { cacheKey: `rep_daily_${dateStr || 'today'}`, allowOfflineCache: true });
  },

  getWeeklyReport: (weekStart?: string) => {
    const qs = weekStart ? `?week_start=${weekStart}` : '';
    return rawRequest<WeeklyReportResponse>(`/reports/weekly${qs}`, {
      cacheKey: `rep_weekly_${weekStart || 'current'}`,
      allowOfflineCache: true,
    });
  },

  getCategoryReport: () =>
    rawRequest<{
      from_date: string;
      to_date: string;
      total_tasks: number;
      categories: Array<{
        category: string;
        task_count: number;
        completed_count: number;
        estimated_minutes: number;
        completed_minutes: number;
        completion_rate: number;
      }>;
    }>('/reports/categories', { cacheKey: 'rep_cat', allowOfflineCache: true }),

  getChatHistory: () =>
    rawRequest<{
      session_id: string;
      assistant_name?: string;
      ollama_available: boolean;
      ollama_model?: string | null;
      whisper_available?: boolean;
      whisper_model?: string | null;
      tts_available?: boolean;
      tts_voices?: Record<string, string>;
      messages: ChatMessage[];
    }>('/chat/messages'),

  clearChatHistory: () =>
    rawRequest<{ cleared: boolean; deleted_count: number }>('/chat/messages', { method: 'DELETE' }),

  synthesizeSpeech: async (text: string, voice?: string, rate?: string): Promise<Blob> => {
    const token = getToken();
    const res = await fetch(`${API_BASE}/chat/tts`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ text, voice, rate }),
    });
    if (!res.ok) {
      throw new ApiError(res.status, 'Neural voice synthesis unavailable.');
    }
    return res.blob();
  },

  transcribeAudio: async (
    audioBlob: Blob,
    language?: 'en' | 'kn' | 'hi',
    filename = 'speech.webm'
  ) => {
    const form = new FormData();
    form.append('file', audioBlob, filename);
    if (language) {
      form.append('language', language);
    }
    return rawRequest<{
      text: string;
      language: 'en' | 'kn' | 'hi';
      raw_language?: string;
      duration: number;
      engine: string;
      model?: string;
    }>('/chat/transcribe', {
      method: 'POST',
      body: form,
    });
  },

  sendChatMessage: (payload: {
    message: string;
    language?: 'en' | 'kn' | 'hi';
    confirm_action?: Record<string, unknown>;
    style?: 'balanced' | 'concise' | 'friendly' | 'coach';
    humor_level?: number;
    custom_instructions?: string;
  }) =>
    rawRequest<{
      session_id: string;
      message: ChatMessage;
      detected_language: 'en' | 'kn' | 'hi';
      intent: string;
      ollama_available: boolean;
      ollama_model?: string | null;
      sources?: Array<{ id: string; kind: string; title: string; snippet: string; score?: number }>;
      rag_indexed?: number;
      proposal: ScheduleProposal | null;
      pending_confirmation: {
        type: string;
        title: string;
        summary: string;
        [key: string]: unknown;
      } | null;
    }>('/chat/messages', { method: 'POST', body: JSON.stringify(payload) }),

  listNotifications: () =>
    rawRequest<{ items: AppNotification[]; unread_count: number }>('/notifications', {
      cacheKey: 'notifications',
      allowOfflineCache: true,
    }),

  updateNotification: (id: string, action: 'read' | 'unread' | 'dismiss' | 'snooze', snooze_minutes?: number) =>
    rawRequest<AppNotification>(`/notifications/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ action, snooze_minutes }),
    }),

  getVapidPublicKey: () =>
    rawRequest<{ public_key: string; configured: boolean }>('/notifications/vapid-public-key'),

  listPushSubscriptions: () =>
    rawRequest<{
      count: number;
      items: Array<{ id: string; endpoint: string; created_at: string; last_success_at?: string | null }>;
    }>('/notifications/subscriptions'),

  sendTestNotification: () =>
    rawRequest<{
      notification: AppNotification | null;
      push_result?: { sent: number; failed: number; revoked?: number; subscriptions: number };
    }>('/notifications/test', { method: 'POST' }),

  registerPushSubscription: (payload: { endpoint: string; p256dh: string; auth_secret: string }) =>
    rawRequest<{ id: string; endpoint: string; created_at: string }>('/notifications/subscriptions', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  submitFeedback: (payload: { task_id?: string; proposal_id?: string; rating: number; comment: string }) =>
    rawRequest('/feedback', { method: 'POST', body: JSON.stringify(payload) }),

  exportData: () => rawRequest<Record<string, unknown>>('/export'),

  deleteAccount: (password: string) =>
    rawRequest<{ deleted: boolean }>('/account', {
      method: 'DELETE',
      body: JSON.stringify({ confirmation: 'DELETE', password }),
    }),
};
