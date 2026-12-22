export interface QueuedMutation {
  id: string;
  userId: string;
  method: 'POST' | 'PATCH';
  path: string;
  body: unknown;
  idempotencyKey: string;
  label: string;
  createdAt: string;
}

const QUEUE_PREFIX = 'al_offline_queue_';
const CACHE_PREFIX = 'al_user_cache_';
const SYNC_TS_PREFIX = 'al_last_sync_';

export function getOfflineQueue(userId: string): QueuedMutation[] {
  try {
    const raw = localStorage.getItem(`${QUEUE_PREFIX}${userId}`);
    return raw ? (JSON.parse(raw) as QueuedMutation[]) : [];
  } catch {
    return [];
  }
}

export function enqueueMutation(mutation: Omit<QueuedMutation, 'id' | 'idempotencyKey' | 'createdAt'>): QueuedMutation {
  const item: QueuedMutation = {
    ...mutation,
    id: crypto.randomUUID(),
    idempotencyKey: crypto.randomUUID(),
    createdAt: new Date().toISOString(),
  };
  const existing = getOfflineQueue(mutation.userId);
  existing.push(item);
  localStorage.setItem(`${QUEUE_PREFIX}${mutation.userId}`, JSON.stringify(existing));
  return item;
}

export function removeQueuedMutation(userId: string, id: string): void {
  const remaining = getOfflineQueue(userId).filter((q) => q.id !== id);
  localStorage.setItem(`${QUEUE_PREFIX}${userId}`, JSON.stringify(remaining));
}

export function cacheUserRead<T>(userId: string, cacheKey: string, value: T): void {
  try {
    localStorage.setItem(`${CACHE_PREFIX}${userId}_${cacheKey}`, JSON.stringify(value));
    localStorage.setItem(`${SYNC_TS_PREFIX}${userId}`, new Date().toISOString());
  } catch {
    // Ignore quota errors
  }
}

export function readCachedUserRead<T>(userId: string, cacheKey: string): T | null {
  try {
    const raw = localStorage.getItem(`${CACHE_PREFIX}${userId}_${cacheKey}`);
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

export function getLastSyncedAt(userId: string): string | null {
  return localStorage.getItem(`${SYNC_TS_PREFIX}${userId}`);
}

export async function clearPrivateUserCaches(userId?: string): Promise<void> {
  const keysToRemove: string[] = [];
  for (let i = 0; i < localStorage.length; i++) {
    const k = localStorage.key(i);
    if (!k) continue;
    if (
      (userId && (k.startsWith(`${CACHE_PREFIX}${userId}_`) || k.startsWith(`${QUEUE_PREFIX}${userId}`) || k.startsWith(`${SYNC_TS_PREFIX}${userId}`))) ||
      (!userId && (k.startsWith(CACHE_PREFIX) || k.startsWith(QUEUE_PREFIX) || k.startsWith(SYNC_TS_PREFIX)))
    ) {
      keysToRemove.push(k);
    }
  }
  keysToRemove.forEach((k) => localStorage.removeItem(k));

  if ('caches' in window) {
    try {
      const names = await caches.keys();
      await Promise.all(
        names.filter((n) => n.includes('adaptive-api-cache')).map((n) => caches.delete(n))
      );
    } catch {
      // Ignore cache API failure
    }
  }
}
