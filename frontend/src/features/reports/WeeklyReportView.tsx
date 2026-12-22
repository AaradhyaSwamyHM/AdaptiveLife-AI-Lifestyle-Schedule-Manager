import React from 'react';
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Lightbulb,
  Target,
  TrendingUp,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { WeeklyReportResponse } from '../../types';

interface Props {
  report: WeeklyReportResponse;
  onShiftWeek: (deltaDays: number) => void;
  weekOffset?: number;
  isLoading?: boolean;
  onResetCurrentWeek?: () => void;
}

const DIST_COLORS = ['#15803d', '#86efac', '#f97316'];

function getWeekLabel(weekOffset: number): string {
  if (weekOffset === 0) return 'Weekly';
  if (weekOffset === -1) return 'Previous Week';
  if (weekOffset === 1) return 'Next Week';
  if (weekOffset < -1) return `${Math.abs(weekOffset)} Weeks Ago`;
  return `In ${weekOffset} Weeks`;
}

export const WeeklyReportView: React.FC<Props> = ({
  report,
  onShiftWeek,
  weekOffset = 0,
  isLoading = false,
  onResetCurrentWeek,
}) => {
  const distData = [
    { name: 'Completed', value: report.task_distribution.completed },
    { name: 'Pending', value: report.task_distribution.pending },
    { name: 'Delayed', value: report.task_distribution.delayed },
  ].filter((d) => d.value > 0);

  const pieFallback =
    distData.length > 0 ? distData : [{ name: 'No Tasks', value: 1 }];

  return (
    <section className="weekly-report-surface" aria-label="Weekly Productivity Report">
      {/* Header row reproducing Synopsis PDF p.18 */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 16 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: '1.35rem', color: '#14532d' }}>Weekly Productivity Report</h2>
          <div style={{ fontSize: '0.86rem', color: '#166534', marginTop: 2 }}>{report.date_range_label}</div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          {weekOffset !== 0 && onResetCurrentWeek && (
            <button
              type="button"
              className="btn btn-sm"
              style={{ background: '#ffffff', color: '#15803d', borderColor: '#86efac', fontSize: '0.78rem' }}
              disabled={isLoading}
              onClick={onResetCurrentWeek}
            >
              This Week
            </button>
          )}
          <button
            type="button"
            className="btn btn-sm"
            style={{ background: '#dcfce7', color: '#14532d', borderColor: '#86efac' }}
            disabled={isLoading}
            onClick={() => onShiftWeek(-7)}
            aria-label="Previous week"
            title="Previous week"
          >
            <ChevronLeft size={16} />
          </button>
          <span
            style={{
              padding: '6px 12px',
              borderRadius: 8,
              background: '#f0fdf4',
              border: '1px solid #bbf7d0',
              fontWeight: 700,
              fontSize: '0.84rem',
              minWidth: 92,
              textAlign: 'center',
              opacity: isLoading ? 0.6 : 1,
            }}
          >
            {isLoading ? 'Loading...' : getWeekLabel(weekOffset)}
          </span>
          <button
            type="button"
            className="btn btn-sm"
            style={{ background: '#dcfce7', color: '#14532d', borderColor: '#86efac' }}
            disabled={isLoading}
            onClick={() => onShiftWeek(7)}
            aria-label="Next week"
            title="Next week"
          >
            <ChevronRight size={16} />
          </button>
        </div>
      </div>

      {/* 4 KPI Cards */}
      <div className="grid-4" style={{ marginBottom: 16 }}>
        <div className="weekly-kpi-card">
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.8rem', fontWeight: 700 }}>
            <CheckCircle2 size={16} color="#15803d" /> Tasks Completed
          </div>
          <div style={{ fontSize: '1.45rem', fontWeight: 800, marginTop: 6 }}>
            {report.kpis.tasks_completed.count}{' '}
            <span style={{ fontSize: '0.92rem', fontWeight: 600 }}>({report.kpis.tasks_completed.percent}%)</span>
          </div>
        </div>

        <div className="weekly-kpi-card">
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.8rem', fontWeight: 700 }}>
            <Clock size={16} color="#ca8a04" /> Tasks Pending
          </div>
          <div style={{ fontSize: '1.45rem', fontWeight: 800, marginTop: 6 }}>
            {report.kpis.tasks_pending.count}{' '}
            <span style={{ fontSize: '0.92rem', fontWeight: 600 }}>({report.kpis.tasks_pending.percent}%)</span>
          </div>
        </div>

        <div className="weekly-kpi-card">
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.8rem', fontWeight: 700 }}>
            <AlertTriangle size={16} color="#ea580c" /> Tasks Delayed
          </div>
          <div style={{ fontSize: '1.45rem', fontWeight: 800, marginTop: 6 }}>
            {report.kpis.tasks_delayed.count}{' '}
            <span style={{ fontSize: '0.92rem', fontWeight: 600 }}>({report.kpis.tasks_delayed.percent}%)</span>
          </div>
        </div>

        <div className="weekly-kpi-card">
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.8rem', fontWeight: 700 }}>
            <Target size={16} color="#15803d" /> Goal Progress
          </div>
          <div style={{ fontSize: '1.45rem', fontWeight: 800, marginTop: 6 }}>
            {report.kpis.goal_progress.percent}%{' '}
            <span style={{ fontSize: '0.86rem', color: report.kpis.goal_progress.delta_percent >= 0 ? '#15803d' : '#dc2626' }}>
              {report.kpis.goal_progress.delta_percent >= 0 ? '↑' : '↓'} {Math.abs(report.kpis.goal_progress.delta_percent)}%
            </span>
          </div>
        </div>
      </div>

      {/* Middle Row: Daily Completion BarChart + Task Distribution Donut */}
      <div className="grid-2" style={{ marginBottom: 16 }}>
        <div className="weekly-panel">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
            <BarChart3 size={17} color="#15803d" />
            <strong>Daily Task Completion</strong>
          </div>
          <div style={{ fontSize: '0.78rem', color: '#4d7c0f', marginBottom: 10 }}>
            Percentage of scheduled items completed each day (Mon–Sun)
          </div>
          <div style={{ width: '100%', height: 220 }}>
            <ResponsiveContainer>
              <BarChart data={report.daily_completion}>
                <CartesianGrid strokeDasharray="3 3" stroke="#dcfce7" />
                <XAxis dataKey="day" stroke="#166534" fontSize={12} />
                <YAxis domain={[0, 100]} stroke="#166534" fontSize={12} unit="%" />
                <Tooltip
                  formatter={(value: number, _name: string, item: { payload?: { completed?: number; total?: number; date?: string } }) => {
                    const p = item?.payload;
                    return [`${value}% (${p?.completed ?? 0}/${p?.total ?? 0} done)`, p?.date || 'Completion'];
                  }}
                />
                <Bar dataKey="percent" fill="#22c55e" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="weekly-panel">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
            <Target size={17} color="#15803d" />
            <strong>Task Distribution</strong>
          </div>
          <div style={{ fontSize: '0.78rem', color: '#4d7c0f', marginBottom: 10 }}>
            Overview of task status for the week ({report.task_distribution.total} total)
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 16, flexWrap: 'wrap' }}>
            <div style={{ width: 190, height: 190, position: 'relative' }}>
              <ResponsiveContainer>
                <PieChart>
                  <Pie
                    data={pieFallback}
                    dataKey="value"
                    nameKey="name"
                    innerRadius={52}
                    outerRadius={80}
                    paddingAngle={2}
                  >
                    {pieFallback.map((entry, index) => (
                      <Cell
                        key={entry.name}
                        fill={
                          distData.length === 0
                            ? '#e2e8f0'
                            : DIST_COLORS[index % DIST_COLORS.length]
                        }
                      />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
              <div
                style={{
                  position: 'absolute',
                  inset: 0,
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  justifyContent: 'center',
                  pointerEvents: 'none',
                }}
              >
                <strong style={{ fontSize: '1.35rem' }}>{report.task_distribution.total}</strong>
                <span style={{ fontSize: '0.72rem' }}>Tasks</span>
              </div>
            </div>
            <div style={{ display: 'grid', gap: 8, fontSize: '0.86rem' }}>
              <div>
                <span style={{ display: 'inline-block', width: 10, height: 10, borderRadius: 3, background: '#15803d', marginRight: 8 }} />
                Completed — {report.task_distribution.completed} ({report.kpis.tasks_completed.percent}%)
              </div>
              <div>
                <span style={{ display: 'inline-block', width: 10, height: 10, borderRadius: 3, background: '#86efac', marginRight: 8 }} />
                Pending — {report.task_distribution.pending} ({report.kpis.tasks_pending.percent}%)
              </div>
              <div>
                <span style={{ display: 'inline-block', width: 10, height: 10, borderRadius: 3, background: '#f97316', marginRight: 8 }} />
                Delayed — {report.task_distribution.delayed} ({report.kpis.tasks_delayed.percent}%)
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Bottom Row: Weekly Trend + Key Insights + Top Productive Time Slots */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 16 }}>
        <div className="weekly-panel">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
            <TrendingUp size={17} color="#15803d" />
            <strong>Weekly Productivity Trend</strong>
          </div>
          <div style={{ width: '100%', height: 180 }}>
            <ResponsiveContainer>
              <LineChart data={report.weekly_productivity_trend}>
                <CartesianGrid strokeDasharray="3 3" stroke="#dcfce7" />
                <XAxis dataKey="label" stroke="#166534" fontSize={12} />
                <YAxis domain={[0, 100]} stroke="#166534" fontSize={12} unit="%" />
                <Tooltip
                  formatter={(value: number, _name: string, item: { payload?: { week_start?: string } }) => [
                    `${value}%`,
                    item?.payload?.week_start ? `Week of ${item.payload.week_start}` : 'Goal Progress',
                  ]}
                />
                <Line type="monotone" dataKey="percent" stroke="#15803d" strokeWidth={3} dot={{ r: 4 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="weekly-panel">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
            <Lightbulb size={17} color="#15803d" />
            <strong>Key Insights</strong>
          </div>
          <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 8, fontSize: '0.85rem' }}>
            {report.key_insights.map((ins, i) => (
              <li key={i}>{ins}</li>
            ))}
          </ul>
          <div style={{ marginTop: 12, paddingTop: 10, borderTop: '1px solid #dcfce7', fontSize: '0.78rem', color: '#166534' }}>
            Schedule Adherence: <strong>{report.evaluation_metrics.schedule_adherence}%</strong> • Task-Overrun Rate:{' '}
            <strong>{report.evaluation_metrics.task_overrun_rate}%</strong>
          </div>
        </div>

        <div className="weekly-panel">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
            <Clock size={17} color="#15803d" />
            <strong>Top Productive Time Slots</strong>
          </div>
          <div style={{ display: 'grid', gap: 10 }}>
            {report.top_productive_time_slots.map((slot) => (
              <div key={slot.bucket}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.82rem', marginBottom: 4 }}>
                  <span>{slot.label}</span>
                  <strong>{slot.sample_count > 0 ? `${slot.completion_rate}%` : 'No data yet'}</strong>
                </div>
                <div style={{ height: 8, borderRadius: 99, background: '#dcfce7', overflow: 'hidden' }}>
                  <div style={{ width: `${slot.completion_rate}%`, height: '100%', background: '#16a34a' }} />
                </div>
              </div>
            ))}
          </div>
          <div style={{ marginTop: 10, fontSize: '0.74rem', color: '#4d7c0f' }}>
            Learning evidence: {report.learning_evidence.evidence_count} session(s)
            {report.learning_evidence.evidence_window_start
              ? ` since ${new Date(report.learning_evidence.evidence_window_start).toLocaleDateString()}`
              : ''}
          </div>
        </div>
      </div>
    </section>
  );
};
