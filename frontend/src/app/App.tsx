import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Bell,
  Bot,
  CalendarDays,
  ListPlus,
  UserCircle,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { AuthProvider, useAuth } from './AuthContext';
import { NotificationCentreModal } from '../components/NotificationCentreModal';
import { NotificationGate } from '../components/NotificationGate';
import { TaskDetailModal } from '../components/TaskDetailModal';
import { AuthScreen } from '../features/auth/AuthScreen';
import { ChatbotPage } from '../features/chatbot/ChatbotPage';
import { ProfilePage } from '../features/profile/ProfilePage';
import { ProgressPage } from '../features/progress/ProgressPage';
import { TasksPage } from '../features/tasks/TasksPage';
import { HomeSchedulePage } from '../features/timetable/HomeSchedulePage';
import {
  getNotificationPermissionState,
  syncPushSubscription,
  type PermissionState,
} from '../pwa/pushNotifications';
import { api } from '../services/api';
import type { AppNotification, NavTab, Task } from '../types';

const NAV_ITEMS: Array<{ id: NavTab; label: string; shortLabel: string; icon: React.ComponentType<{ size?: number | string }> }> = [
  { id: 'home', label: 'Home — My Daily Schedule', shortLabel: 'Home', icon: CalendarDays },
  { id: 'progress', label: 'Real-time Progress', shortLabel: 'Progress', icon: Activity },
  { id: 'chatbot', label: 'TARS', shortLabel: 'TARS', icon: Bot },
  { id: 'tasks', label: 'Add / Modify Task', shortLabel: 'Tasks', icon: ListPlus },
  { id: 'profile', label: 'Profile', shortLabel: 'Profile', icon: UserCircle },
];

