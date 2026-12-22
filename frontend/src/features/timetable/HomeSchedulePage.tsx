import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  BellRing,
  Calendar,
  ChevronLeft,
  ChevronRight,
  Clock,
  Edit3,
  History,
  Info,
  Lock,
  Pause,
  Play,
  RefreshCw,
  SkipForward,
  Sparkles,
} from 'lucide-react';
import { useAuth } from '../../app/AuthContext';
import { ProposalBanner } from '../../components/ProposalBanner';
import { api } from '../../services/api';
import { hoursToHHMM } from '../tasks/TasksPage';
import type { DailyScheduleResponse, NavTab, ScheduleProposal, Task } from '../../types';

interface Props {
  onNavigate: (tab: NavTab) => void;
  onInspectTask: (taskId: string) => void;
  onEditTask: (task: Task) => void;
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

function fmtLocal(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

type TaskBucketFilter = 'all' | 'ongoing' | 'upcoming' | 'previous';

export const HomeSchedulePage: React.FC<Props> = ({ onNavigate, onInspectTask, onEditTask }) => {
  const { isOnline, refreshProfile, refreshOfflineStatus } = useAuth();
  const [viewMode, setViewMode] = useState<'daily' | 'weekly'>('daily');
  const [selectedDate, setSelectedDate] = useState<string>(() => toLocalDateStr());
  const [taskFilter, setTaskFilter] = useState<TaskBucketFilter>('all');
  const [daily, setDaily] = useState<DailyScheduleResponse | null>(null);
  const [weekly, setWeekly] = useState<{ week_start: string; week_end: string; days: DailyScheduleResponse[] } | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [proposal, setProposal] = useState<ScheduleProposal | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [dRes, tRes] = await Promise.all([
        api.getDailySchedule(selectedDate),
        api.listTasks(),
      ]);
      setDaily(dRes);
      setTasks(tRes.items);
      setProposal(dRes.pending_proposal);
      if (viewMode === 'weekly') {
        const wRes = await api.getWeeklySchedule(selectedDate);
        setWeekly(wRes);
      }
    } catch (err) {
      setBannerMsg(err instanceof Error ? err.message : 'Unable to load schedule.');
    } finally {
      setLoading(false);
      refreshOfflineStatus();
    }
  }, [selectedDate, viewMode, refreshOfflineStatus]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleGenerateProposal = async () => {
    setBusy(true);
    setBannerMsg(null);
    try {
      const prop = await api.generateProposal('Manual adaptive schedule recalculation');
      setProposal(prop);
    } catch (err) {
      setBannerMsg(err instanceof Error ? err.message : 'Could not generate proposal.');
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async (proposalId: string) => {
    setBusy(true);
    setBannerMsg(null);
    try {
      await api.approveProposal(proposalId);
      setProposal(null);
      setBannerMsg('Schedule proposal approved and applied to your daily timetable.');
      await refreshProfile();
      await loadAll();
    } catch (err) {
      setBannerMsg(err instanceof Error ? err.message : 'Failed to approve proposal.');
    } finally {
      setBusy(false);
    }
  };

  const handleReject = async (proposalId: string) => {
    setBusy(true);
    try {
      await api.rejectProposal(proposalId);
      setProposal(null);
      setBannerMsg('Proposed changes rejected. Your approved schedule remains unchanged.');
    } finally {
      setBusy(false);
    }
  };

  const handleSessionAction = async (
    taskId: string,
    sessionId: string | undefined,
    action: 'start' | 'pause' | 'delay' | 'skip'
  ) => {
    setBusy(true);
    setBannerMsg(null);
    try {
      const res = await api.taskAction(taskId, {
        action,
        session_id: sessionId,
        delay_minutes: action === 'delay' ? 30 : undefined,
      });
      if (res.queued) {
        setBannerMsg(`Offline: "${action}" action queued and will sync when connected.`);
      } else if (res.data?.proposal) {
        setProposal(res.data.proposal);
      }
      await loadAll();
    } catch (err) {
      setBannerMsg(err instanceof Error ? err.message : 'Action could not be completed.');
    } finally {
      setBusy(false);
    }
  };

  const shiftDate = (days: number) => {
    const d = parseLocalDate(selectedDate);
    d.setDate(d.getDate() + days);
    setSelectedDate(toLocalDateStr(d));
  };

  const todayStr = toLocalDateStr();
  const nowMs = Date.now();

  const { ongoingTasks, upcomingTasks, previousTasks, completedTasks, delayedTasks, pendingTasks } = useMemo(() => {
    const liveSessionTaskIds = new Set<string>();
    for (const s of daily?.sessions || []) {
      if (!s.task_id) continue;
      const st = new Date(s.local_start).getTime();
      const et = new Date(s.local_end).getTime();
      if (s.status === 'in_progress' || (s.status === 'planned' && st <= nowMs && nowMs <= et)) {
        liveSessionTaskIds.add(s.task_id);
      }
    }

    const previous: Task[] = [];
    const ongoing: Task[] = [];
    const upcoming: Task[] = [];

    for (const t of tasks) {
      if (t.status === 'completed' || t.status === 'skipped' || (t.deadline < todayStr && t.status !== 'in_progress')) {
        previous.push(t);
      } else if (
        t.status === 'in_progress' ||
        t.status === 'delayed' ||
        t.progress_percent > 0 ||
        liveSessionTaskIds.has(t.id)
      ) {
        ongoing.push(t);
      } else {
        upcoming.push(t);
      }
    }

    const comp = tasks.filter((t) => t.status === 'completed');
    const del = tasks.filter(
      (t) => t.status === 'delayed' || (t.status !== 'completed' && t.status !== 'skipped' && t.deadline < todayStr)
    );
    const pend = tasks.filter((t) => t.status !== 'completed' && t.status !== 'skipped' && !del.some((d) => d.id === t.id));

    return {
      ongoingTasks: ongoing,
      upcomingTasks: upcoming,
      previousTasks: previous,
      completedTasks: comp,
      delayedTasks: del,
      pendingTasks: pend,
    };
  }, [tasks, daily, todayStr, nowMs]);

  // Unified chronological timeline for approved sessions + fixed commitments
  const chronologicalItems = useMemo(() => {
    if (!daily) return [];
    type TimelineItem =
      | { kind: 'fixed'; sortMs: number; fc: DailyScheduleResponse['fixed_commitments'][number] }
      | { kind: 'session'; sortMs: number; sess: DailyScheduleResponse['sessions'][number] };

    const items: TimelineItem[] = [
      ...daily.fixed_commitments.map((fc) => ({
        kind: 'fixed' as const,
        sortMs: new Date(fc.local_start).getTime(),
        fc,
      })),
      ...daily.sessions.map((sess) => ({
        kind: 'session' as const,
        sortMs: new Date(sess.local_start).getTime(),
        sess,
      })),
    ];
    items.sort((a, b) => a.sortMs - b.sortMs);
    return items;
  }, [daily]);

  // Generated daily timetable preview from pending proposal for selectedDate
  const generatedPreviewForDay = useMemo(() => {
    if (!proposal || proposal.status !== 'pending') return [];
    return proposal.proposed_sessions
      .filter((ps) => toLocalDateStr(new Date(ps.start_at)) === selectedDate)
      .sort((a, b) => new Date(a.start_at).getTime() - new Date(b.start_at).getTime());
  }, [proposal, selectedDate]);

  const totalCount = tasks.length;
  const completedCount = completedTasks.length;
  const delayedCount = delayedTasks.length;
  const pendingCount = pendingTasks.length;
  const productivityPct = totalCount ? Math.round((completedCount / totalCount) * 100) : 0;

  const renderTaskCard = (t: Task, bucketLabel: string) => {
    const isOverdue = t.deadline < todayStr && t.status !== 'completed' && t.status !== 'skipped';
    return (
      <div
        key={t.id}
        style={{
          padding: '12px 14px',
          borderRadius: 12,
          border: '1px solid var(--border-color)',
          background: 'var(--bg-page)',
          display: 'grid',
          gap: 8,
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
          <div style={{ minWidth: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
              <button
                type="button"
                onClick={() => onInspectTask(t.id)}
                style={{
                  background: 'none',
                  border: 'none',
                  padding: 0,
                  color: 'var(--text-primary)',
                  fontWeight: 700,
                  fontSize: '0.96rem',
                  cursor: 'pointer',
                  textDecoration: 'underline',
                  textAlign: 'left',
                }}
              >
                {t.name}
              </button>
              <span className={`badge badge-${t.status}`}>{t.status.replace('_', ' ')}</span>
              {isOverdue && <span className="badge badge-delayed">Overdue</span>}
            </div>
            {t.description && (
              <p
                style={{
                  margin: '4px 0 0',
                  fontSize: '0.8rem',
                  color: 'var(--text-secondary)',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                }}
                title={t.description}
              >
                {t.description}
              </p>
            )}
          </div>
          <div style={{ textAlign: 'right', flexShrink: 0 }}>
            <strong style={{ color: 'var(--accent)', fontSize: '0.9rem' }}>{t.progress_percent}%</strong>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>{bucketLabel}</div>
          </div>
        </div>

        <div style={{ fontSize: '0.79rem', color: 'var(--text-secondary)', display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <span>{t.category}</span>
          <span>• P{t.priority}/5</span>
          <span>• {hoursToHHMM(t.daily_hours)}/day</span>
          <span>• {t.remaining_minutes}/{t.estimated_minutes}m left</span>
          <span>
            • {t.start_date} → {t.deadline}
          </span>
        </div>

        <div style={{ height: 6, borderRadius: 99, background: 'var(--bg-subtle)', overflow: 'hidden' }}>
          <div style={{ width: `${t.progress_percent}%`, height: '100%', background: 'var(--accent)' }} />
        </div>

        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => onInspectTask(t.id)}>
            <Info size={13} /> Info
          </button>
          {t.status !== 'completed' && t.status !== 'skipped' && (
            <>
              {t.timer_started_at ? (
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  disabled={busy}
                  onClick={() => handleSessionAction(t.id, undefined, 'pause')}
                >
                  <Pause size={13} /> Pause
                </button>
              ) : (
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={busy}
                  onClick={() => handleSessionAction(t.id, undefined, 'start')}
                >
                  <Play size={13} /> Start
                </button>
              )}
              <button type="button" className="btn btn-outline btn-sm" onClick={() => onEditTask(t)}>
                <Edit3 size={13} /> Edit
              </button>
            </>
          )}
        </div>
      </div>
    );
  };

  return (
    <div style={{ display: 'grid', gap: 18 }}>
      {/* Header Row */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <h2 style={{ margin: 0, fontSize: '1.3rem' }}>My Daily Schedule &amp; Tasks</h2>
          <div style={{ fontSize: '0.86rem', color: 'var(--text-secondary)', marginTop: 2 }}>
            {parseLocalDate(selectedDate).toLocaleDateString(undefined, {
              weekday: 'long',
              year: 'numeric',
              month: 'long',
              day: 'numeric',
            })}
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-secondary" disabled={busy || !isOnline} onClick={handleGenerateProposal}>
            <RefreshCw size={16} /> Generate / Recalculate Timetable
          </button>
        </div>
      </div>

      {/* Delay / Overdue Alert */}
      {daily && daily.overdue_tasks.length > 0 && (
        <div
          className="card"
          style={{
            background: 'var(--danger-bg)',
            borderColor: 'var(--danger)',
            color: 'var(--danger)',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 12,
            flexWrap: 'wrap',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <AlertCircle size={20} />
            <div>
              <strong>Delay / Missed-Task Alert:</strong> {daily.overdue_tasks.length} task(s) are overdue or delayed (
              {daily.overdue_tasks.map((t) => t.name).slice(0, 3).join(', ')}).
            </div>
          </div>
          <button type="button" className="btn btn-danger btn-sm" disabled={busy || !isOnline} onClick={handleGenerateProposal}>
            Propose Catch-Up Plan
          </button>
        </div>
      )}

      {bannerMsg && (
        <div className="card" style={{ background: 'var(--accent-soft)', color: 'var(--text-primary)', padding: 12 }}>
          {bannerMsg}
        </div>
      )}

      {/* Summary KPI Cards with Task Name Previews */}
      <div className="grid-4">
        <div className="card">
          <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Total Tasks</div>
          <div style={{ fontSize: '1.65rem', fontWeight: 800, marginTop: 4 }}>{totalCount}</div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginTop: 4 }}>
            {tasks.length ? tasks.slice(0, 2).map((t) => t.name).join(', ') : 'No tasks added yet'}
          </div>
        </div>
        <div className="card">
          <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Ongoing</div>
          <div style={{ fontSize: '1.65rem', fontWeight: 800, color: 'var(--accent)', marginTop: 4 }}>{ongoingTasks.length}</div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginTop: 4 }}>
            {ongoingTasks.length ? ongoingTasks.slice(0, 2).map((t) => t.name).join(', ') : 'None active right now'}
          </div>
        </div>
        <div className="card">
          <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Upcoming • Pending</div>
          <div style={{ fontSize: '1.65rem', fontWeight: 800, color: 'var(--info)', marginTop: 4 }}>
            {upcomingTasks.length}{' '}
            <span style={{ fontSize: '0.9rem', color: 'var(--text-secondary)' }}>({pendingCount} active)</span>
          </div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginTop: 4 }}>
            {upcomingTasks.length ? upcomingTasks.slice(0, 2).map((t) => t.name).join(', ') : 'No upcoming tasks'}
          </div>
        </div>
        <div className="card">
          <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Completed / Previous</div>
          <div style={{ fontSize: '1.65rem', fontWeight: 800, color: delayedCount ? 'var(--danger)' : 'var(--success)', marginTop: 4 }}>
            {completedCount}{' '}
            <span style={{ fontSize: '0.9rem', color: 'var(--text-secondary)' }}>
              ({productivityPct}%{delayedCount ? ` • ${delayedCount} delayed` : ''})
            </span>
          </div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginTop: 4 }}>
            {previousTasks.length ? previousTasks.slice(0, 2).map((t) => t.name).join(', ') : 'No previous tasks yet'}
          </div>
        </div>
      </div>

      {/* Pending Proposal Banner */}
      {proposal && proposal.status === 'pending' && (
        <ProposalBanner
          proposal={proposal}
          busy={busy}
          isOnline={isOnline}
          onApprove={handleApprove}
          onReject={handleReject}
        />
      )}

      {/* Ongoing, Upcoming & Previous Tasks Board with Full Task Info (Above Timetable) */}
      <div className="card" style={{ display: 'grid', gap: 14 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <div>
            <h3 style={{ margin: 0 }}>My Tasks Overview</h3>
            <p style={{ margin: '2px 0 0', fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
              View ongoing, upcoming, and previous tasks with full details
            </p>
          </div>

          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {(
              [
                { id: 'all', label: `All (${tasks.length})` },
                { id: 'ongoing', label: `Ongoing (${ongoingTasks.length})` },
                { id: 'upcoming', label: `Upcoming (${upcomingTasks.length})` },
                { id: 'previous', label: `Previous (${previousTasks.length})` },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                className={`btn btn-sm ${taskFilter === tab.id ? 'btn-primary' : 'btn-outline'}`}
                onClick={() => setTaskFilter(tab.id)}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        {tasks.length === 0 ? (
          <div style={{ padding: 16, textAlign: 'center', color: 'var(--text-muted)', display: 'grid', gap: 8, justifyItems: 'center' }}>
            <span>No tasks created yet. Open the Tasks tab to create your first task.</span>
            <button type="button" className="btn btn-outline btn-sm" onClick={() => onNavigate('tasks')}>
              Open Tasks
            </button>
          </div>
        ) : (
          <div style={{ display: 'grid', gap: 16 }}>
            {(taskFilter === 'all' || taskFilter === 'ongoing') && (
              <section aria-label="Ongoing Tasks" style={{ display: 'grid', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <Play size={16} color="var(--accent)" />
                  <h4 style={{ margin: 0, fontSize: '0.98rem' }}>Ongoing Tasks ({ongoingTasks.length})</h4>
                </div>
                {ongoingTasks.length === 0 ? (
                  <div style={{ fontSize: '0.84rem', color: 'var(--text-muted)', padding: '6px 0' }}>
                    No ongoing tasks right now. Click Start on any upcoming task or timetable block to begin.
                  </div>
                ) : (
                  <div className="grid-2">{ongoingTasks.map((t) => renderTaskCard(t, 'Ongoing'))}</div>
                )}
              </section>
            )}

            {(taskFilter === 'all' || taskFilter === 'upcoming') && (
              <section aria-label="Upcoming Tasks" style={{ display: 'grid', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <Calendar size={16} color="var(--info)" />
                  <h4 style={{ margin: 0, fontSize: '0.98rem' }}>Upcoming Tasks ({upcomingTasks.length})</h4>
                </div>
                {upcomingTasks.length === 0 ? (
                  <div style={{ fontSize: '0.84rem', color: 'var(--text-muted)', padding: '6px 0' }}>
                    No upcoming tasks queued.
                  </div>
                ) : (
                  <div className="grid-2">{upcomingTasks.map((t) => renderTaskCard(t, 'Upcoming'))}</div>
                )}
              </section>
            )}

            {(taskFilter === 'all' || taskFilter === 'previous') && (
              <section aria-label="Previous Tasks" style={{ display: 'grid', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <History size={16} color="var(--success)" />
                  <h4 style={{ margin: 0, fontSize: '0.98rem' }}>Previous Tasks ({previousTasks.length})</h4>
                </div>
                {previousTasks.length === 0 ? (
                  <div style={{ fontSize: '0.84rem', color: 'var(--text-muted)', padding: '6px 0' }}>
                    No completed or past tasks yet.
                  </div>
                ) : (
                  <div className="grid-2">{previousTasks.map((t) => renderTaskCard(t, 'Previous'))}</div>
                )}
              </section>
            )}
          </div>
        )}
      </div>

      {/* Daily / Weekly Generated Timetable */}
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: 16 }}>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
            <button
              type="button"
              className={`btn btn-sm ${viewMode === 'daily' ? 'btn-primary' : 'btn-outline'}`}
              onClick={() => setViewMode('daily')}
            >
              <Clock size={15} /> Daily Timetable
            </button>
            <button
              type="button"
              className={`btn btn-sm ${viewMode === 'weekly' ? 'btn-primary' : 'btn-outline'}`}
              onClick={() => setViewMode('weekly')}
            >
              <Calendar size={15} /> Mon–Sun Weekly
            </button>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <button
              type="button"
              className="btn btn-outline btn-sm"
              onClick={() => shiftDate(viewMode === 'weekly' ? -7 : -1)}
              aria-label="Previous"
            >
              <ChevronLeft size={16} />
            </button>
            <input
              type="date"
              className="input"
              style={{ width: 'auto', padding: '6px 10px' }}
              value={selectedDate}
              onChange={(e) => setSelectedDate(e.target.value)}
              aria-label="Select schedule date"
            />
            <button
              type="button"
              className="btn btn-outline btn-sm"
              onClick={() => shiftDate(viewMode === 'weekly' ? 7 : 1)}
              aria-label="Next"
            >
              <ChevronRight size={16} />
            </button>
          </div>
        </div>

        {loading ? (
          <p style={{ color: 'var(--text-muted)' }}>Loading timetable...</p>
        ) : viewMode === 'daily' ? (
          <div style={{ display: 'grid', gap: 12 }}>
            {/* Generated Daily Timetable Preview (if pending proposal exists) */}
            {proposal && proposal.status === 'pending' && (
              <div
                style={{
                  padding: 14,
                  borderRadius: 12,
                  background: 'var(--bg-subtle)',
                  border: '1px dashed var(--accent)',
                  display: 'grid',
                  gap: 10,
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <Sparkles size={16} color="var(--accent)" />
                    <strong>Generated Daily Timetable Preview ({selectedDate})</strong>
                    <span className="badge badge-in_progress">Awaiting Approval</span>
                  </div>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <button
                      type="button"
                      className="btn btn-success btn-sm"
                      disabled={busy || !isOnline}
                      onClick={() => handleApprove(proposal.proposal_id)}
                    >
                      Approve &amp; Apply
                    </button>
                    <button
                      type="button"
                      className="btn btn-outline btn-sm"
                      disabled={busy}
                      onClick={() => handleReject(proposal.proposal_id)}
                    >
                      Dismiss
                    </button>
                  </div>
                </div>
                {generatedPreviewForDay.length === 0 ? (
                  <div style={{ fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
                    No sessions generated for {selectedDate} in this proposal (check upcoming dates or deadline window).
                  </div>
                ) : (
                  <div style={{ display: 'grid', gap: 8 }}>
                    {generatedPreviewForDay.map((ps) => {
                      const linked = tasks.find((t) => t.id === ps.task_id);
                      return (
                        <div
                          key={ps.id}
                          style={{
                            padding: '10px 12px',
                            borderRadius: 10,
                            background: 'var(--bg-surface)',
                            border: '1px solid var(--border-color)',
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'center',
                            gap: 10,
                            flexWrap: 'wrap',
                          }}
                        >
                          <div>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                              <strong>{ps.task_name}</strong>
                              {linked && (
                                <span className="badge" style={{ background: 'var(--bg-subtle)' }}>
                                  P{linked.priority} • {linked.category}
                                </span>
                              )}
                            </div>
                            <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: 2 }}>
                              {fmtLocal(ps.start_at)} – {fmtLocal(ps.end_at)} ({ps.planned_minutes} min)
                              {ps.reasons.length > 0 ? ` • ${ps.reasons.join(', ')}` : ''}
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            {/* Approved Chronological Daily Timetable */}
            {chronologicalItems.length === 0 ? (
              <div style={{ padding: 20, textAlign: 'center', color: 'var(--text-muted)', display: 'grid', gap: 10, justifyItems: 'center' }}>
                <div>
                  {tasks.length === 0
                    ? 'No tasks added yet. Open the Tasks tab to get started!'
                    : 'No approved sessions in your daily timetable for this date yet.'}
                </div>
                {tasks.length > 0 && (!proposal || proposal.status !== 'pending') && (
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={busy || !isOnline}
                    onClick={handleGenerateProposal}
                  >
                    <Sparkles size={14} /> Generate Daily Timetable
                  </button>
                )}
              </div>
            ) : (
              chronologicalItems.map((item) => {
                if (item.kind === 'fixed') {
                  const fc = item.fc;
                  return (
                    <div
                      key={`fc-${fc.id}`}
                      style={{
                        padding: '12px 14px',
                        borderRadius: 12,
                        background: 'var(--bg-subtle)',
                        borderLeft: '4px solid var(--text-muted)',
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        gap: 10,
                      }}
                    >
                      <div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                          <Lock size={14} />
                          <strong>{fc.title}</strong>
                          <span className="badge" style={{ background: 'var(--bg-surface)' }}>Fixed Commitment</span>
                        </div>
                        <div style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', marginTop: 2 }}>
                          {fmtLocal(fc.local_start)} – {fmtLocal(fc.local_end)}
                        </div>
                      </div>
                    </div>
                  );
                }

                const sess = item.sess;
                const linkedTask = tasks.find((t) => t.id === sess.task_id);
                const startMs = new Date(sess.local_start).getTime();
                const endMs = new Date(sess.local_end).getTime();
                const timingPhase =
                  sess.status === 'completed' || sess.status === 'skipped'
                    ? sess.status
                    : startMs <= nowMs && nowMs <= endMs
                      ? 'ongoing now'
                      : startMs > nowMs
                        ? 'upcoming'
                        : 'past slot';

                return (
                  <div
                    key={sess.id}
                    style={{
                      padding: '14px 16px',
                      borderRadius: 12,
                      border: '1px solid var(--border-color)',
                      borderLeft: `4px solid ${timingPhase === 'ongoing now' ? 'var(--success)' : 'var(--accent)'}`,
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: 12,
                      flexWrap: 'wrap',
                    }}
                  >
                    <div style={{ minWidth: 220, flex: 1 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <button
                          type="button"
                          onClick={() => sess.task_id && onInspectTask(sess.task_id)}
                          style={{
                            background: 'none',
                            border: 'none',
                            padding: 0,
                            color: 'var(--text-primary)',
                            fontWeight: 700,
                            fontSize: '0.98rem',
                            cursor: 'pointer',
                            textDecoration: 'underline',
                          }}
                        >
                          {sess.task_name}
                        </button>
                        <span className={`badge badge-${sess.status === 'planned' ? 'pending' : sess.status}`}>
                          {sess.status.replace('_', ' ')}
                        </span>
                        <span className="badge" style={{ background: 'var(--bg-subtle)' }}>
                          {timingPhase}
                        </span>
                        <span className="badge" style={{ background: 'var(--bg-subtle)' }}>
                          P{sess.priority} • {sess.category}
                        </span>
                      </div>
                      {linkedTask?.description && (
                        <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: 3 }}>
                          {linkedTask.description}
                        </div>
                      )}
                      <div style={{ fontSize: '0.84rem', color: 'var(--text-secondary)', marginTop: 4, display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                        <span>
                          <Clock size={13} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                          {fmtLocal(sess.local_start)} – {fmtLocal(sess.local_end)} ({sess.planned_minutes} min)
                        </span>
                        {linkedTask && (
                          <span>
                            Progress: {linkedTask.progress_percent}% • Due {linkedTask.deadline}
                          </span>
                        )}
                        <span>
                          <BellRing size={13} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                          Reminder active
                        </span>
                      </div>
                    </div>

                    {sess.task_id && sess.status !== 'completed' && sess.status !== 'skipped' && (
                      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        {linkedTask?.timer_started_at ? (
                          <button
                            type="button"
                            className="btn btn-outline btn-sm"
                            disabled={busy}
                            onClick={() => handleSessionAction(sess.task_id!, sess.id, 'pause')}
                          >
                            <Pause size={13} /> Pause
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            disabled={busy}
                            onClick={() => handleSessionAction(sess.task_id!, sess.id, 'start')}
                          >
                            <Play size={13} /> Start
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn btn-outline btn-sm"
                          disabled={busy}
                          onClick={() => handleSessionAction(sess.task_id!, sess.id, 'delay')}
                        >
                          Delay +30m
                        </button>
                        <button
                          type="button"
                          className="btn btn-outline btn-sm"
                          disabled={busy}
                          onClick={() => handleSessionAction(sess.task_id!, sess.id, 'skip')}
                        >
                          <SkipForward size={13} /> Skip
                        </button>
                        {linkedTask && (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => onEditTask(linkedTask)}
                          >
                            Edit
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        ) : (
          /* Monday-Sunday Weekly View */
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 10 }}>
            {weekly?.days.map((d) => (
              <div key={d.date} className="card" style={{ padding: 12 }}>
                <div style={{ fontWeight: 700, fontSize: '0.88rem', marginBottom: 8, borderBottom: '1px solid var(--border-color)', paddingBottom: 6 }}>
                  {parseLocalDate(d.date).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })}
                </div>
                {d.fixed_commitments.map((fc) => (
                  <div key={fc.id} style={{ fontSize: '0.74rem', background: 'var(--bg-subtle)', padding: '5px 7px', borderRadius: 6, marginBottom: 6 }}>
                    <strong>{fc.title}</strong>
                    <div>{fmtLocal(fc.local_start)} – {fmtLocal(fc.local_end)}</div>
                  </div>
                ))}
                {d.sessions.length === 0 && d.fixed_commitments.length === 0 ? (
                  <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>No sessions</div>
                ) : (
                  d.sessions.map((s) => (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => s.task_id && onInspectTask(s.task_id)}
                      style={{
                        width: '100%',
                        textAlign: 'left',
                        border: '1px solid var(--border-color)',
                        background: 'var(--bg-page)',
                        borderRadius: 8,
                        padding: '6px 8px',
                        marginBottom: 6,
                        cursor: 'pointer',
                        color: 'var(--text-primary)',
                      }}
                    >
                      <div style={{ fontWeight: 700, fontSize: '0.78rem' }}>{s.task_name}</div>
                      <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
                        {fmtLocal(s.local_start)} ({s.planned_minutes}m)
                      </div>
                      <span className={`badge badge-${s.status === 'planned' ? 'pending' : s.status}`} style={{ marginTop: 3 }}>
                        {s.status}
                      </span>
                    </button>
                  ))
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
