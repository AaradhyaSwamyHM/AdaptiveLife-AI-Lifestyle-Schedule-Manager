import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Check, Edit3, Info, Plus, RotateCcw, Trash2 } from 'lucide-react';
import { useAuth } from '../../app/AuthContext';
import { ProposalBanner } from '../../components/ProposalBanner';
import { api } from '../../services/api';
import { TASK_CATEGORIES, type ScheduleProposal, type Task, type TaskCategory } from '../../types';

interface Props {
  editingTask: Task | null;
  onClearEdit: () => void;
  onInspectTask: (taskId: string) => void;
}

const PRIORITY_LEVELS = [
  { value: 1, label: 'Very Low' },
  { value: 2, label: 'Low' },
  { value: 3, label: 'Medium' },
  { value: 4, label: 'High' },
  { value: 5, label: 'Very High' },
];

export function hoursToHHMM(hours: number): string {
  const totalMinutes = Math.max(0, Math.round(Number(hours || 0) * 60));
  const h = Math.floor(totalMinutes / 60);
  const m = totalMinutes % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
}

export function hhmmToHours(value: string): number | null {
  const m = value.trim().match(/^(\d{1,2}):([0-5]\d)$/);
  if (!m) return null;
  const h = Number(m[1]);
  const mins = Number(m[2]);
  const totalMinutes = h * 60 + mins;
  if (totalMinutes < 15 || totalMinutes > 16 * 60) return null;
  return Math.round((totalMinutes / 60) * 100) / 100;
}

