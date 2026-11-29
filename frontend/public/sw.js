self.addEventListener("push", (event) => {
  let data = {};

  if (event.data) {
    try {
      data = event.data.json();
    } catch {
      data = {
        title: "HIMA-RAKSHAK Disaster Alert",
        body: event.data.text(),
      };
    }
  }

  const title = data.title || "HIMA-RAKSHAK Disaster Alert";

  const options = {
    body: data.body || "A new disaster alert has been issued.",
    icon: "/favicon.ico",
    badge: "/favicon.ico",
    tag: data.tag || "hima-rakshak-alert",
    data: {
      url: data.url || "/",
    },
    requireInteraction: true,
  };

  event.waitUntil(
    self.registration.showNotification(title, options)
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();

  const targetUrl = new URL(
    event.notification.data?.url || "/",
    self.location.origin
  ).href;

  event.waitUntil(
    clients.matchAll({
      type: "window",
      includeUncontrolled: true,
    }).then((clientList) => {
      for (const client of clientList) {
        if (client.url === targetUrl && "focus" in client) {
          return client.focus();
        }
      }

      if (clients.openWindow) {
        return clients.openWindow(targetUrl);
      }
    })
  );
});
