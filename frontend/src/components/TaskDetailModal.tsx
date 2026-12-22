import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Calendar, CheckCircle2, Clock, MessageSquare, Pause, Play, Star, X } from 'lucide-react';
import { api } from '../services/api';
import type { ScheduleProposal, Task } from '../types';

interface Props {
  taskId: string;
  onClose: () => void;
  onUpdated: (proposal: ScheduleProposal | null) => void;
}

function formatHMS(totalSeconds: number): string {
  const sec = Math.max(0, Math.floor(totalSeconds));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

function computeElapsedSeconds(task: Task, nowMs: number): number {
  const base = Math.max(0, Number(task.timer_elapsed_seconds || 0));
  const target = Math.max(0, Number(task.estimated_minutes || 0) * 60);
  if (task.status === 'completed') {
    return target > 0 ? Math.max(base, target) : base;
  }
  if (task.timer_started_at) {
    const started = new Date(task.timer_started_at).getTime();
    if (!Number.isNaN(started)) {
      return base + Math.max(0, Math.floor((nowMs - started) / 1000));
    }
  }
  return base;
}

export const TaskDetailModal: React.FC<Props> = ({ taskId, onClose, onUpdated }) => {
  const [loading, setLoading] = useState(true);
  const [task, setTask] = useState<Task | null>(null);
  const [events, setEvents] = useState<Array<{ id: string; event_type: string; note: string; occurred_at: string }>>([]);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState('');
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const autoCompleteSentRef = useRef(false);
  const lastSyncRef = useRef<number>(Date.now());

  const loadDetail = useCallback(async () => {
    const res = await api.getTaskDetail(taskId);
    setTask(res.task);
    setEvents(res.events);
    setSuggestions(res.suggestions);
    setNowMs(Date.now());
    autoCompleteSentRef.current = res.task.status === 'completed';
  }, [taskId]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    api
      .getTaskDetail(taskId)
      .then((res) => {
        if (!active) return;
        setTask(res.task);
        setEvents(res.events);
        setSuggestions(res.suggestions);
        setNowMs(Date.now());
        autoCompleteSentRef.current = res.task.status === 'completed';
      })
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [taskId]);

  const isRunning = Boolean(task?.timer_started_at && task.status !== 'completed' && task.status !== 'skipped');
  const targetSeconds = Math.max(60, Number(task?.estimated_minutes || 60) * 60);
  const liveElapsedSeconds = task ? Math.min(targetSeconds, computeElapsedSeconds(task, nowMs)) : 0;
  const remainingSeconds = Math.max(0, targetSeconds - liveElapsedSeconds);
  const autoProgressPct = task
    ? task.status === 'completed'
      ? 100
      : liveElapsedSeconds > 0
      ? Math.min(100, Math.round((liveElapsedSeconds / targetSeconds) * 100))
      : task.progress_percent
    : 0;

  const syncTimer = useCallback(
    async (isAutoComplete = false) => {
      if (!task) return;
      try {
        const res = await api.taskAction(task.id, { action: 'sync_timer' });
        if (res.data) {
          setTask(res.data.task);
          setNowMs(Date.now());
          if (res.data.task.status === 'completed' || isAutoComplete) {
            onUpdated(res.data.proposal);
            setMsg('Timer finished! Task was automatically marked as completed.');
            await loadDetail();
          }
        }
      } catch {
        // Keep local live ticker running; next sync tick will retry.
      }
    },
    [task, onUpdated, loadDetail]
  );

  useEffect(() => {
    if (!isRunning || !task) return;
    const timer = window.setInterval(() => {
      const now = Date.now();
      setNowMs(now);
      const rawElapsed = computeElapsedSeconds(task, now);
      if (rawElapsed >= targetSeconds && !autoCompleteSentRef.current) {
        autoCompleteSentRef.current = true;
        void syncTimer(true);
      } else if (now - lastSyncRef.current >= 30000) {
        lastSyncRef.current = now;
        void syncTimer(false);
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [isRunning, task, targetSeconds, syncTimer]);

  const handleTimerToggle = async (action: 'start' | 'pause') => {
    if (!task) return;
    setSaving(true);
    setMsg(null);
    try {
      const res = await api.taskAction(task.id, { action });
      if (res.data) {
        setTask(res.data.task);
        setNowMs(Date.now());
        lastSyncRef.current = Date.now();
        onUpdated(res.data.proposal);
        if (res.data.task.status === 'completed') {
          setMsg('Timer finished! Task was automatically marked as completed.');
        } else {
          setMsg(
            action === 'start'
              ? 'Automatic timer started. Progress saves continuously based on elapsed time.'
              : 'Timer paused and progress saved automatically.'
          );
        }
      } else if (res.queued) {
        setMsg(`Offline: timer "${action}" queued for sync.`);
      }
    } catch (err) {
      setMsg(err instanceof Error ? err.message : `Failed to ${action} timer.`);
    } finally {
      setSaving(false);
    }
  };

  const handleFeedback = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!task) return;
    setSaving(true);
    try {
      await api.submitFeedback({ task_id: task.id, rating, comment });
      setComment('');
      setMsg('Thank you! Task feedback saved.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Task Details">
      <div className="modal-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
          <h2 style={{ margin: 0, fontSize: '1.15rem' }}>Single-Click Task Details</h2>
          <button type="button" className="btn btn-outline btn-sm" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        {loading || !task ? (
          <p style={{ color: 'var(--text-muted)' }}>Loading task details...</p>
        ) : (
          <div style={{ display: 'grid', gap: 14 }}>
            <div>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <h3 style={{ margin: 0 }}>{task.name}</h3>
                <span className={`badge badge-${task.status}`}>{task.status.replace('_', ' ')}</span>
                <span className="badge" style={{ background: 'var(--bg-subtle)', color: 'var(--text-primary)' }}>
                  {task.category}
                </span>
              </div>
              <p style={{ color: 'var(--text-secondary)', marginTop: 6, marginBottom: 0 }}>
                {task.description || 'No description provided.'}
              </p>
            </div>

            <div className="grid-2">
              <div className="card" style={{ padding: 12 }}>
                <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                  <Calendar size={13} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                  Schedule Window
                </div>
                <div style={{ fontWeight: 700, marginTop: 4 }}>
                  {task.start_date} → {task.deadline}
                </div>
              </div>
              <div className="card" style={{ padding: 12 }}>
                <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                  <Clock size={13} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                  Effort & Priority
                </div>
                <div style={{ fontWeight: 700, marginTop: 4 }}>
                  {Math.ceil(remainingSeconds / 60)} / {task.estimated_minutes} min left • Priority {task.priority}/5
                </div>
              </div>
            </div>

            <div className="card" style={{ padding: 14, display: 'grid', gap: 10 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <div>
                  <strong style={{ fontSize: '0.9rem' }}>Automatic Task Timer &amp; Progress</strong>
                  <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: 2 }}>
                    Progress updates automatically from elapsed time and completes when the timer ends.
                  </div>
                </div>
                <span
                  style={{
                    fontWeight: 700,
                    fontSize: '0.95rem',
                    color: task.status === 'completed' ? 'var(--success)' : 'var(--accent)',
                  }}
                >
                  {autoProgressPct}%
                </span>
              </div>

              <div
                style={{
                  display: 'flex',
                  alignItems: 'baseline',
                  justifyContent: 'space-between',
                  flexWrap: 'wrap',
                  gap: 8,
                  padding: '10px 12px',
                  borderRadius: 10,
                  background: 'var(--bg-subtle)',
                }}
              >
                <div style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', fontSize: '1.35rem', fontWeight: 700 }}>
                  {formatHMS(liveElapsedSeconds)}{' '}
                  <span style={{ fontSize: '0.9rem', fontWeight: 500, color: 'var(--text-muted)' }}>
                    / {formatHMS(targetSeconds)}
                  </span>
                </div>
                <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                  {task.status === 'completed'
                    ? '00:00:00 remaining'
                    : `${formatHMS(remainingSeconds)} remaining`}
                </div>
              </div>

              <div style={{ height: 8, borderRadius: 99, background: 'var(--bg-subtle)', overflow: 'hidden' }}>
                <div
                  style={{
                    width: `${autoProgressPct}%`,
                    height: '100%',
                    background: task.status === 'completed' ? 'var(--success)' : 'var(--accent)',
                    transition: 'width 0.4s ease',
                  }}
                />
              </div>

              {task.status === 'completed' ? (
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                    padding: '8px 10px',
                    borderRadius: 8,
                    background: 'var(--success-bg)',
                    color: 'var(--success)',
                    fontSize: '0.84rem',
                    fontWeight: 600,
                  }}
                >
                  <CheckCircle2 size={16} />
                  Completed automatically when timer finished
                </div>
              ) : (
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                  {isRunning ? (
                    <button
                      type="button"
                      className="btn btn-outline btn-sm"
                      disabled={saving}
                      onClick={() => handleTimerToggle('pause')}
                    >
                      <Pause size={14} /> Pause Timer
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={saving || task.status === 'skipped'}
                      onClick={() => handleTimerToggle('start')}
                    >
                      <Play size={14} /> {liveElapsedSeconds > 0 ? 'Resume Timer' : 'Start Timer'}
                    </button>
                  )}
                  <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                    {isRunning
                      ? 'Running • auto-saves every 30s & keeps counting in background'
                      : 'Paused • click Start Timer to track progress automatically'}
                  </span>
                </div>
              )}
            </div>

            {suggestions.length > 0 && (
              <div className="card" style={{ padding: 12, background: 'var(--bg-subtle)' }}>
                <strong style={{ fontSize: '0.86rem' }}>Adaptive Suggestions</strong>
                <ul style={{ margin: '6px 0 0 18px', padding: 0, fontSize: '0.85rem' }}>
                  {suggestions.map((s, i) => (
                    <li key={i}>{s}</li>
                  ))}
                </ul>
              </div>
            )}

            <form onSubmit={handleFeedback} className="card" style={{ padding: 12 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 8 }}>
                <MessageSquare size={15} />
                <strong style={{ fontSize: '0.88rem' }}>Rate Task Schedule Practicality</strong>
              </div>
              <div style={{ display: 'flex', gap: 6, marginBottom: 8 }}>
                {[1, 2, 3, 4, 5].map((n) => (
                  <button
                    key={n}
                    type="button"
                    className={`btn btn-sm ${rating >= n ? 'btn-primary' : 'btn-outline'}`}
                    onClick={() => setRating(n)}
                    aria-label={`Rate ${n} stars`}
                  >
                    <Star size={14} />
                  </button>
                ))}
              </div>
              <div style={{ display: 'flex', gap: 8 }}>
                <input
                  className="input"
                  placeholder="Optional feedback..."
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                />
                <button type="submit" className="btn btn-secondary btn-sm" disabled={saving}>
                  Submit
                </button>
              </div>
            </form>

            {events.length > 0 && (
              <div>
                <strong style={{ fontSize: '0.85rem' }}>Activity History</strong>
                <div style={{ display: 'grid', gap: 6, marginTop: 6 }}>
                  {events.slice(0, 5).map((ev) => (
                    <div key={ev.id} style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                      • <strong>{ev.event_type}</strong> — {ev.note} ({new Date(ev.occurred_at).toLocaleString()})
                    </div>
                  ))}
                </div>
              </div>
            )}

            {msg && (
              <div style={{ padding: 10, borderRadius: 8, background: 'var(--success-bg)', color: 'var(--success)', fontSize: '0.85rem' }}>
                {msg}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