export const TasksPage: React.FC<Props> = ({ editingTask, onClearEdit, onInspectTask }) => {
  const { isOnline, refreshProfile } = useAuth();
  const today = new Date().toISOString().slice(0, 10);
  const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 10);

  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [category, setCategory] = useState<TaskCategory>('Academics');
  const [dailyHH, setDailyHH] = useState('01');
  const [dailyMM, setDailyMM] = useState('30');
  const mmInputRef = useRef<HTMLInputElement | null>(null);
  const hhInputRef = useRef<HTMLInputElement | null>(null);
  const [startDate, setStartDate] = useState(today);
  const [deadline, setDeadline] = useState(tomorrow);
  const [priority, setPriority] = useState<number>(3);

  const [tasks, setTasks] = useState<Task[]>([]);
  const [filterCat, setFilterCat] = useState<string>('');
  const [proposal, setProposal] = useState<ScheduleProposal | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadTasks = useCallback(async () => {
    try {
      const res = await api.listTasks(filterCat ? { category: filterCat } : undefined);
      setTasks(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load tasks.');
    }
  }, [filterCat]);

  useEffect(() => {
    loadTasks();
  }, [loadTasks]);

  useEffect(() => {
    if (editingTask) {
      setName(editingTask.name);
      setDescription(editingTask.description);
      setCategory(editingTask.category);
      const [hh, mm] = hoursToHHMM(editingTask.daily_hours).split(':');
      setDailyHH(hh || '01');
      setDailyMM(mm || '30');
      setStartDate(editingTask.start_date);
      setDeadline(editingTask.deadline);
      setPriority(editingTask.priority);
    }
  }, [editingTask]);

  const handleReset = () => {
    onClearEdit();
    setName('');
    setDescription('');
    setCategory('Academics');
    setDailyHH('01');
    setDailyMM('30');
    setStartDate(today);
    setDeadline(tomorrow);
    setPriority(3);
    setError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);

    const hhVal = String(dailyHH || '0').padStart(2, '0');
    const mmVal = String(dailyMM || '0').padStart(2, '0');
    const hrs = hhmmToHours(`${hhVal}:${mmVal}`);
    if (!name.trim()) {
      setError('Task Name is required.');
      return;
    }
    if (hrs === null) {
      setError('Daily time must be between 00:15 and 16:00 (HH:MM).');
      return;
    }
    if (deadline < startDate) {
      setError('End date / deadline cannot be earlier than start date.');
      return;
    }

    setSaving(true);
    try {
      if (editingTask) {
        const res = await api.updateTask(editingTask.id, {
          name: name.trim(),
          description: description.trim(),
          category,
          daily_hours: hrs,
          start_date: startDate,
          deadline,
          priority,
        });
        if (res.queued) {
          setSuccess('Offline: task edit queued and will sync when back online.');
        } else {
          setSuccess('Task updated! A revised schedule proposal is ready below.');
          if (res.data?.proposal) setProposal(res.data.proposal);
        }
      } else {
        const res = await api.createTask({
          name: name.trim(),
          description: description.trim(),
          category,
          daily_hours: hrs,
          start_date: startDate,
          deadline,
          priority,
        });
        if (res.queued) {
          setSuccess('Offline: task queued and will sync automatically when reconnected.');
        } else {
          setSuccess('Task saved! Review the proposed schedule update below.');
          if (res.data?.proposal) setProposal(res.data.proposal);
        }
      }
      handleReset();
      await loadTasks();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save task.');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (taskId: string) => {
    setSaving(true);
    try {
      const res = await api.deleteTask(taskId);
      setConfirmDeleteId(null);
      setSuccess('Task deleted and future schedule recalculated.');
      if (res.proposal) setProposal(res.proposal);
      await loadTasks();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete task.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div style={{ display: 'grid', gap: 18 }}>
      <div>
        <h2 style={{ margin: 0, fontSize: '1.3rem' }}>
          {editingTask ? `Edit Task: ${editingTask.name}` : 'Add / Modify Task'}
        </h2>
        <p style={{ margin: '4px 0 0', fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
          Saving or deleting a task automatically proposes an updated schedule for your approval.
        </p>
      </div>

      {proposal && proposal.status === 'pending' && (
        <ProposalBanner
          proposal={proposal}
          isOnline={isOnline}
          onApprove={async (pid) => {
            await api.approveProposal(pid);
            setProposal(null);
            setSuccess('Schedule proposal approved!');
            await refreshProfile();
          }}
          onReject={async (pid) => {
            await api.rejectProposal(pid);
            setProposal(null);
          }}
        />
      )}

      <div className="grid-2" style={{ alignItems: 'start' }}>
        {/* Task Creation / Edit Form (PRD 6.1 & 6.2) */}
        <form onSubmit={handleSubmit} className="card" style={{ display: 'grid', gap: 14 }}>
          <div>
            <label className="field-label" htmlFor="task-name">
              Task Name *
            </label>
            <input
              id="task-name"
              className="input"
              placeholder="e.g. Prepare DSA assignment"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
            />
          </div>

          <div>
            <label className="field-label" htmlFor="task-desc">
              Describe your task
            </label>
            <textarea
              id="task-desc"
              className="textarea"
              rows={2}
              placeholder="Key chapters, deliverables, or notes..."
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </div>

          <div className="grid-2">
            <div>
              <label className="field-label" htmlFor="task-cat">
                Category *
              </label>
              <select
                id="task-cat"
                className="select"
                value={category}
                onChange={(e) => setCategory(e.target.value as TaskCategory)}
              >
                {TASK_CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="field-label" htmlFor="task-hours">
                Daily time (HH:MM) *
              </label>
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '4px 10px',
                  borderRadius: 10,
                  border: '1px solid var(--border-color)',
                  background: 'var(--bg-surface)',
                  minHeight: 42,
                }}
              >
                <input
                  ref={hhInputRef}
                  id="task-hours"
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]*"
                  maxLength={2}
                  placeholder="01"
                  aria-label="Daily time hours (HH)"
                  value={dailyHH}
                  onChange={(e) => {
                    const digits = e.target.value.replace(/\D/g, '').slice(0, 2);
                    setDailyHH(digits);
                    if (digits.length === 2) {
                      mmInputRef.current?.focus();
                      mmInputRef.current?.select();
                    }
                  }}
                  onBlur={() => {
                    const num = Math.min(16, Math.max(0, Number(dailyHH || '0')));
                    setDailyHH(String(num).padStart(2, '0'));
                  }}
                  style={{
                    width: '100%',
                    border: 'none',
                    outline: 'none',
                    background: 'transparent',
                    color: 'var(--text-primary)',
                    fontSize: '1rem',
                    fontWeight: 700,
                    textAlign: 'center',
                    fontVariantNumeric: 'tabular-nums',
                  }}
                  required
                />
                <span
                  aria-hidden="true"
                  style={{
                    fontWeight: 800,
                    fontSize: '1.15rem',
                    color: 'var(--text-muted)',
                    userSelect: 'none',
                  }}
                >
                  :
                </span>
                <input
                  ref={mmInputRef}
                  id="task-minutes"
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]*"
                  maxLength={2}
                  placeholder="30"
                  aria-label="Daily time minutes (MM)"
                  value={dailyMM}
                  onChange={(e) => {
                    const digits = e.target.value.replace(/\D/g, '').slice(0, 2);
                    setDailyMM(digits);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Backspace' && dailyMM === '') {
                      hhInputRef.current?.focus();
                    }
                  }}
                  onBlur={() => {
                    const num = Math.min(59, Math.max(0, Number(dailyMM || '0')));
                    setDailyMM(String(num).padStart(2, '0'));
                  }}
                  style={{
                    width: '100%',
                    border: 'none',
                    outline: 'none',
                    background: 'transparent',
                    color: 'var(--text-primary)',
                    fontSize: '1rem',
                    fontWeight: 700,
                    textAlign: 'center',
                    fontVariantNumeric: 'tabular-nums',
                  }}
                  required
                />
              </div>
              <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)', marginTop: 4 }}>
                Numbers only — fixed colon (00:15 – 16:00)
              </div>
            </div>
          </div>

          <div className="grid-2">
            <div>
              <label className="field-label" htmlFor="task-start">
                Start date *
              </label>
              <input
                id="task-start"
                type="date"
                className="input"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                required
              />
            </div>
            <div>
              <label className="field-label" htmlFor="task-deadline">
                End date / deadline *
              </label>
              <input
                id="task-deadline"
                type="date"
                className="input"
                value={deadline}
                onChange={(e) => setDeadline(e.target.value)}
                required
              />
            </div>
          </div>

          <div>
            <span className="field-label">Priority (1 Very Low to 5 Very High) *</span>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(5, 1fr)', gap: 6 }}>
              {PRIORITY_LEVELS.map((p) => (
                <button
                  key={p.value}
                  type="button"
                  onClick={() => setPriority(p.value)}
                  className={`btn btn-sm ${priority === p.value ? 'btn-primary' : 'btn-outline'}`}
                  style={{ flexDirection: 'column', padding: '8px 4px', fontSize: '0.72rem' }}
                >
                  <strong style={{ fontSize: '0.92rem' }}>{p.value}</strong>
                  <span>{p.label}</span>
                </button>
              ))}
            </div>
          </div>

          {error && (
            <div style={{ padding: 10, borderRadius: 8, background: 'var(--danger-bg)', color: 'var(--danger)', fontSize: '0.84rem' }}>
              {error}
            </div>
          )}
          {success && (
            <div style={{ padding: 10, borderRadius: 8, background: 'var(--success-bg)', color: 'var(--success)', fontSize: '0.84rem' }}>
              {success}
            </div>
          )}

          <div style={{ display: 'flex', gap: 10 }}>
            <button type="submit" className="btn btn-primary" disabled={saving} style={{ flex: 1 }}>
              {editingTask ? <Check size={16} /> : <Plus size={16} />}
              {editingTask ? 'Save Task Changes' : 'Add Task'}
            </button>
            <button type="button" className="btn btn-outline" onClick={handleReset}>
              <RotateCcw size={15} /> Reset
            </button>
          </div>
        </form>

        {/* My Tasks List */}
        <div className="card" style={{ display: 'grid', gap: 12 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <h3 style={{ margin: 0 }}>My Tasks ({tasks.length})</h3>
            <select
              aria-label="Filter tasks by category"
              className="select"
              style={{ width: 'auto', padding: '6px 10px' }}
              value={filterCat}
              onChange={(e) => setFilterCat(e.target.value)}
            >
              <option value="">All Categories</option>
              {TASK_CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>

          {tasks.length === 0 ? (
            <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-muted)' }}>
              No tasks yet. Create your first task using the form!
            </div>
          ) : (
            <div style={{ display: 'grid', gap: 10 }}>
              {tasks.map((t) => (
                <div
                  key={t.id}
                  style={{
                    padding: 12,
                    borderRadius: 12,
                    border: '1px solid var(--border-color)',
                    display: 'grid',
                    gap: 8,
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
                    <div>
                      <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                        <strong>{t.name}</strong>
                        <span className={`badge badge-${t.status}`}>{t.status.replace('_', ' ')}</span>
                      </div>
                      <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: 3 }}>
                        {t.category} • {hoursToHHMM(t.daily_hours)}/day • {t.start_date} → {t.deadline} • P{t.priority}
                      </div>
                    </div>
                    <strong style={{ color: 'var(--accent)', fontSize: '0.9rem' }}>{t.progress_percent}%</strong>
                  </div>

                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => onInspectTask(t.id)}>
                      <Info size={13} /> Details
                    </button>
                    <button
                      type="button"
                      className="btn btn-outline btn-sm"
                      onClick={() => {
                        setName(t.name);
                        setDescription(t.description);
                        setCategory(t.category);
                        const [hh, mm] = hoursToHHMM(t.daily_hours).split(':');
                        setDailyHH(hh || '01');
                        setDailyMM(mm || '30');
                        setStartDate(t.start_date);
                        setDeadline(t.deadline);
                        setPriority(t.priority);
                      }}
                    >
                      <Edit3 size={13} /> Duplicate / Edit
                    </button>
                    <button
                      type="button"
                      className="btn btn-outline btn-sm"
                      style={{ color: 'var(--danger)', borderColor: 'var(--danger)' }}
                      onClick={() => setConfirmDeleteId(t.id)}
                    >
                      <Trash2 size={13} /> Delete
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Delete Confirmation Modal (FR-005 & 6.2) */}
      {confirmDeleteId && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Confirm Delete Task">
          <div className="modal-card" style={{ maxWidth: 420 }}>
            <h3 style={{ marginTop: 0 }}>Delete Task?</h3>
            <p style={{ color: 'var(--text-secondary)' }}>
              Are you sure you want to delete this task? Future scheduled sessions for it will be removed and a new schedule proposal will be generated.
            </p>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button type="button" className="btn btn-outline" onClick={() => setConfirmDeleteId(null)}>
                Cancel
              </button>
              <button type="button" className="btn btn-danger" disabled={saving} onClick={() => handleDelete(confirmDeleteId)}>
                Delete Task
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
