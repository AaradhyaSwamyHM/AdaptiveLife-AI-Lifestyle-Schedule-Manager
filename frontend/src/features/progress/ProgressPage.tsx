import React, { useCallback, useEffect, useState } from 'react';
import { BarChart2, CalendarCheck, Layers, ListChecks } from 'lucide-react';
import { api } from '../../services/api';
import type { Task, WeeklyReportResponse } from '../../types';
import { WeeklyReportView } from '../reports/WeeklyReportView';

interface Props {
  onInspectTask: (taskId: string) => void;
}

function toLocalDateStr(d: Date = new Date()): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function parseLocalDate(ymd: string): Date {
  const [y, m, d] = ymd.split('-').map(Number);
  return new Date(y, (m || 1) - 1, d || 1);
}

function getMondayStr(ymd: string): string {
  const d = parseLocalDate(ymd);
  const diff = (d.getDay() + 6) % 7; // Mon=0..Sun=6
  d.setDate(d.getDate() - diff);
  return toLocalDateStr(d);
}

export const ProgressPage: React.FC<Props> = ({ onInspectTask }) => {
  const currentMonday = getMondayStr(toLocalDateStr());
  const [subTab, setSubTab] = useState<'tasks' | 'daily' | 'categories' | 'weekly'>('tasks');
  const [weekStart, setWeekStart] = useState<string>(currentMonday);
  const [weekly, setWeekly] = useState<WeeklyReportResponse | null>(null);
  const [daily, setDaily] = useState<Awaited<ReturnType<typeof api.getDailyReport>> | null>(null);
  const [categories, setCategories] = useState<Awaited<ReturnType<typeof api.getCategoryReport>> | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(true);
  const [weeklyLoading, setWeeklyLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadCoreData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [wRes, dRes, cRes, tRes] = await Promise.all([
        api.getWeeklyReport(currentMonday),
        api.getDailyReport(),
        api.getCategoryReport(),
        api.listTasks(),
      ]);
      setWeekly(wRes);
      setDaily(dRes);
      setCategories(cRes);
      setTasks(tRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load progress reports.');
    } finally {
      setLoading(false);
    }
  }, [currentMonday]);

  useEffect(() => {
    loadCoreData();
  }, [loadCoreData]);

  const loadWeek = useCallback(async (targetMonday: string) => {
    setWeeklyLoading(true);
    setError(null);
    try {
      const wRes = await api.getWeeklyReport(targetMonday);
      setWeekly(wRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load weekly report.');
    } finally {
      setWeeklyLoading(false);
    }
  }, []);

  const shiftWeek = (deltaDays: number) => {
    const d = parseLocalDate(weekStart);
    d.setDate(d.getDate() + deltaDays);
    const nextMonday = getMondayStr(toLocalDateStr(d));
    setWeekStart(nextMonday);
    void loadWeek(nextMonday);
  };

  const resetToCurrentWeek = () => {
    setWeekStart(currentMonday);
    void loadWeek(currentMonday);
  };

  const weekOffset = Math.round(
    (parseLocalDate(weekStart).getTime() - parseLocalDate(currentMonday).getTime()) / (7 * 86400000)
  );

  return (
    <div style={{ display: 'grid', gap: 18 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: '1.3rem' }}>Real-Time Progress & Analytics</h2>
          <p style={{ margin: '2px 0 0', fontSize: '0.86rem', color: 'var(--text-secondary)' }}>
            Calculated live from your stored tasks, sessions, and completion events
          </p>
        </div>

        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          <button
            type="button"
            className={`btn btn-sm ${subTab === 'tasks' ? 'btn-primary' : 'btn-outline'}`}
            onClick={() => setSubTab('tasks')}
          >
            <ListChecks size={15} /> Live Task ({tasks.length})
          </button>
          <button
            type="button"
            className={`btn btn-sm ${subTab === 'daily' ? 'btn-primary' : 'btn-outline'}`}
            onClick={() => setSubTab('daily')}
          >
            <CalendarCheck size={15} /> Daily Summary
          </button>
          <button
            type="button"
            className={`btn btn-sm ${subTab === 'categories' ? 'btn-primary' : 'btn-outline'}`}
            onClick={() => setSubTab('categories')}
          >
            <Layers size={15} /> Category
          </button>
          <button
            type="button"
            className={`btn btn-sm ${subTab === 'weekly' ? 'btn-primary' : 'btn-outline'}`}
            onClick={() => setSubTab('weekly')}
          >
            <BarChart2 size={15} /> Weekly Report
          </button>
        </div>
      </div>

      {error && (
        <div className="card" style={{ background: 'var(--danger-bg)', color: 'var(--danger)' }}>
          {error}
        </div>
      )}

      {loading ? (
        <div className="card">Loading real-time reports...</div>
      ) : subTab === 'weekly' && weekly ? (
        <WeeklyReportView
          report={weekly}
          onShiftWeek={shiftWeek}
          weekOffset={weekOffset}
          isLoading={weeklyLoading}
          onResetCurrentWeek={resetToCurrentWeek}
        />
      ) : subTab === 'daily' && daily ? (
        <div className="card" style={{ display: 'grid', gap: 14 }}>
          <h3 style={{ margin: 0 }}>Daily Progress Summary — {daily.date}</h3>
          <div className="grid-4">
            <div className="card">
              <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Planned vs Completed Sessions</div>
              <div style={{ fontSize: '1.4rem', fontWeight: 800, marginTop: 4 }}>
                {daily.sessions_completed} / {daily.sessions_planned}
              </div>
            </div>
            <div className="card">
              <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Minutes Completed</div>
              <div style={{ fontSize: '1.4rem', fontWeight: 800, marginTop: 4 }}>
                {daily.completed_minutes} / {daily.planned_minutes}m
              </div>
            </div>
            <div className="card">
              <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Schedule Adherence</div>
              <div style={{ fontSize: '1.4rem', fontWeight: 800, color: 'var(--success)', marginTop: 4 }}>
                {daily.schedule_adherence}%
              </div>
            </div>
            <div className="card">
              <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Task-Overrun Rate</div>
              <div style={{ fontSize: '1.4rem', fontWeight: 800, marginTop: 4 }}>{daily.task_overrun_rate}%</div>
            </div>
          </div>
        </div>
      ) : subTab === 'categories' && categories ? (
        <div className="card" style={{ display: 'grid', gap: 12 }}>
          <h3 style={{ margin: 0 }}>Category-Wise Report ({categories.total_tasks} tasks)</h3>
          {categories.categories.length === 0 ? (
            <p style={{ color: 'var(--text-muted)' }}>No tasks recorded yet in this period.</p>
          ) : (
            <div style={{ display: 'grid', gap: 10 }}>
              {categories.categories.map((cat) => (
                <div key={cat.category} className="card" style={{ padding: 14 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                    <strong>{cat.category}</strong>
                    <span className="badge badge-completed">{cat.completion_rate}% completion</span>
                  </div>
                  <div style={{ fontSize: '0.84rem', color: 'var(--text-secondary)', marginBottom: 6 }}>
                    {cat.completed_count} / {cat.task_count} tasks completed • {cat.completed_minutes} / {cat.estimated_minutes} min effort
                  </div>
                  <div style={{ height: 8, borderRadius: 99, background: 'var(--bg-subtle)', overflow: 'hidden' }}>
                    <div style={{ width: `${cat.completion_rate}%`, height: '100%', background: 'var(--accent)' }} />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : (
        <div className="card" style={{ display: 'grid', gap: 10 }}>
          <h3 style={{ margin: 0 }}>Live Task Statuses (Click any task for Single-Click Details)</h3>
          {tasks.length === 0 ? (
            <p style={{ color: 'var(--text-muted)' }}>No tasks yet.</p>
          ) : (
            tasks.map((t) => (
              <button
                key={t.id}
                type="button"
                className="card"
                onClick={() => onInspectTask(t.id)}
                style={{
                  textAlign: 'left',
                  cursor: 'pointer',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  gap: 12,
                  color: 'var(--text-primary)',
                }}
              >
                <div>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    <strong>{t.name}</strong>
                    <span className={`badge badge-${t.status}`}>{t.status.replace('_', ' ')}</span>
                  </div>
                  <div style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', marginTop: 4 }}>
                    {t.category} • Deadline: {t.deadline} • {t.remaining_minutes} min remaining
                  </div>
                </div>
                <div style={{ fontWeight: 800, color: 'var(--accent)' }}>{t.progress_percent}%</div>
              </button>
            ))
          )}
        </div>
      )}
    </div>
  );
};
