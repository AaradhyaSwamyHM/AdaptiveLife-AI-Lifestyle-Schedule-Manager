import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { ApiError, api, flushOfflineQueue } from '../services/api';
import { cacheUserRead, clearPrivateUserCaches, getLastSyncedAt, getOfflineQueue, readCachedUserRead } from '../pwa/offlineQueue';
import { firebaseSignOut, isFirebaseConfigured, subscribeFirebaseAuth } from '../firebase/firebase';
import {
  getScreenLockPermission,
  isScreenLockEnabled,
  requestScreenLockPermission,
  setScreenLockEnabled,
  startScreenLockWatcher,
  type ScreenLockPermissionState,
} from './screenLock';
import type { Profile } from '../types';

interface AuthContextValue {
  userId: string | null;
  profile: Profile | null;
  loading: boolean;
  isOnline: boolean;
  queuedCount: number;
  lastSyncedAt: string | null;
  syncNotice: string | null;
  authNotice: string | null;
  clearAuthNotice: () => void;
  clearSyncNotice: () => void;
  screenLockPermission: ScreenLockPermissionState;
  screenLockEnabled: boolean;
  enableScreenLock: () => Promise<ScreenLockPermissionState>;
  toggleScreenLock: (enabled: boolean) => void;
  setSession: (token: string, userId: string, profile: Profile) => void;
  refreshProfile: () => Promise<void>;
  refreshOfflineStatus: () => void;
  logout: (reason?: 'manual' | 'screen_lock') => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function applyTheme(theme?: string | null): void {
  const next = theme || localStorage.getItem('al_theme') || 'light';
  document.documentElement.setAttribute('data-theme', next);
  try {
    localStorage.setItem('al_theme', next);
  } catch {
    // ignore storage errors
  }
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [userId, setUserId] = useState<string | null>(() => localStorage.getItem('al_user_id'));
  const [profile, setProfile] = useState<Profile | null>(null);
  const [loading, setLoading] = useState<boolean>(Boolean(localStorage.getItem('al_access_token')));
  const [isOnline, setIsOnline] = useState<boolean>(navigator.onLine);
  const [queuedCount, setQueuedCount] = useState<number>(0);
  const [lastSyncedAt, setLastSyncedAt] = useState<string | null>(null);
  const [syncNotice, setSyncNotice] = useState<string | null>(null);
  const [authNotice, setAuthNotice] = useState<string | null>(null);
  const [screenLockPermission, setScreenLockPermission] = useState<ScreenLockPermissionState>('unsupported');
  const [screenLockEnabled, setScreenLockEnabledState] = useState<boolean>(() => isScreenLockEnabled());
  const [lockWatcherTick, setLockWatcherTick] = useState(0);
  const logoutRef = useRef<(reason?: 'manual' | 'screen_lock') => Promise<void>>(async () => {});

  useEffect(() => {
    const saved = localStorage.getItem('al_theme') || 'light';
    document.documentElement.setAttribute('data-theme', saved);
    void getScreenLockPermission().then(setScreenLockPermission);
  }, []);

  const refreshOfflineStatus = useCallback(() => {
    const uid = localStorage.getItem('al_user_id');
    if (uid) {
      setQueuedCount(getOfflineQueue(uid).length);
      setLastSyncedAt(getLastSyncedAt(uid));
    } else {
      setQueuedCount(0);
      setLastSyncedAt(null);
    }
  }, []);

  const refreshProfile = useCallback(async () => {
    const token = localStorage.getItem('al_access_token');
    const cachedUid = localStorage.getItem('al_user_id');
    if (!token) {
      setLoading(false);
      return;
    }
    try {
      const me = await api.getMe();
      setProfile(me);
      setUserId(me.id);
      localStorage.setItem('al_user_id', me.id);
      applyTheme(me.theme || 'light');
      if (navigator.onLine && getOfflineQueue(me.id).length > 0) {
        const res = await flushOfflineQueue(me.id);
        if (res.conflictError) {
          setSyncNotice(res.conflictError);
        } else if (res.synced > 0) {
          setSyncNotice(`Synced ${res.synced} pending change(s) to database.`);
        }
      }
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        localStorage.removeItem('al_access_token');
        localStorage.removeItem('al_user_id');
        setUserId(null);
        setProfile(null);
      } else if (cachedUid) {
        const cachedProfile = readCachedUserRead<Profile>(cachedUid, 'me');
        if (cachedProfile) {
          setUserId(cachedUid);
          setProfile(cachedProfile);
          applyTheme(cachedProfile.theme || 'light');
        }
      }
    } finally {
      setLoading(false);
      refreshOfflineStatus();
    }
  }, [refreshOfflineStatus]);