const Shell: React.FC = () => {
  const { userId, profile, loading, isOnline, queuedCount, lastSyncedAt, syncNotice, clearSyncNotice, logout } = useAuth();
  const [activeTab, setActiveTab] = useState<NavTab>('home');
  const [editingTask, setEditingTask] = useState<Task | null>(null);
  const [inspectTaskId, setInspectTaskId] = useState<string | null>(() => {
    try {
      return new URLSearchParams(window.location.search).get('task');
    } catch {
      return null;
    }
  });
  const [notifications, setNotifications] = useState<AppNotification[]>([]);
  const [unreadCount, setUnreadCount] = useState<number>(0);
  const [showNotifications, setShowNotifications] = useState(false);
  const [notifPermission, setNotifPermission] = useState<PermissionState>(() => getNotificationPermissionState());

  const loadNotifications = useCallback(async () => {
    if (!userId) return;
    try {
      const res = await api.listNotifications();
      setNotifications(res.items);
      setUnreadCount(res.unread_count);
    } catch {
      // ignore when offline
    }
  }, [userId]);

  useEffect(() => {
    loadNotifications();
    const timer = window.setInterval(loadNotifications, 60000);
    return () => window.clearInterval(timer);
  }, [loadNotifications]);

  // Keep push subscription synced and re-check mandatory permission on focus
  useEffect(() => {
    if (!userId || !profile) return;
    if (notifPermission === 'granted') {
      void syncPushSubscription();
    }
    const handleFocusOrVisibility = () => {
      const next = getNotificationPermissionState();
      setNotifPermission(next);
      if (next === 'granted') {
        void syncPushSubscription();
        void loadNotifications();
      }
    };
    window.addEventListener('focus', handleFocusOrVisibility);
    document.addEventListener('visibilitychange', handleFocusOrVisibility);
    return () => {
      window.removeEventListener('focus', handleFocusOrVisibility);
      document.removeEventListener('visibilitychange', handleFocusOrVisibility);
    };
  }, [userId, profile, notifPermission, loadNotifications]);

  // Handle Service Worker notification clicks and rotated push subscriptions
  useEffect(() => {
    if (typeof navigator === 'undefined' || !('serviceWorker' in navigator)) return;
    const onSwMessage = (event: MessageEvent) => {
      if (event.data?.type === 'NAVIGATE_TASK' && event.data?.taskId) {
        setInspectTaskId(String(event.data.taskId));
        setShowNotifications(false);
        void loadNotifications();
      } else if (event.data?.type === 'PUSH_SUBSCRIPTION_CHANGED') {
        void syncPushSubscription();
      }
    };
    navigator.serviceWorker.addEventListener('message', onSwMessage);
    return () => navigator.serviceWorker.removeEventListener('message', onSwMessage);
  }, [loadNotifications]);

  if (loading) {
    return (
      <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <div className="card">Loading AdaptiveLife...</div>
      </div>
    );
  }

  if (!userId || !profile) {
    return <AuthScreen />;
  }

  // Compulsory Notification Gate: require notification permission on every supported browser/device
  if (notifPermission !== 'granted' && notifPermission !== 'unsupported') {
    return (
      <NotificationGate
        permission={notifPermission}
        onPermissionChange={setNotifPermission}
        onGranted={() => {
          setNotifPermission('granted');
          void syncPushSubscription();
          void loadNotifications();
        }}
        onSignOut={() => void logout('manual')}
      />
    );
  }

  return (
    <div className="app-shell">
      {/* Desktop Left Sidebar (PRD 6.1 exact order) */}
      <aside className="sidebar" aria-label="Main navigation">
        <div className="brand-box">
          <div className="brand-logo">AL</div>
          <div>
            <div className="brand-title">AdaptiveLife</div>
            <div className="brand-sub">AI Lifestyle &amp; Schedule</div>
          </div>
        </div>

        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${activeTab === item.id ? 'active' : ''}`}
              onClick={() => setActiveTab(item.id)}
            >
              <Icon size={18} />
              <span>{item.shortLabel === 'Home' ? 'Home' : item.label}</span>
            </button>
          );
        })}

        <div style={{ marginTop: 'auto', padding: 10, fontSize: '0.75rem', color: 'var(--text-muted)' }}>
          <div>Signed in as</div>
          <strong style={{ color: 'var(--text-primary)' }}>{profile.full_name || profile.email || 'User'}</strong>
        </div>
      </aside>

      <div className="main-area">
        {/* Topbar */}
        <header className="topbar">
          <h1 className="topbar-title">
            {NAV_ITEMS.find((n) => n.id === activeTab)?.label}
          </h1>

          <div className="topbar-actions">
            {(!isOnline || queuedCount > 0) && (
              <span
                className="badge"
                style={{
                  background: 'var(--warning-bg)',
                  color: 'var(--warning)',
                }}
              >
                {isOnline ? <Wifi size={13} /> : <WifiOff size={13} />}
                {isOnline ? `${queuedCount} pending sync` : `Offline${queuedCount > 0 ? ` • ${queuedCount} queued` : ''}`}
              </span>
            )}

            <button
              type="button"
              className="btn btn-outline btn-sm"
              onClick={() => setShowNotifications(true)}
              aria-label="Open Notification Centre"
            >
              <Bell size={16} />
              <span>Alerts</span>
              {unreadCount > 0 && (
                <span className="badge badge-delayed" style={{ padding: '1px 6px' }}>
                  {unreadCount}
                </span>
              )}
            </button>
          </div>
        </header>

        {/* Sync Banner */}
        {syncNotice && (
          <div
            style={{
              background: 'var(--info-bg)',
              color: 'var(--info)',
              padding: '10px 24px',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              fontSize: '0.86rem',
            }}
          >
            <span>{syncNotice}</span>
            <button type="button" className="btn btn-outline btn-sm" onClick={clearSyncNotice}>
              Dismiss
            </button>
          </div>
        )}

        {/* Offline Banner */}
        {!isOnline && (
          <div
            style={{
              background: 'var(--warning-bg)',
              color: 'var(--warning)',
              padding: '8px 24px',
              fontSize: '0.84rem',
            }}
          >
            Offline mode active: viewing last-synced cached data{lastSyncedAt ? ` (${new Date(lastSyncedAt).toLocaleTimeString()})` : ''}. Safe task edits are queued; live TARS voice and schedule approval require connection.
          </div>
        )}

        <main className="content-container">
          {activeTab === 'home' && (
            <HomeSchedulePage
              onNavigate={setActiveTab}
              onInspectTask={(tid) => setInspectTaskId(tid)}
              onEditTask={(task) => {
                setEditingTask(task);
                setActiveTab('tasks');
              }}
            />
          )}
          {activeTab === 'progress' && (
            <ProgressPage onInspectTask={(tid) => setInspectTaskId(tid)} />
          )}
          {activeTab === 'chatbot' && <ChatbotPage />}
          {activeTab === 'tasks' && (
            <TasksPage
              editingTask={editingTask}
              onClearEdit={() => setEditingTask(null)}
              onInspectTask={(tid) => setInspectTaskId(tid)}
            />
          )}
          {activeTab === 'profile' && <ProfilePage onNotificationsChanged={loadNotifications} />}
        </main>
      </div>

      {/* Mobile 5-item Bottom Navigation (PRD 6.1 exact order, Chatbot visually central) */}
      <nav className="bottom-nav" aria-label="Mobile navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const isCenter = item.id === 'chatbot';
          return (
            <button
              key={item.id}
              type="button"
              className={`bottom-nav-btn ${activeTab === item.id ? 'active' : ''} ${isCenter ? 'center-chat' : ''}`}
              onClick={() => setActiveTab(item.id)}
            >
              <Icon size={isCenter ? 22 : 19} />
              <span>{item.shortLabel}</span>
            </button>
          );
        })}
      </nav>

      {inspectTaskId && (
        <TaskDetailModal
          taskId={inspectTaskId}
          onClose={() => setInspectTaskId(null)}
          onUpdated={() => {
            loadNotifications();
          }}
        />
      )}

      {showNotifications && (
        <NotificationCentreModal
          notifications={notifications}
          onClose={() => setShowNotifications(false)}
          onRefresh={loadNotifications}
          onNavigateToTask={(tid) => setInspectTaskId(tid)}
        />
      )}
    </div>
  );
};

export const App: React.FC = () => (
  <AuthProvider>
    <Shell />
  </AuthProvider>
);

export default App;
