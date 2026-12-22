import { api } from '../services/api';

export type PermissionState = 'granted' | 'denied' | 'default' | 'unsupported';

export function getNotificationPermissionState(): PermissionState {
  if (typeof window === 'undefined' || typeof Notification === 'undefined') {
    return 'unsupported';
  }
  return Notification.permission;
}

export function isPushSupported(): boolean {
  return (
    typeof window !== 'undefined' &&
    'serviceWorker' in navigator &&
    'PushManager' in window &&
    typeof Notification !== 'undefined'
  );
}

/**
 * Apple iOS Safari only exposes Web Push inside a Home-Screen-installed standalone PWA (iOS 16.4+).
 */
export function isIosNonStandalone(): boolean {
  if (typeof window === 'undefined' || typeof navigator === 'undefined') return false;
  const ua = navigator.userAgent || '';
  const isIos = /iPad|iPhone|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  if (!isIos) return false;
  const isStandalone =
    window.matchMedia?.('(display-mode: standalone)').matches ||
    (navigator as Navigator & { standalone?: boolean }).standalone === true;
  return !isStandalone;
}

export function urlBase64ToUint8Array(base64String: string): Uint8Array {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; i += 1) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
}

export interface PushSyncResult {
  ok: boolean;
  endpoint?: string;
  subscriptionId?: string;
  error?: string;
}

/**
 * Ensure this browser/device has an active Web Push subscription registered with the backend
 * so background notifications arrive even when the website is closed.
 */
export async function syncPushSubscription(): Promise<PushSyncResult> {
  if (!isPushSupported()) {
    return {
      ok: false,
      error: isIosNonStandalone()
        ? 'On iPhone/iPad, tap Share → Add to Home Screen, then open AdaptiveLife from your Home Screen to enable background push notifications.'
        : 'This browser does not support Web Push notifications.',
    };
  }
  if (Notification.permission !== 'granted') {
    return { ok: false, error: 'Notification permission has not been granted yet.' };
  }

  try {
    const registration = await navigator.serviceWorker.ready;
    const { public_key: vapidPublicKey } = await api.getVapidPublicKey();
    if (!vapidPublicKey) {
      return { ok: false, error: 'Server VAPID key is not configured.' };
    }

    const appServerKey = urlBase64ToUint8Array(vapidPublicKey);
    let subscription = await registration.pushManager.getSubscription();

    // If subscription exists, ensure its keys are valid and re-subscribe on mismatch.
    if (!subscription) {
      subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: appServerKey.buffer as ArrayBuffer,
      });
    }

    const subJson = subscription.toJSON();
    const p256dh = subJson.keys?.p256dh || '';
    const authSecret = subJson.keys?.auth || '';
    if (!subscription.endpoint || !p256dh || !authSecret) {
      // Force fresh subscription if browser returned incomplete keys
      await subscription.unsubscribe().catch(() => {});
      subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: appServerKey.buffer as ArrayBuffer,
      });
    }

    const freshJson = subscription.toJSON();
    const saved = await api.registerPushSubscription({
      endpoint: subscription.endpoint,
      p256dh: freshJson.keys?.p256dh || '',
      auth_secret: freshJson.keys?.auth || '',
    });

    return {
      ok: true,
      endpoint: saved.endpoint,
      subscriptionId: saved.id,
    };
  } catch (err) {
    return {
      ok: false,
      error: err instanceof Error ? err.message : 'Unable to register background push subscription.',
    };
  }
}

export async function requestNotificationPermissionAndSubscribe(): Promise<{
  permission: PermissionState;
  pushResult: PushSyncResult;
}> {
  if (typeof Notification === 'undefined') {
    return {
      permission: 'unsupported',
      pushResult: { ok: false, error: 'Notifications are not supported in this browser.' },
    };
  }
  const permission = await Notification.requestPermission();
  if (permission === 'granted') {
    const pushResult = await syncPushSubscription();
    return { permission, pushResult };
  }
  return {
    permission,
    pushResult: { ok: false, error: 'Notifications were not enabled.' },
  };
}