  useEffect(() => {
    refreshProfile();
  }, [refreshProfile]);

  // Keep Firebase Auth session synchronized across reloads/exits (browserLocalPersistence)
  useEffect(() => {
    if (!isFirebaseConfigured) return;
    return subscribeFirebaseAuth(async (fbUser) => {
      if (!fbUser) return;
      try {
        const idToken = await fbUser.getIdToken();
        localStorage.setItem('al_access_token', idToken);
        localStorage.setItem('al_user_id', fbUser.uid);
        if (!userId) {
          await refreshProfile();
        }
      } catch {
        // ignore transient refresh error
      }
    });
  }, [userId, refreshProfile]);

  useEffect(() => {
    const handleOnline = async () => {
      setIsOnline(true);
      const uid = localStorage.getItem('al_user_id');
      if (uid && getOfflineQueue(uid).length > 0) {
        const res = await flushOfflineQueue(uid);
        if (res.conflictError) {
          setSyncNotice(res.conflictError);
        } else if (res.synced > 0) {
          setSyncNotice(`Synced ${res.synced} offline change(s) with server.`);
        }
        refreshOfflineStatus();
      }
    };
    const handleOffline = () => setIsOnline(false);

    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
    };
  }, [refreshOfflineStatus]);

  const setSession = (token: string, uid: string, prof: Profile) => {
    setAuthNotice(null);
    localStorage.setItem('al_access_token', token);
    localStorage.setItem('al_user_id', uid);
    cacheUserRead(uid, 'me', prof);
    setUserId(uid);
    setProfile(prof);
    applyTheme(prof.theme || 'light');
    refreshOfflineStatus();
    // Start every fresh login with a clean TARS chat (no stored history accumulating across logins)
    if (navigator.onLine) {
      void api.clearChatHistory().catch(() => {});
    }
  };

  const logout = useCallback(
    async (reason: 'manual' | 'screen_lock' = 'manual') => {
      const uid = userId || undefined;
      if (navigator.onLine && localStorage.getItem('al_access_token')) {
        try {
          await api.clearChatHistory();
        } catch {
          // ignore network error on logout
        }
      }
      if (isFirebaseConfigured) {
        await firebaseSignOut();
      }
      await clearPrivateUserCaches(uid);
      localStorage.removeItem('al_access_token');
      localStorage.removeItem('al_user_id');
      setUserId(null);
      setProfile(null);
      if (reason === 'screen_lock') {
        setAuthNotice('You were signed out automatically because your device screen locked.');
      } else {
        setAuthNotice(null);
      }
    },
    [userId]
  );

  useEffect(() => {
    logoutRef.current = logout;
  }, [logout]);

  // Watch OS device screen lock ONLY (never logs out on closing tab or exiting browser!)
  useEffect(() => {
    if (!userId || !screenLockEnabled || screenLockPermission !== 'granted') return;
    let cleanup: () => void = () => {};
    let cancelled = false;
    void startScreenLockWatcher(() => {
      void logoutRef.current('screen_lock');
    }).then((stop) => {
      if (cancelled) stop();
      else cleanup = stop;
    });
    return () => {
      cancelled = true;
      cleanup();
    };
  }, [userId, screenLockEnabled, screenLockPermission, lockWatcherTick]);

  const enableScreenLock = useCallback(async () => {
    const state = await requestScreenLockPermission();
    setScreenLockPermission(state);
    if (state === 'granted') {
      setScreenLockEnabled(true);
      setScreenLockEnabledState(true);
      setLockWatcherTick((n) => n + 1);
    }
    return state;
  }, []);

  const toggleScreenLock = useCallback((enabled: boolean) => {
    setScreenLockEnabled(enabled);
    setScreenLockEnabledState(enabled);
    setLockWatcherTick((n) => n + 1);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        userId,
        profile,
        loading,
        isOnline,
        queuedCount,
        lastSyncedAt,
        syncNotice,
        authNotice,
        clearAuthNotice: () => setAuthNotice(null),
        clearSyncNotice: () => setSyncNotice(null),
        screenLockPermission,
        screenLockEnabled,
        enableScreenLock,
        toggleScreenLock,
        setSession,
        refreshProfile,
        refreshOfflineStatus,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
