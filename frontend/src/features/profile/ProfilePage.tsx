import React, { useEffect, useState } from 'react';
import {
  Bell,
  Brain,
  CalendarClock,
  Check,
  ClipboardCheck,
  Download,
  Lock,
  LogOut,
  MapPin,
  Plus,
  RotateCcw,
  Save,
  Settings,
  Shield,
  Trash2,
  User,
} from 'lucide-react';
import { useAuth } from '../../app/AuthContext';
import { firebaseDeleteCurrentUser, firebaseReauthenticate, isFirebaseConfigured } from '../../firebase/firebase';
import { syncPushSubscription } from '../../pwa/pushNotifications';
import { api } from '../../services/api';
import { TASK_CATEGORIES, type AppTheme, type AvailabilityWindow, type FixedCommitment, type NotificationSettings } from '../../types';

const APP_THEMES: Array<{
  id: AppTheme;
  label: string;
  mode: 'Light' | 'Dark';
  pageBg: string;
  accent: string;
  surface: string;
}> = [
  { id: 'light', label: 'Lavender', mode: 'Light', pageBg: '#f5f3ff', accent: '#6d28d9', surface: '#ffffff' },
  { id: 'ocean-light', label: 'Ocean Breeze', mode: 'Light', pageBg: '#f0f9ff', accent: '#0284c7', surface: '#ffffff' },
  { id: 'sage-light', label: 'Sage Garden', mode: 'Light', pageBg: '#f2f9f5', accent: '#15803d', surface: '#ffffff' },
  { id: 'rose-light', label: 'Warm Rose', mode: 'Light', pageBg: '#fff1f2', accent: '#e11d48', surface: '#ffffff' },
  { id: 'dark', label: 'Midnight Navy', mode: 'Dark', pageBg: '#0b1120', accent: '#38bdf8', surface: '#131c31' },
  { id: 'forest-dark', label: 'Forest Night', mode: 'Dark', pageBg: '#051610', accent: '#34d399', surface: '#0b241b' },
  { id: 'sunset-dark', label: 'Twilight Plum', mode: 'Dark', pageBg: '#140a21', accent: '#fbbf24', surface: '#211236' },
  { id: 'amoled', label: 'True AMOLED', mode: 'Dark', pageBg: '#000000', accent: '#60a5fa', surface: '#0e0e10' },
];

const NOTIFICATION_TYPE_OPTIONS: Array<{ key: string; label: string; desc: string }> = [
  { key: 'upcoming_task', label: 'Upcoming Tasks', desc: 'Alert before scheduled session starts' },
  { key: 'starting_now', label: 'Starting Now', desc: 'Urgent alert when a task block begins' },
  { key: 'missed_session', label: 'Progress Checks', desc: 'Reminder if a scheduled block passed' },
  { key: 'deadline_approaching', label: 'Deadline Approaching', desc: 'Alert when due today or tomorrow' },
  { key: 'overdue_task', label: 'Overdue Alerts', desc: 'Urgent alert for overdue or delayed tasks' },
  { key: 'task_auto_completed', label: 'Timer Completed', desc: 'Confirm when a task auto-completes' },
];

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

const USABILITY_QUESTIONS = [
  'I could add and update a task without help.',
  'The daily timetable was easy to understand.',
  'The reason for schedule changes was clear.',
  'I felt in control because changes required my approval.',
  'The reminders were useful and not excessive.',
  'The weekly report helped me understand my progress.',
  'TARS understood my English command accurately.',
  'Overall, I would use this application for daily planning.',
];

type ProfileSection = 'profile' | 'schedule' | 'settings' | 'notifications' | 'account';

const SECTION_TABS: Array<{ id: ProfileSection; label: string; icon: React.ComponentType<{ size?: number | string }> }> = [
  { id: 'profile', label: 'Profile', icon: User },
  { id: 'schedule', label: 'Routine & Schedule', icon: CalendarClock },
  { id: 'settings', label: 'App Settings', icon: Settings },
  { id: 'notifications', label: 'Notifications', icon: Bell },
  { id: 'account', label: 'Account & Privacy', icon: Shield },
];

interface Props {
  onNotificationsChanged: () => void;
}

function getDeviceTimezone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata';
  } catch {
    return 'Asia/Kolkata';
  }
}

function isValidIanaTimezone(tz?: string | null): boolean {
  if (!tz || !tz.trim()) return false;
  try {
    Intl.DateTimeFormat(undefined, { timeZone: tz.trim() });
    return true;
  } catch {
    return false;
  }
}

