self.addEventListener("push", (event) => {
  let payload = {
    title: "PIPO KidTV",
    body: "Bạn có thông báo mới từ TV.",
    url: "/",
    icon: "/icon-192.png",
    badge: "/favicon-32.png",
  };
  if (event.data) {
    try {
      const parsed = event.data.json();
      payload = { ...payload, ...parsed };
    } catch {
      const text = event.data.text();
      if (text) payload.body = text;
    }
  }
  event.waitUntil(
    self.registration.showNotification(payload.title || "PIPO KidTV", {
      body: payload.body || "",
      icon: payload.icon || "/icon-192.png",
      badge: payload.badge || "/favicon-32.png",
      data: { url: payload.url || "/" },
      tag: "pipo-kidtv",
      renotify: true,
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const targetUrl = (event.notification.data && event.notification.data.url) || "/";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windowClients) => {
      const targetOrigin = self.location.origin;
      for (const client of windowClients) {
        if (client.url.startsWith(targetOrigin) && "focus" in client) {
          return client.focus();
        }
      }
      if (self.clients.openWindow) {
        return self.clients.openWindow(targetUrl);
      }
      return undefined;
    }),
  );
});
