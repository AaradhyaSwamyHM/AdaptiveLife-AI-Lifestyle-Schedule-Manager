/* AdaptiveLife Background Web Push Service Worker Handlers
 * Imported into Workbox sw.js via workbox.importScripts.
 * Delivers notifications even when the website or browser tab is completely closed.
 */

self.addEventListener('push', (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = {
      title: 'AdaptiveLife Reminder',
      body: event.data ? event.data.text() : 'You have a scheduled task reminder.',
    };
  }

  const title = data.title || 'AdaptiveLife Reminder';
  const body = data.body || 'Open AdaptiveLife to check your schedule.';
  const tag = data.tag || 'adaptivelife-reminder';
  const taskId = data.task_id || null;
  const targetUrl = data.url || (taskId ? `/?task=${encodeURIComponent(taskId)}` : '/');

  const options = {
    body,
    icon: '/icon-192.png',
    badge: '/icon-192.png',
    tag,
    renotify: true,
    silent: data.sound === false,
    requireInteraction: Boolean(data.requireInteraction),
    data: {
      url: targetUrl,
      taskId,
      notificationId: data.id || null,
      type: data.type || 'reminder',
    },
    actions: taskId
      ? [
          { action: 'open', title: 'Open Task' },
          { action: 'dismiss', title: 'Dismiss' },
        ]
      : [{ action: 'open', title: 'Open App' }],
  };

  // Vibration is supported on Android/supported devices; Safari ignores unknown keys safely.
  if (data.vibrate !== false) {
    options.vibrate = [200, 100, 200];
  }

  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  if (event.action === 'dismiss') {
    return;
  }

  const data = event.notification.data || {};
  const targetUrl = data.url || '/';
  const taskId = data.taskId || null;

  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((clientList) => {
      for (const client of clientList) {
        if ('focus' in client) {
          client.focus();
          if (taskId) {
            client.postMessage({ type: 'NAVIGATE_TASK', taskId });
          }
          return;
        }
      }
      if (self.clients.openWindow) {
        return self.clients.openWindow(targetUrl);
      }
    })
  );
});

self.addEventListener('pushsubscriptionchange', (event) => {
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((clientList) => {
      for (const client of clientList) {
        client.postMessage({ type: 'PUSH_SUBSCRIPTION_CHANGED' });
      }
    })
  );
});