export const ProfilePage: React.FC<Props> = ({ onNotificationsChanged }) => {
  const {
    profile,
    refreshProfile,
    logout,
    screenLockPermission,
    screenLockEnabled,
    enableScreenLock,
    toggleScreenLock,
  } = useAuth();
  const [activeSection, setActiveSection] = useState<ProfileSection>('profile');

  const [fullName, setFullName] = useState(profile?.full_name || '');
  const [role, setRole] = useState<'student' | 'professional'>(profile?.role || 'student');
  const [interestsText, setInterestsText] = useState((profile?.interests || []).join(', '));
  const [hobbiesText, setHobbiesText] = useState((profile?.hobbies || []).join(', '));
  const [goalsText, setGoalsText] = useState((profile?.goals || []).join(', '));
  const [timezone, setTimezone] = useState(() =>
    isValidIanaTimezone(profile?.timezone) ? profile!.timezone : getDeviceTimezone()
  );
  const [detectedRegion, setDetectedRegion] = useState<string>(() => {
    try {
      return localStorage.getItem('al_detected_region') || '';
    } catch {
      return '';
    }
  });
  const [detectingLocation, setDetectingLocation] = useState(false);
  const [language, setLanguage] = useState<'en' | 'kn' | 'hi'>(profile?.language || 'en');
  const [voiceEnabled, setVoiceEnabled] = useState(Boolean(profile?.voice_enabled));
  const [theme, setTheme] = useState<AppTheme>(profile?.theme || 'light');
  const [wakeTime, setWakeTime] = useState(profile?.wake_time || '06:30');
  const [sleepTime, setSleepTime] = useState(profile?.sleep_time || '23:00');
  const [prefStart, setPrefStart] = useState(profile?.preferred_start || '08:00');
  const [prefEnd, setPrefEnd] = useState(profile?.preferred_end || '21:00');
  const [minSessionMins, setMinSessionMins] = useState<number>(profile?.min_session_minutes ?? 25);
  const [maxSessionMins, setMaxSessionMins] = useState<number>(profile?.max_session_minutes ?? 90);
  const [breakMins, setBreakMins] = useState<number>(profile?.break_minutes ?? 10);
  const [learningEnabled, setLearningEnabled] = useState(profile?.learning_enabled ?? true);
  const [notifSettings, setNotifSettings] = useState<NotificationSettings>(
    profile?.notification_settings || {
      enabled: true,
      lead_minutes: 15,
      snooze_minutes: 10,
      sound: true,
      vibration: true,
      require_interaction: true,
      quiet_start: '23:00',
      quiet_end: '06:30',
      urgent_during_quiet: true,
      types: {
        upcoming_task: true,
        starting_now: true,
        missed_session: true,
        deadline_approaching: true,
        overdue_task: true,
        task_auto_completed: true,
      },
      categories: {},
    }
  );
  const [pushDeviceCount, setPushDeviceCount] = useState<number>(0);
  const [syncingPush, setSyncingPush] = useState(false);

  const [windows, setWindows] = useState<AvailabilityWindow[]>([]);
  const [commitments, setCommitments] = useState<FixedCommitment[]>([]);
  const [newCommTitle, setNewCommTitle] = useState('');
  const [newCommStart, setNewCommStart] = useState('17:00');
  const [newCommEnd, setNewCommEnd] = useState('18:00');
  const [newCommRule, setNewCommRule] = useState<'DAILY' | 'WEEKLY' | ''>('DAILY');

  const [permState, setPermState] = useState<string>(() =>
    typeof Notification === 'undefined' ? 'unsupported' : Notification.permission
  );
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const [showSurvey, setShowSurvey] = useState(false);
  const [surveyScores, setSurveyScores] = useState<Record<number, number>>({});
  const [surveyComment, setSurveyComment] = useState('');

  const [showDeleteModal, setShowDeleteModal] = useState(false);
  const [deleteConfirmText, setDeleteConfirmText] = useState('');
  const [deletePassword, setDeletePassword] = useState('');
  const [deleteErr, setDeleteErr] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (!profile) return;
    setFullName(profile.full_name || '');
    setRole(profile.role || 'student');
    setInterestsText((profile.interests || []).join(', '));
    setHobbiesText((profile.hobbies || []).join(', '));
    setGoalsText((profile.goals || []).join(', '));
    setTimezone(isValidIanaTimezone(profile.timezone) ? profile.timezone : getDeviceTimezone());
    setLanguage(profile.language || 'en');
    setVoiceEnabled(Boolean(profile.voice_enabled));
    setTheme(profile.theme || 'light');
    setWakeTime(profile.wake_time || '06:30');
    setSleepTime(profile.sleep_time || '23:00');
    setPrefStart(profile.preferred_start || '08:00');
    setPrefEnd(profile.preferred_end || '21:00');
    setMinSessionMins(profile.min_session_minutes ?? 25);
    setMaxSessionMins(profile.max_session_minutes ?? 90);
    setBreakMins(profile.break_minutes ?? 10);
    setLearningEnabled(profile.learning_enabled ?? true);
    if (profile.notification_settings) {
      setNotifSettings(profile.notification_settings);
    }
  }, [profile]);

  useEffect(() => {
    api
      .getAvailability()
      .then((res) => {
        setWindows(res.windows);
        setCommitments(res.fixed_commitments);
      })
      .catch(() => {});
    api
      .listPushSubscriptions()
      .then((res) => setPushDeviceCount(res.count))
      .catch(() => {});
  }, []);

  const handleAutoDetectRegion = async () => {
    setDetectingLocation(true);
    setMsg(null);
    setErr(null);

    const deviceTz = getDeviceTimezone();
    let regionLabel = '';

    const applyDetected = async (label: string, note: string) => {
      setTimezone(deviceTz);
      if (label) {
        setDetectedRegion(label);
        try {
          localStorage.setItem('al_detected_region', label);
        } catch {
          // ignore storage errors
        }
      }
      try {
        await api.updateMe({ timezone: deviceTz });
        await refreshProfile();
        setMsg(note);
      } catch (e2) {
        setErr(e2 instanceof Error ? e2.message : 'Region detected locally, but failed to save.');
      } finally {
        setDetectingLocation(false);
      }
    };

    if (typeof navigator === 'undefined' || !navigator.geolocation) {
      await applyDetected('', `Region auto-detected from device settings: ${deviceTz}.`);
      return;
    }

    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const { latitude, longitude } = pos.coords;
          const res = await fetch(
            `https://api.bigdatacloud.net/data/reverse-geocode-client?latitude=${encodeURIComponent(
              latitude
            )}&longitude=${encodeURIComponent(longitude)}&localityLanguage=en`
          );
          if (res.ok) {
            const data = (await res.json()) as {
              city?: string;
              locality?: string;
              principalSubdivision?: string;
              countryName?: string;
            };
            const parts = [data.city || data.locality, data.principalSubdivision, data.countryName].filter(Boolean);
            regionLabel = parts.join(', ');
          }
          if (!regionLabel) {
            regionLabel = `${latitude.toFixed(2)}°, ${longitude.toFixed(2)}°`;
          }
        } catch {
          regionLabel = '';
        }
        const summary = regionLabel ? `${regionLabel} (${deviceTz})` : deviceTz;
        await applyDetected(regionLabel, `Location & region auto-detected: ${summary}.`);
      },
      async () => {
        await applyDetected(
          '',
          `Location access unavailable — auto-detected time zone from your device: ${deviceTz}.`
        );
      },
      { enableHighAccuracy: false, timeout: 8000, maximumAge: 300000 }
    );
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMsg(null);
    setErr(null);
    try {
      await api.updateMe({
        full_name: fullName.trim(),
        role,
        interests: interestsText.split(',').map((s) => s.trim()).filter(Boolean),
        hobbies: hobbiesText.split(',').map((s) => s.trim()).filter(Boolean),
        goals: goalsText.split(',').map((s) => s.trim()).filter(Boolean),
        timezone,
        language,
        voice_enabled: voiceEnabled,
        theme,
        wake_time: wakeTime,
        sleep_time: sleepTime,
        preferred_start: prefStart,
        preferred_end: prefEnd,
        min_session_minutes: minSessionMins,
        max_session_minutes: maxSessionMins,
        break_minutes: breakMins,
        learning_enabled: learningEnabled,
        notification_settings: notifSettings,
      });
      await api.updateAvailability({ windows, fixed_commitments: commitments });
      await refreshProfile();
      setMsg('Profile and settings saved successfully.');
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : 'Failed to save profile.');
    } finally {
      setSaving(false);
    }
  };

  const handleRequestPushPermission = async () => {
    if (typeof Notification === 'undefined') {
      setPermState('unsupported');
      return;
    }
    const result = await Notification.requestPermission();
    setPermState(result);
    if (result === 'granted') {
      const sync = await syncPushSubscription();
      api
        .listPushSubscriptions()
        .then((res) => setPushDeviceCount(res.count))
        .catch(() => {});
      setMsg(
        sync.ok
          ? 'Notifications and background Web Push enabled for this device!'
          : `Permission granted (${sync.error || 'Web Push registration pending'}).`
      );
    }
  };

  const handleSyncPushDevice = async () => {
    setSyncingPush(true);
    setMsg(null);
    setErr(null);
    try {
      const sync = await syncPushSubscription();
      if (sync.ok) {
        const res = await api.listPushSubscriptions().catch(() => ({ count: pushDeviceCount + 1, items: [] }));
        setPushDeviceCount(res.count);
        setMsg('This device is synced for background push notifications (works even when closed).');
      } else {
        setErr(sync.error || 'Could not sync push subscription.');
      }
    } finally {
      setSyncingPush(false);
    }
  };

  const handleTestNotification = async () => {
    const res = await api.sendTestNotification();
    onNotificationsChanged();
    const sent = res.push_result?.sent ?? 0;
    const subs = res.push_result?.subscriptions ?? 0;
    if (sent > 0) {
      setMsg(`Test push sent to ${sent}/${subs} registered device(s) — check your system notification tray!`);
    } else if (typeof Notification !== 'undefined' && Notification.permission === 'granted' && navigator.serviceWorker?.ready) {
      const reg = await navigator.serviceWorker.ready;
      await reg.showNotification('AdaptiveLife Test Reminder', {
        body: 'In-app & device notifications are active. Click "Sync This Device" to enable closed-app Web Push.',
        icon: '/icon-192.png',
        badge: '/icon-192.png',
      });
      setMsg('Local device test notification shown (sync this device if background push count is 0).');
    } else {
      setMsg('Test notification dispatched to your Notification Centre.');
    }
  };

  const handleAddCommitment = () => {
    if (!newCommTitle.trim()) return;
    const today = new Date().toISOString().slice(0, 10);
    const startIso = new Date(`${today}T${newCommStart}:00`).toISOString();
    const endIso = new Date(`${today}T${newCommEnd}:00`).toISOString();
    if (endIso <= startIso) {
      setErr('Fixed commitment end time must be after start time.');
      return;
    }
    setCommitments((prev) => [
      ...prev,
      {
        title: newCommTitle.trim(),
        start_at: startIso,
        end_at: endIso,
        recurrence_rule: newCommRule || null,
        is_active: true,
      },
    ]);
    setNewCommTitle('');
  };

  const handleExport = async () => {
    const data = await api.exportData();
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `adaptive-life-export-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleResetLearning = async () => {
    await api.resetLearning();
    await refreshProfile();
    setMsg('Productivity pattern learning history reset.');
  };

  const handleSubmitSurvey = async (e: React.FormEvent) => {
    e.preventDefault();
    const vals = Object.values(surveyScores);
    const avg = vals.length ? Math.round(vals.reduce((a, b) => a + b, 0) / vals.length) : 5;
    await api.submitFeedback({
      rating: avg,
      comment: `Usability Survey: ${JSON.stringify(surveyScores)} | ${surveyComment}`,
    });
    setShowSurvey(false);
    setMsg('Thank you for completing the usability survey!');
  };

  const handleDeleteAccount = async () => {
    if (deleteConfirmText.trim().toUpperCase() !== 'DELETE' || !deletePassword) return;
    setDeleteErr(null);
    setDeleting(true);
    try {
      if (isFirebaseConfigured) {
        await firebaseReauthenticate(deletePassword);
      }
      await api.deleteAccount(deletePassword);
      if (isFirebaseConfigured) {
        await firebaseDeleteCurrentUser().catch(() => {});
      }
      setShowDeleteModal(false);
      await logout('manual');
    } catch (e2) {
      const raw = e2 instanceof Error ? e2.message : 'Unable to verify password.';
      setDeleteErr(
        raw.includes('auth/invalid-credential') || raw.includes('auth/wrong-password')
          ? 'Incorrect password. Account was not deleted.'
          : raw
      );
    } finally {
      setDeleting(false);
    }
  };

  const initials = (fullName || profile?.email || 'U')
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || '')
    .join('');

  return (
    <form onSubmit={handleSaveProfile} style={{ display: 'grid', gap: 18 }}>
      {/* Profile Identity Header */}
      <div
        className="card"
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: 14,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          <div
            style={{
              width: 52,
              height: 52,
              borderRadius: '50%',
              background: 'linear-gradient(135deg, var(--accent-strong), var(--accent))',
              color: 'var(--accent-contrast)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontWeight: 800,
              fontSize: '1.1rem',
              flexShrink: 0,
            }}
          >
            {initials || 'U'}
          </div>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <h2 style={{ margin: 0, fontSize: '1.25rem' }}>{fullName || 'Your Profile'}</h2>
              <span className="badge badge-in_progress">
                {role === 'professional' ? 'Working Professional' : 'Student'}
              </span>
            </div>
            <div style={{ fontSize: '0.84rem', color: 'var(--text-secondary)', marginTop: 2 }}>
              {profile?.email ? `${profile.email} • ` : ''}
              {detectedRegion ? `${detectedRegion} (${timezone})` : timezone} •{' '}
              {language === 'kn' ? 'ಕನ್ನಡ' : language === 'hi' ? 'हिन्दी' : 'English'}
            </div>
          </div>
        </div>

        <button type="submit" className="btn btn-primary" disabled={saving}>
          <Save size={16} /> {saving ? 'Saving...' : 'Save Changes'}
        </button>
      </div>

      {/* Section Switcher Tabs */}
      <div
        className="card"
        role="tablist"
        aria-label="Profile and Settings sections"
        style={{
          padding: 10,
          display: 'flex',
          gap: 8,
          flexWrap: 'wrap',
        }}
      >
        {SECTION_TABS.map((sec) => {
          const Icon = sec.icon;
          const active = activeSection === sec.id;
          return (
            <button
              key={sec.id}
              type="button"
              role="tab"
              aria-selected={active}
              className={`btn btn-sm ${active ? 'btn-primary' : 'btn-outline'}`}
              onClick={() => setActiveSection(sec.id)}
            >
              <Icon size={15} />
              {sec.label}
            </button>
          );
        })}
      </div>

      {msg && (
        <div className="card" style={{ background: 'var(--success-bg)', color: 'var(--success)', padding: 12 }}>
          {msg}
        </div>
      )}
      {err && (
        <div className="card" style={{ background: 'var(--danger-bg)', color: 'var(--danger)', padding: 12 }}>
          {err}
        </div>
      )}

      {/* SECTION 1: PROFILE */}
      {activeSection === 'profile' && (
        <div className="card" style={{ display: 'grid', gap: 14 }}>
          <h3 style={{ margin: 0 }}>Personal Details</h3>
          <div>
            <label className="field-label" htmlFor="prof-name">Full Name</label>
            <input id="prof-name" className="input" value={fullName} onChange={(e) => setFullName(e.target.value)} />
          </div>
          <div className="grid-2" style={{ alignItems: 'start' }}>
            <div>
              <label className="field-label" htmlFor="prof-role">Role</label>
              <select id="prof-role" className="select" value={role} onChange={(e) => setRole(e.target.value as 'student' | 'professional')}>
                <option value="student">Student</option>
                <option value="professional">Working Professional</option>
              </select>
            </div>
            <div>
              <span className="field-label">Region &amp; Time Zone (Auto-Detected)</span>
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 10,
                  flexWrap: 'wrap',
                  padding: '8px 12px',
                  borderRadius: 10,
                  border: '1px solid var(--border-color)',
                  background: 'var(--bg-subtle)',
                  minHeight: 42,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.86rem' }}>
                  <MapPin size={15} color="var(--accent)" />
                  <div>
                    <div style={{ fontWeight: 600 }}>
                      {detectedRegion || timezone}
                    </div>
                    {detectedRegion && (
                      <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                        Time zone: {timezone}
                      </div>
                    )}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={detectingLocation}
                  onClick={handleAutoDetectRegion}
                >
                  <MapPin size={13} /> {detectingLocation ? 'Detecting...' : 'Auto-Detect Region'}
                </button>
              </div>
              <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)', marginTop: 4 }}>
                Automatically detected using your device location and browser time zone.
              </div>
            </div>
          </div>
          <div>
            <label className="field-label" htmlFor="prof-interests">Interests (comma-separated)</label>
            <input id="prof-interests" className="input" value={interestsText} onChange={(e) => setInterestsText(e.target.value)} placeholder="AI, Reading, Coding" />
          </div>
          <div>
            <label className="field-label" htmlFor="prof-hobbies">Hobbies (comma-separated)</label>
            <input id="prof-hobbies" className="input" value={hobbiesText} onChange={(e) => setHobbiesText(e.target.value)} placeholder="Chess, Music, Running" />
          </div>
          <div>
            <label className="field-label" htmlFor="prof-goals">Personal Goals (comma-separated)</label>
            <input id="prof-goals" className="input" value={goalsText} onChange={(e) => setGoalsText(e.target.value)} placeholder="Master DSA, Stay fit" />
          </div>
        </div>
      )}

      {/* SECTION 2: ROUTINE & SCHEDULE */}
      {activeSection === 'schedule' && (
        <div style={{ display: 'grid', gap: 18 }}>
          <div className="card" style={{ display: 'grid', gap: 12 }}>
            <h3 style={{ margin: 0 }}>Daily Routine &amp; Session Bounds</h3>
            <div className="grid-4">
              <div>
                <label className="field-label" htmlFor="wake-time">Wake Time</label>
                <input id="wake-time" type="time" className="input" value={wakeTime} onChange={(e) => setWakeTime(e.target.value)} />
              </div>
              <div>
                <label className="field-label" htmlFor="sleep-time">Sleep Time</label>
                <input id="sleep-time" type="time" className="input" value={sleepTime} onChange={(e) => setSleepTime(e.target.value)} />
              </div>
              <div>
                <label className="field-label" htmlFor="pref-start">Preferred Work Start</label>
                <input id="pref-start" type="time" className="input" value={prefStart} onChange={(e) => setPrefStart(e.target.value)} />
              </div>
              <div>
                <label className="field-label" htmlFor="pref-end">Preferred Work End</label>
                <input id="pref-end" type="time" className="input" value={prefEnd} onChange={(e) => setPrefEnd(e.target.value)} />
              </div>
            </div>
            <div className="grid-4">
              <div>
                <label className="field-label" htmlFor="min-sess">Min Session (min)</label>
                <input
                  id="min-sess"
                  type="number"
                  min={10}
                  max={120}
                  className="input"
                  value={minSessionMins}
                  onChange={(e) => setMinSessionMins(Number(e.target.value))}
                />
              </div>
              <div>
                <label className="field-label" htmlFor="max-sess">Max Session (min)</label>
                <input
                  id="max-sess"
                  type="number"
                  min={15}
                  max={240}
                  className="input"
                  value={maxSessionMins}
                  onChange={(e) => setMaxSessionMins(Number(e.target.value))}
                />
              </div>
              <div>
                <label className="field-label" htmlFor="break-mins">Break Between Sessions (min)</label>
                <input
                  id="break-mins"
                  type="number"
                  min={0}
                  max={60}
                  className="input"
                  value={breakMins}
                  onChange={(e) => setBreakMins(Number(e.target.value))}
                />
              </div>
            </div>
          </div>

          <div className="grid-2">
            <div className="card" style={{ display: 'grid', gap: 10 }}>
              <h3 style={{ margin: 0 }}>Weekly Availability Windows</h3>
              {windows.map((w, idx) => (
                <div key={`${w.weekday}-${idx}`} style={{ display: 'grid', gridTemplateColumns: '100px 1fr 1fr auto', gap: 8, alignItems: 'center' }}>
                  <strong style={{ fontSize: '0.82rem' }}>{WEEKDAYS[w.weekday]}</strong>
                  <input
                    type="time"
                    className="input"
                    value={w.start_time.slice(0, 5)}
                    onChange={(e) => {
                      const copy = [...windows];
                      copy[idx] = { ...copy[idx], start_time: e.target.value };
                      setWindows(copy);
                    }}
                  />
                  <input
                    type="time"
                    className="input"
                    value={w.end_time.slice(0, 5)}
                    onChange={(e) => {
                      const copy = [...windows];
                      copy[idx] = { ...copy[idx], end_time: e.target.value };
                      setWindows(copy);
                    }}
                  />
                  <input
                    type="checkbox"
                    checked={w.is_available}
                    aria-label={`Available on ${WEEKDAYS[w.weekday]}`}
                    onChange={(e) => {
                      const copy = [...windows];
                      copy[idx] = { ...copy[idx], is_available: e.target.checked };
                      setWindows(copy);
                    }}
                  />
                </div>
              ))}
            </div>

            <div className="card" style={{ display: 'grid', gap: 10, alignContent: 'start' }}>
              <h3 style={{ margin: 0 }}>Fixed Commitments (Protected Blocks)</h3>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 96px 96px 96px auto', gap: 6, alignItems: 'center' }}>
                <input
                  className="input"
                  placeholder="e.g. College Class / Sync"
                  value={newCommTitle}
                  onChange={(e) => setNewCommTitle(e.target.value)}
                />
                <input type="time" className="input" value={newCommStart} onChange={(e) => setNewCommStart(e.target.value)} />
                <input type="time" className="input" value={newCommEnd} onChange={(e) => setNewCommEnd(e.target.value)} />
                <select className="select" value={newCommRule} onChange={(e) => setNewCommRule(e.target.value as 'DAILY' | 'WEEKLY' | '')}>
                  <option value="DAILY">Daily</option>
                  <option value="WEEKLY">Weekly</option>
                  <option value="">Once</option>
                </select>
                <button type="button" className="btn btn-secondary btn-sm" onClick={handleAddCommitment} aria-label="Add commitment">
                  <Plus size={15} />
                </button>
              </div>
              {commitments.length === 0 ? (
                <p style={{ color: 'var(--text-muted)', fontSize: '0.84rem', margin: 0 }}>
                  No fixed commitments added. Scheduler will never overlap these blocks once added.
                </p>
              ) : (
                commitments.map((c, idx) => (
                  <div key={idx} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 10px', borderRadius: 8, background: 'var(--bg-subtle)' }}>
                    <div style={{ fontSize: '0.84rem' }}>
                      <strong>{c.title}</strong> ({c.recurrence_rule || 'Once'}) —{' '}
                      {new Date(c.start_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })} to{' '}
                      {new Date(c.end_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                    </div>
                    <button
                      type="button"
                      className="btn btn-outline btn-sm"
                      onClick={() => setCommitments((prev) => prev.filter((_, i) => i !== idx))}
                    >
                      Remove
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* SECTION 3: APP SETTINGS */}
      {activeSection === 'settings' && (
        <div className="grid-2" style={{ alignItems: 'start' }}>
          <div className="card" style={{ display: 'grid', gap: 14 }}>
            <h3 style={{ margin: 0 }}>Language, Voice &amp; Appearance</h3>
            <div>
              <label className="field-label" htmlFor="prof-lang">Assistant Language</label>
              <select id="prof-lang" className="select" value={language} onChange={(e) => setLanguage(e.target.value as 'en' | 'kn' | 'hi')}>
                <option value="en">English</option>
                <option value="kn">ಕನ್ನಡ (Kannada)</option>
                <option value="hi">हिन्दी (Hindi)</option>
              </select>
            </div>

            <div>
              <span className="field-label">Dashboard Appearance</span>
              <div style={{ display: 'grid', gap: 10 }}>
                {(['Light', 'Dark'] as const).map((mode) => (
                  <div key={mode}>
                    <div style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-muted)', marginBottom: 6, textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                      {mode} Themes
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(135px, 1fr))', gap: 8 }}>
                      {APP_THEMES.filter((t) => t.mode === mode).map((t) => {
                        const selected = theme === t.id;
                        return (
                          <button
                            key={t.id}
                            type="button"
                            aria-pressed={selected}
                            onClick={() => {
                              setTheme(t.id);
                              document.documentElement.setAttribute('data-theme', t.id);
                              try {
                                localStorage.setItem('al_theme', t.id);
                              } catch {
                                // ignore
                              }
                            }}
                            style={{
                              display: 'flex',
                              alignItems: 'center',
                              gap: 8,
                              padding: '8px 10px',
                              borderRadius: 10,
                              border: `1.5px solid ${selected ? 'var(--accent)' : 'var(--border-color)'}`,
                              background: selected ? 'var(--accent-soft)' : 'var(--bg-surface)',
                              color: 'var(--text-primary)',
                              cursor: 'pointer',
                              fontSize: '0.8rem',
                              fontWeight: selected ? 700 : 500,
                              textAlign: 'left',
                            }}
                          >
                            <span
                              style={{
                                width: 22,
                                height: 22,
                                borderRadius: 6,
                                background: `linear-gradient(135deg, ${t.pageBg} 45%, ${t.accent} 45%)`,
                                border: '1px solid rgba(128,128,128,0.35)',
                                flexShrink: 0,
                                display: 'inline-flex',
                                alignItems: 'center',
                                justifyContent: 'center',
                              }}
                            >
                              {selected && <Check size={12} color="#ffffff" />}
                            </span>
                            <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t.label}</span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>
              <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)', marginTop: 6 }}>
                Themes preview live — click <strong>Save Changes</strong> to store in your profile.
              </div>
            </div>

            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.88rem', cursor: 'pointer' }}>
              <input type="checkbox" checked={voiceEnabled} onChange={(e) => setVoiceEnabled(e.target.checked)} />
              Enable spoken assistant responses (where browser SpeechSynthesis is available)
            </label>
          </div>

          <div className="card" style={{ display: 'grid', gap: 12 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Brain size={18} color="var(--accent)" />
              <h3 style={{ margin: 0 }}>Adaptive Learning Settings</h3>
            </div>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.88rem', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={learningEnabled}
                onChange={(e) => setLearningEnabled(e.target.checked)}
              />
              Use smoothed completion history to prefer productive time slots
            </label>
            <div style={{ fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
              Evidence count: <strong>{profile?.learning_summary?.evidence_count ?? 0}</strong> session(s)
              {profile?.learning_summary?.evidence_window_start
                ? ` (window since ${new Date(profile.learning_summary.evidence_window_start).toLocaleDateString()})`
                : ''}
            </div>
            <div>
              <button type="button" className="btn btn-outline btn-sm" onClick={handleResetLearning}>
                <RotateCcw size={14} /> Reset Learning History
              </button>
            </div>
          </div>
        </div>
      )}

      {/* SECTION 4: NOTIFICATIONS */}
      {activeSection === 'notifications' && (
        <div className="card" style={{ display: 'grid', gap: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Bell size={18} color="var(--accent)" />
            <h3 style={{ margin: 0 }}>Smart Reminders &amp; Quiet Hours</h3>
          </div>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.88rem' }}>
            <input
              type="checkbox"
              checked={notifSettings.enabled}
              onChange={(e) => setNotifSettings({ ...notifSettings, enabled: e.target.checked })}
            />
            Enable smart task &amp; deadline reminders
          </label>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.88rem' }}>
            <input
              type="checkbox"
              checked={notifSettings.urgent_during_quiet}
              onChange={(e) => setNotifSettings({ ...notifSettings, urgent_during_quiet: e.target.checked })}
            />
            Allow urgent deadline &amp; starting-now alerts during quiet hours
          </label>
          <div className="grid-4">
            <div>
              <label className="field-label" htmlFor="lead-mins">Lead Time</label>
              <select
                id="lead-mins"
                className="select"
                value={notifSettings.lead_minutes}
                onChange={(e) => setNotifSettings({ ...notifSettings, lead_minutes: Number(e.target.value) as 5 | 10 | 15 | 30 | 60 })}
              >
                {[5, 10, 15, 30, 60].map((m) => (
                  <option key={m} value={m}>
                    {m} minutes before
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="field-label" htmlFor="snooze-mins">Snooze Length (min)</label>
              <input
                id="snooze-mins"
                type="number"
                min={5}
                max={60}
                className="input"
                value={notifSettings.snooze_minutes}
                onChange={(e) => setNotifSettings({ ...notifSettings, snooze_minutes: Number(e.target.value) })}
              />
            </div>
            <div>
              <label className="field-label" htmlFor="quiet-start">Quiet Hours Start</label>
              <input
                id="quiet-start"
                type="time"
                className="input"
                value={notifSettings.quiet_start}
                onChange={(e) => setNotifSettings({ ...notifSettings, quiet_start: e.target.value })}
              />
            </div>
            <div>
              <label className="field-label" htmlFor="quiet-end">Quiet Hours End</label>
              <input
                id="quiet-end"
                type="time"
                className="input"
                value={notifSettings.quiet_end}
                onChange={(e) => setNotifSettings({ ...notifSettings, quiet_end: e.target.value })}
              />
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10 }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.86rem', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={notifSettings.sound ?? true}
                onChange={(e) => setNotifSettings({ ...notifSettings, sound: e.target.checked })}
              />
              Play notification sound
            </label>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.86rem', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={notifSettings.vibration ?? true}
                onChange={(e) => setNotifSettings({ ...notifSettings, vibration: e.target.checked })}
              />
              Vibrate on supported mobile devices
            </label>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.86rem', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={notifSettings.require_interaction ?? true}
                onChange={(e) => setNotifSettings({ ...notifSettings, require_interaction: e.target.checked })}
              />
              Keep urgent alerts on screen until dismissed
            </label>
          </div>

          <div style={{ borderTop: '1px solid var(--border-color)', paddingTop: 12, display: 'grid', gap: 8 }}>
            <strong style={{ fontSize: '0.88rem' }}>Alert Types</strong>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 8 }}>
              {NOTIFICATION_TYPE_OPTIONS.map((opt) => {
                const enabled = notifSettings.types?.[opt.key] !== false;
                return (
                  <label
                    key={opt.key}
                    style={{
                      display: 'flex',
                      alignItems: 'flex-start',
                      gap: 8,
                      padding: 8,
                      borderRadius: 8,
                      background: 'var(--bg-subtle)',
                      fontSize: '0.82rem',
                      cursor: 'pointer',
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={enabled}
                      onChange={(e) =>
                        setNotifSettings({
                          ...notifSettings,
                          types: { ...(notifSettings.types || {}), [opt.key]: e.target.checked },
                        })
                      }
                      style={{ marginTop: 2 }}
                    />
                    <div>
                      <div style={{ fontWeight: 600 }}>{opt.label}</div>
                      <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>{opt.desc}</div>
                    </div>
                  </label>
                );
              })}
            </div>
          </div>

          <div style={{ borderTop: '1px solid var(--border-color)', paddingTop: 12, display: 'grid', gap: 8 }}>
            <strong style={{ fontSize: '0.88rem' }}>Notify Me For Categories</strong>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {TASK_CATEGORIES.map((cat) => {
                const active = notifSettings.categories?.[cat] !== false;
                return (
                  <button
                    key={cat}
                    type="button"
                    aria-pressed={active}
                    className={`btn btn-sm ${active ? 'btn-primary' : 'btn-outline'}`}
                    onClick={() =>
                      setNotifSettings({
                        ...notifSettings,
                        categories: { ...(notifSettings.categories || {}), [cat]: !active },
                      })
                    }
                  >
                    {cat}
                  </button>
                );
              })}
            </div>
          </div>

          <div style={{ padding: 12, borderRadius: 10, background: 'var(--bg-subtle)', fontSize: '0.83rem', display: 'grid', gap: 8 }}>
            <div>
              <strong>Browser Notifications Status:</strong>{' '}
              {permState === 'default'
                ? 'Not requested — required to receive alerts.'
                : permState === 'granted'
                  ? 'Granted (Active)'
                  : permState === 'denied'
                    ? 'Blocked — enable notifications in your browser site settings.'
                    : 'Unsupported in this browser — in-app Notification Centre remains active.'}
            </div>
            <div>
              <strong>Background Push Devices:</strong> {pushDeviceCount} active subscription(s) (works even when the app is closed)
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {permState !== 'granted' && permState !== 'unsupported' && (
                <button type="button" className="btn btn-primary btn-sm" onClick={handleRequestPushPermission}>
                  Enable Browser Notifications
                </button>
              )}
              {permState === 'granted' && (
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  disabled={syncingPush}
                  onClick={handleSyncPushDevice}
                >
                  {syncingPush ? 'Syncing...' : 'Sync This Device for Background Push'}
                </button>
              )}
              <button type="button" className="btn btn-secondary btn-sm" onClick={handleTestNotification}>
                Send Test Push Notification
              </button>
            </div>
          </div>
        </div>
      )}

      {/* SECTION 5: ACCOUNT & PRIVACY */}
      {activeSection === 'account' && (
        <div className="grid-2" style={{ alignItems: 'start' }}>
          <div className="card" style={{ display: 'grid', gap: 12 }}>
            <h3 style={{ margin: 0 }}>Data Export &amp; Feedback</h3>
            <p style={{ margin: 0, fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
              Download a full JSON copy of your profile, tasks, sessions, and reports, or share feedback via the Usability Survey.
            </p>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setShowSurvey(true)}>
                <ClipboardCheck size={14} /> Usability Survey
              </button>
              <button type="button" className="btn btn-outline btn-sm" onClick={handleExport}>
                <Download size={14} /> Export My Data (JSON)
              </button>
            </div>
          </div>

          <div className="card" style={{ display: 'grid', gap: 12 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Lock size={18} color="var(--accent)" />
              <h3 style={{ margin: 0 }}>Device Screen-Lock Security</h3>
            </div>
            <p style={{ margin: 0, fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
              Closing your browser or tab keeps you signed in. You are automatically logged out <strong>only when your device screen locks</strong>.
            </p>
            {screenLockPermission === 'unsupported' ? (
              <div style={{ padding: 10, borderRadius: 8, background: 'var(--bg-subtle)', fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                This browser doesn&apos;t support OS screen-lock detection (<code>IdleDetector</code>). Use <strong>Chrome or Edge</strong> to enable automatic logout on device screen lock.
              </div>
            ) : screenLockPermission === 'denied' ? (
              <div style={{ padding: 10, borderRadius: 8, background: 'var(--warning-bg)', fontSize: '0.8rem', color: 'var(--warning)' }}>
                Idle detection permission is blocked. Allow it in your browser site settings to enable automatic sign-out on screen lock.
              </div>
            ) : screenLockPermission === 'prompt' ? (
              <div>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={async () => {
                    const st = await enableScreenLock();
                    if (st === 'granted') {
                      setMsg('Device screen-lock auto-logout enabled.');
                    }
                  }}
                >
                  <Lock size={14} /> Enable Screen-Lock Auto-Logout
                </button>
              </div>
            ) : (
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.86rem', cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={screenLockEnabled}
                  onChange={(e) => toggleScreenLock(e.target.checked)}
                />
                Require login after device screen locks (Active)
              </label>
            )}
          </div>

          <div className="card" style={{ display: 'grid', gap: 12 }}>
            <h3 style={{ margin: 0 }}>Session &amp; Account Controls</h3>
            <p style={{ margin: 0, fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
              Sign out safely (clears local offline caches) or permanently delete your account.
            </p>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button type="button" className="btn btn-outline btn-sm" onClick={() => void logout('manual')}>
                <LogOut size={14} /> Sign Out
              </button>
              <button
                type="button"
                className="btn btn-danger btn-sm"
                onClick={() => setShowDeleteModal(true)}
              >
                <Trash2 size={14} /> Delete Account
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Usability Survey Modal */}
      {showSurvey && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Usability Survey">
          <div className="modal-card">
            <h3 style={{ marginTop: 0 }}>Student / User Usability Survey</h3>
            <p style={{ fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
              Rate each statement from 1 (Strongly Disagree) to 5 (Strongly Agree).
            </p>
            <div style={{ display: 'grid', gap: 10 }}>
              {USABILITY_QUESTIONS.map((q, idx) => (
                <div key={idx} style={{ padding: 10, borderRadius: 8, background: 'var(--bg-subtle)' }}>
                  <div style={{ fontSize: '0.85rem', fontWeight: 600, marginBottom: 6 }}>{q}</div>
                  <div style={{ display: 'flex', gap: 6 }}>
                    {[1, 2, 3, 4, 5].map((n) => (
                      <button
                        key={n}
                        type="button"
                        className={`btn btn-sm ${surveyScores[idx] === n ? 'btn-primary' : 'btn-outline'}`}
                        onClick={() => setSurveyScores({ ...surveyScores, [idx]: n })}
                      >
                        {n}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
              <textarea
                className="textarea"
                rows={2}
                placeholder="Additional comments..."
                value={surveyComment}
                onChange={(e) => setSurveyComment(e.target.value)}
              />
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                <button type="button" className="btn btn-outline" onClick={() => setShowSurvey(false)}>
                  Cancel
                </button>
                <button type="button" className="btn btn-primary" onClick={handleSubmitSurvey}>
                  Submit Survey
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Delete Account Modal */}
      {showDeleteModal && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Delete Account Confirmation">
          <div className="modal-card" style={{ maxWidth: 420 }}>
            <h3 style={{ marginTop: 0, color: 'var(--danger)' }}>Permanently Delete Account?</h3>
            <p style={{ fontSize: '0.86rem', color: 'var(--text-secondary)' }}>
              This deletes your profile, tasks, schedules, reports, and chat history. Enter your password and type <strong>DELETE</strong> to verify.
            </p>
            <div style={{ display: 'grid', gap: 10 }}>
              <div>
                <label className="field-label" htmlFor="del-password">
                  Account Password
                </label>
                <input
                  id="del-password"
                  type="password"
                  className="input"
                  placeholder="Enter your password"
                  value={deletePassword}
                  onChange={(e) => {
                    setDeletePassword(e.target.value);
                    setDeleteErr(null);
                  }}
                />
              </div>
              <div>
                <label className="field-label" htmlFor="del-confirm">
                  Type DELETE to confirm
                </label>
                <input
                  id="del-confirm"
                  className="input"
                  placeholder="Type DELETE"
                  value={deleteConfirmText}
                  onChange={(e) => {
                    setDeleteConfirmText(e.target.value);
                    setDeleteErr(null);
                  }}
                />
              </div>
              {deleteErr && (
                <div style={{ padding: 8, borderRadius: 8, background: 'var(--danger-bg)', color: 'var(--danger)', fontSize: '0.82rem' }}>
                  {deleteErr}
                </div>
              )}
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 14 }}>
              <button
                type="button"
                className="btn btn-outline"
                disabled={deleting}
                onClick={() => {
                  setShowDeleteModal(false);
                  setDeletePassword('');
                  setDeleteConfirmText('');
                  setDeleteErr(null);
                }}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-danger"
                disabled={deleting || deleteConfirmText.trim().toUpperCase() !== 'DELETE' || !deletePassword}
                onClick={handleDeleteAccount}
              >
                {deleting ? 'Verifying...' : 'Delete Permanently'}
              </button>
            </div>
          </div>
        </div>
      )}
    </form>
  );
};
