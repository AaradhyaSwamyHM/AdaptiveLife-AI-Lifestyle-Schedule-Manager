import React, { useMemo, useState } from 'react';
import { Bell, Check, Clock, X } from 'lucide-react';
import { api } from '../services/api';
import type { AppNotification } from '../types';

interface Props {
  notifications: AppNotification[];
  onClose: () => void;
  onRefresh: () => void;
  onNavigateToTask?: (taskId: string) => void;
}

export const NotificationCentreModal: React.FC<Props> = ({
  notifications,
  onClose,
  onRefresh,
  onNavigateToTask,
}) => {
  const [filter, setFilter] = useState<'all' | 'unread'>('all');

  const filtered = useMemo(() => {
    return notifications.filter((n) => {
      if (n.status === 'dismissed') return false;
      if (filter === 'unread') return !n.read_at && n.status !== 'read';
      return true;
    });
  }, [notifications, filter]);

  const grouped = useMemo(() => {
    const todayStr = new Date().toDateString();
    const yest = new Date();
    yest.setDate(yest.getDate() - 1);
    const yestStr = yest.toDateString();

    const groups: Record<'Today' | 'Yesterday' | 'Earlier', AppNotification[]> = {
      Today: [],
      Yesterday: [],
      Earlier: [],
    };
    for (const item of filtered) {
      const dStr = new Date(item.scheduled_for).toDateString();
      if (dStr === todayStr) groups.Today.push(item);
      else if (dStr === yestStr) groups.Yesterday.push(item);
      else groups.Earlier.push(item);
    }
    return groups;
  }, [filtered]);

  const handleAction = async (id: string, action: 'read' | 'unread' | 'dismiss' | 'snooze') => {
    await api.updateNotification(id, action, action === 'snooze' ? 10 : undefined);
    onRefresh();
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Notification Centre">
      <div className="modal-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Bell size={18} color="var(--accent)" />
            <h2 style={{ margin: 0, fontSize: '1.1rem' }}>Notification Centre</h2>
          </div>
          <button type="button" className="btn btn-outline btn-sm" onClick={onClose} aria-label="Close notifications">
            <X size={16} />
          </button>
        </div>

        <div style={{ display: 'flex', gap: 8, marginBottom: 14 }}>
          <button
            type="button"
            className={`btn btn-sm ${filter === 'all' ? 'btn-primary' : 'btn-outline'}`}
            onClick={() => setFilter('all')}
          >
            All
          </button>
          <button
            type="button"
            className={`btn btn-sm ${filter === 'unread' ? 'btn-primary' : 'btn-outline'}`}
            onClick={() => setFilter('unread')}
          >
            Unread
          </button>
        </div>

        {filtered.length === 0 ? (
          <div className="card" style={{ textAlign: 'center', color: 'var(--text-muted)' }}>
            No notifications right now. You are all caught up!
          </div>
        ) : (
          <div style={{ display: 'grid', gap: 14 }}>
            {(['Today', 'Yesterday', 'Earlier'] as const).map((groupName) => {
              const items = grouped[groupName];
              if (items.length === 0) return null;
              return (
                <div key={groupName}>
                  <div style={{ fontSize: '0.78rem', fontWeight: 700, color: 'var(--text-muted)', marginBottom: 6 }}>
                    {groupName}
                  </div>
                  <div style={{ display: 'grid', gap: 8 }}>
                    {items.map((n) => (
                      <div
                        key={n.id}
                        className="card"
                        style={{
                          padding: 12,
                          borderLeft: n.read_at ? '3px solid var(--border-color)' : '4px solid var(--accent)',
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                          <strong style={{ fontSize: '0.9rem' }}>{n.title}</strong>
                          <span style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>
                            {new Date(n.scheduled_for).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                          </span>
                        </div>
                        <p style={{ margin: '4px 0 10px', fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
                          {n.body}
                        </p>
                        {/* Max 3 actions per notification (PRD 13.2) */}
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                          {n.task_id && onNavigateToTask && (
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              onClick={() => {
                                onNavigateToTask(n.task_id!);
                                onClose();
                              }}
                            >
                              View Task
                            </button>
                          )}
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => handleAction(n.id, 'snooze')}
                          >
                            <Clock size={13} /> Snooze 10m
                          </button>
                          <button
                            type="button"
                            className="btn btn-outline btn-sm"
                            onClick={() => handleAction(n.id, n.read_at ? 'unread' : 'read')}
                          >
                            <Check size={13} /> {n.read_at ? 'Unread' : 'Mark Read'}
                          </button>
                          <button
                            type="button"
                            className="btn btn-outline btn-sm"
                            onClick={() => handleAction(n.id, 'dismiss')}
                          >
                            Dismiss
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
