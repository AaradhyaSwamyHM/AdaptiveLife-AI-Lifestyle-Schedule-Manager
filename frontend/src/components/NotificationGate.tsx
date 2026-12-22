import React, { useState } from 'react';
import { BellRing, CheckCircle2, LogOut, RefreshCw, ShieldAlert, Smartphone } from 'lucide-react';
import {
  getNotificationPermissionState,
  isIosNonStandalone,
  requestNotificationPermissionAndSubscribe,
  type PermissionState,
} from '../pwa/pushNotifications';

interface Props {
  permission: PermissionState;
  onGranted: () => void;
  onPermissionChange: (state: PermissionState) => void;
  onSignOut: () => void;
}

export const NotificationGate: React.FC<Props> = ({
  permission,
  onGranted,
  onPermissionChange,
  onSignOut,
}) => {
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const iosNeedsInstall = isIosNonStandalone();

  const handleEnable = async () => {
    setBusy(true);
    setFeedback(null);
    try {
      const { permission: nextPerm, pushResult } = await requestNotificationPermissionAndSubscribe();
      onPermissionChange(nextPerm);
      if (nextPerm === 'granted') {
        if (!pushResult.ok && pushResult.error) {
          setFeedback(`Notifications enabled! (${pushResult.error})`);
        }
        onGranted();
      } else if (nextPerm === 'denied') {
        setFeedback('Notifications were blocked. Follow the steps below to allow them in your browser settings.');
      } else {
        setFeedback('Please click "Allow" when your browser asks for notification permission.');
      }
    } finally {
      setBusy(false);
    }
  };

  const handleRecheck = () => {
    const state = getNotificationPermissionState();
    onPermissionChange(state);
    if (state === 'granted') {
      onGranted();
    } else {
      setFeedback('Notifications are still not enabled. Please allow them in site settings and try again.');
    }
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 20,
        background: 'var(--bg-page)',
      }}
    >
      <div
        className="card"
        role="dialog"
        aria-modal="true"
        aria-label="Enable Notifications Required"
        style={{ maxWidth: 480, width: '100%', padding: 28, display: 'grid', gap: 18, textAlign: 'center' }}
      >
        <div
          style={{
            width: 64,
            height: 64,
            borderRadius: '50%',
            background: permission === 'denied' ? 'var(--danger-bg)' : 'var(--accent-soft)',
            color: permission === 'denied' ? 'var(--danger)' : 'var(--accent)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            margin: '0 auto',
          }}
        >
          {permission === 'denied' ? <ShieldAlert size={30} /> : <BellRing size={30} />}
        </div>

        <div>
          <h1 style={{ margin: 0, fontSize: '1.35rem' }}>
            {permission === 'denied' ? 'Notifications Are Blocked' : 'Enable Notifications to Continue'}
          </h1>
          <p style={{ margin: '8px 0 0', fontSize: '0.9rem', color: 'var(--text-secondary)', lineHeight: 1.5 }}>
            Smart reminders are the core of <strong>AdaptiveLife</strong>. Notifications are{' '}
            <strong>required</strong> to use the app so you receive task, timer, and deadline alerts{' '}
            <strong>even when the website or browser is closed</strong>.
          </p>
        </div>

        <div
          style={{
            textAlign: 'left',
            padding: 12,
            borderRadius: 10,
            background: 'var(--bg-subtle)',
            fontSize: '0.83rem',
            display: 'grid',
            gap: 6,
            color: 'var(--text-secondary)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <CheckCircle2 size={15} color="var(--success)" />
            <span>Upcoming task &amp; starting-now alerts on desktop &amp; mobile</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <CheckCircle2 size={15} color="var(--success)" />
            <span>Deadline approaching, overdue &amp; timer auto-complete alerts</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <CheckCircle2 size={15} color="var(--success)" />
            <span>Delivered in the background via Service Worker Web Push</span>
          </div>
        </div>

        {iosNeedsInstall && (
          <div
            style={{
              textAlign: 'left',
              padding: 12,
              borderRadius: 10,
              background: 'var(--warning-bg)',
              color: 'var(--warning)',
              fontSize: '0.82rem',
              display: 'flex',
              gap: 8,
              alignItems: 'flex-start',
            }}
          >
            <Smartphone size={18} style={{ flexShrink: 0, marginTop: 2 }} />
            <div>
              <strong>iPhone / iPad Required Step:</strong> Tap the browser <strong>Share</strong> icon →{' '}
              <strong>Add to Home Screen</strong>, then open <strong>AdaptiveLife</strong> from your Home Screen icon to
              enable closed-app push notifications (iOS 16.4+).
            </div>
          </div>
        )}

        {permission === 'denied' && (
          <div
            style={{
              textAlign: 'left',
              padding: 12,
              borderRadius: 10,
              background: 'var(--danger-bg)',
              color: 'var(--danger)',
              fontSize: '0.82rem',
              lineHeight: 1.5,
            }}
          >
            <strong>How to unblock notifications:</strong>
            <ul style={{ margin: '6px 0 0 18px', padding: 0 }}>
              <li>
                <strong>Chrome / Edge (Desktop):</strong> Click the lock/tune icon next to the URL → set{' '}
                <strong>Notifications</strong> to <strong>Allow</strong> → reload.
              </li>
              <li>
                <strong>Android Chrome:</strong> Site settings → <strong>Notifications</strong> → <strong>Allow</strong>.
              </li>
              <li>
                <strong>Firefox:</strong> Click the shield/lock icon → <strong>Permissions</strong> → remove block on
                Notifications.
              </li>
              <li>
                <strong>iOS PWA:</strong> Settings app → <strong>Notifications</strong> → <strong>AdaptiveLife</strong> →
                Allow Notifications.
              </li>
            </ul>
          </div>
        )}

        {feedback && (
          <div style={{ fontSize: '0.83rem', color: 'var(--text-secondary)' }}>{feedback}</div>
        )}

        <div style={{ display: 'grid', gap: 10 }}>
          {permission !== 'denied' ? (
            <button type="button" className="btn btn-primary" disabled={busy} onClick={handleEnable}>
              <BellRing size={16} />
              {busy ? 'Enabling Notifications...' : 'Enable Notifications'}
            </button>
          ) : (
            <button type="button" className="btn btn-primary" onClick={handleRecheck}>
              <RefreshCw size={16} /> Check Again After Enabling
            </button>
          )}

          <button type="button" className="btn btn-outline btn-sm" onClick={onSignOut}>
            <LogOut size={14} /> Sign Out
          </button>
        </div>
      </div>
    </div>
  );
};
