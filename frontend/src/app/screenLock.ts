/**
 * Device Screen-Lock Auto-Logout using the W3C IdleDetector API (Chromium / Edge / Android Chrome).
 *
 * Strictly triggers ONLY when `screenState === 'locked'` (actual OS device screen lock).
 * It does NOT log the user out on tab close, browser exit, page reload, or switching apps.
 */

export type ScreenLockPermissionState = 'granted' | 'prompt' | 'denied' | 'unsupported';

interface IdleDetectorLike extends EventTarget {
  userState: 'active' | 'idle' | null;
  screenState: 'locked' | 'unlocked' | null;
  start(options?: { threshold?: number; signal?: AbortSignal }): Promise<void>;
}

interface IdleDetectorCtor {
  new (): IdleDetectorLike;
  requestPermission(): Promise<'granted' | 'denied'>;
}

const PREF_KEY = 'al_screen_lock_logout';

function getIdleDetectorCtor(): IdleDetectorCtor | null {
  const w = window as unknown as { IdleDetector?: IdleDetectorCtor };
  return typeof w.IdleDetector === 'function' ? w.IdleDetector : null;
}

export function isScreenLockSupported(): boolean {
  return Boolean(getIdleDetectorCtor()) && window.isSecureContext;
}

export function isScreenLockEnabled(): boolean {
  try {
    const raw = localStorage.getItem(PREF_KEY);
    return raw === null ? true : raw === 'true';
  } catch {
    return true;
  }
}

export function setScreenLockEnabled(enabled: boolean): void {
  try {
    localStorage.setItem(PREF_KEY, enabled ? 'true' : 'false');
  } catch {
    // ignore storage errors
  }
}

export async function getScreenLockPermission(): Promise<ScreenLockPermissionState> {
  if (!isScreenLockSupported()) return 'unsupported';
  try {
    if (navigator.permissions?.query) {
      const status = await navigator.permissions.query({ name: 'idle-detection' as PermissionName });
      if (status.state === 'granted' || status.state === 'prompt' || status.state === 'denied') {
        return status.state;
      }
    }
  } catch {
    // fallback if Permissions API rejects idle-detection query
  }
  return 'prompt';
}

export async function requestScreenLockPermission(): Promise<ScreenLockPermissionState> {
  const Ctor = getIdleDetectorCtor();
  if (!Ctor || !window.isSecureContext) return 'unsupported';
  try {
    const result = await Ctor.requestPermission();
    return result === 'granted' ? 'granted' : 'denied';
  } catch {
    return 'denied';
  }
}

/**
 * Starts watching the OS device screen state. Fires `onLock()` ONLY when
 * the device screen actually locks (`screenState === 'locked'`).
 */
export async function startScreenLockWatcher(onLock: () => void): Promise<() => void> {
  const Ctor = getIdleDetectorCtor();
  if (!Ctor || !window.isSecureContext || !isScreenLockEnabled()) {
    return () => {};
  }
  const perm = await getScreenLockPermission();
  if (perm !== 'granted') {
    return () => {};
  }

  const controller = new AbortController();
  const detector = new Ctor();
  let lastState: 'locked' | 'unlocked' | null = null;
  let fired = false;

  const handleChange = () => {
    const nextState = detector.screenState;
    if (nextState === 'locked' && lastState !== 'locked' && !fired) {
      fired = true;
      onLock();
    }
    lastState = nextState;
  };

  detector.addEventListener('change', handleChange);
  try {
    // threshold is required >= 60000ms for userState; screenState fires immediately on OS screen lock
    await detector.start({ threshold: 60_000, signal: controller.signal });
  } catch {
    detector.removeEventListener('change', handleChange);
    return () => {};
  }

  return () => {
    controller.abort();
    detector.removeEventListener('change', handleChange);
  };
}
