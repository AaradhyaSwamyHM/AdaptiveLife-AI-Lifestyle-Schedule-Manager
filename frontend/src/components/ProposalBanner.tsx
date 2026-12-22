import React from 'react';
import { AlertTriangle, ArrowRight, CheckCircle2, Sparkles, XCircle } from 'lucide-react';
import type { ScheduleProposal } from '../types';

interface Props {
  proposal: ScheduleProposal;
  busy?: boolean;
  isOnline: boolean;
  onApprove: (proposalId: string) => void;
  onReject: (proposalId: string) => void;
}

function fmtTime(iso: string | null): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleString([], {
    weekday: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export const ProposalBanner: React.FC<Props> = ({
  proposal,
  busy = false,
  isOnline,
  onApprove,
  onReject,
}) => {
  return (
    <div
      className="card"
      style={{
        border: '2px solid var(--accent)',
        background: 'var(--bg-surface)',
        marginBottom: 18,
      }}
      role="region"
      aria-label="Adaptive Schedule Proposal"
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
            <Sparkles size={18} color="var(--accent)" />
            <strong style={{ fontSize: '1rem' }}>Proposed Adaptive Schedule Update</strong>
            <span className="badge badge-in_progress">v{proposal.based_on_version} Pending Approval</span>
          </div>
          <p style={{ margin: 0, fontSize: '0.88rem', color: 'var(--text-secondary)' }}>
            Trigger: {proposal.trigger_reason || proposal.reason_summary}. Your existing approved schedule remains active until you approve.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button
            type="button"
            className="btn btn-success btn-sm"
            disabled={busy || !isOnline}
            onClick={() => onApprove(proposal.proposal_id)}
            title={!isOnline ? 'Reconnect to approve schedule changes' : 'Apply proposed schedule'}
          >
            <CheckCircle2 size={16} />
            Approve
          </button>
          <button
            type="button"
            className="btn btn-outline btn-sm"
            disabled={busy}
            onClick={() => onReject(proposal.proposal_id)}
          >
            <XCircle size={16} />
            Reject
          </button>
        </div>
      </div>

      {proposal.changes.length > 0 && (
        <div style={{ marginTop: 12, display: 'grid', gap: 8 }}>
          {proposal.changes.slice(0, 6).map((ch, idx) => (
            <div
              key={`${ch.task_id}-${idx}`}
              style={{
                background: 'var(--bg-subtle)',
                padding: '9px 12px',
                borderRadius: 10,
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: 10,
                flexWrap: 'wrap',
                fontSize: '0.84rem',
              }}
            >
              <div>
                <strong>{ch.task_name}</strong>
                <div style={{ color: 'var(--text-muted)', fontSize: '0.78rem' }}>{ch.reason}</div>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600 }}>
                <span>{fmtTime(ch.old_start)}</span>
                <ArrowRight size={14} />
                <span style={{ color: 'var(--accent)' }}>{fmtTime(ch.new_start)}</span>
              </div>
            </div>
          ))}
        </div>
      )}

      {proposal.unallocated_minutes > 0 && (
        <div
          style={{
            marginTop: 12,
            padding: '10px 12px',
            borderRadius: 10,
            background: 'var(--warning-bg)',
            color: 'var(--warning)',
            fontSize: '0.84rem',
            display: 'flex',
            gap: 8,
            alignItems: 'flex-start',
          }}
        >
          <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <strong>{proposal.unallocated_minutes} min could not be fitted before deadline.</strong>
            {proposal.unallocated_work.map((u) => (
              <div key={u.task_id}>
                {u.task_name}: {u.unallocated_minutes} min unallocated ({u.reason} Suggested next date: {u.suggested_next_date}).
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
