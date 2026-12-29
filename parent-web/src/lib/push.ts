export interface SerializedPushSubscription {
  endpoint: string;
  p256dh: string;
  auth: string;
  user_agent: string;
}

export function isBrowserPushSupported(): boolean {
  if (typeof window === "undefined" || typeof navigator === "undefined") return false;
  return (
    "Notification" in window &&
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    window.isSecureContext
  );
}

export function urlBase64ToUint8Array(base64String: string): Uint8Array {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(base64);
  const out = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i += 1) {
    out[i] = raw.charCodeAt(i);
  }
  return out;
}

function arrayBufferToBase64Url(buf: ArrayBuffer | null): string {
  if (!buf) return "";
  const bytes = new Uint8Array(buf);
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

async function getSwRegistration(timeoutMs = 3000): Promise<ServiceWorkerRegistration | null> {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return null;
  const timeout = new Promise<null>((resolve) => {
    window.setTimeout(() => resolve(null), timeoutMs);
  });
  return Promise.race([navigator.serviceWorker.ready, timeout]);
}

export async function getBrowserPushSubscription(): Promise<PushSubscription | null> {
  if (!isBrowserPushSupported()) return null;
  const reg = await getSwRegistration(3000);
  if (!reg?.pushManager) return null;
  return reg.pushManager.getSubscription();
}

export async function subscribeThisBrowser(
  vapidPublicKey: string,
): Promise<SerializedPushSubscription> {
  if (!isBrowserPushSupported()) {
    throw new Error("Trình duyệt không hỗ trợ Web Push hoặc chưa dùng HTTPS.");
  }
  const permission = await Notification.requestPermission();
  if (permission !== "granted") {
    throw new Error("Bạn chưa cấp quyền hiển thị thông báo cho trình duyệt.");
  }
  const reg = await getSwRegistration(5000);
  if (!reg?.pushManager) {
    throw new Error("Service Worker chưa sẵn sàng. Hãy tải lại trang hoặc cài PWA ra màn hình chính.");
  }
  const existing = await reg.pushManager.getSubscription();
  const sub =
    existing ??
    (await reg.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(vapidPublicKey) as BufferSource,
    }));
  return {
    endpoint: sub.endpoint,
    p256dh: arrayBufferToBase64Url(sub.getKey("p256dh")),
    auth: arrayBufferToBase64Url(sub.getKey("auth")),
    user_agent: navigator.userAgent,
  };
}

export async function unsubscribeThisBrowser(): Promise<string | null> {
  const sub = await getBrowserPushSubscription();
  if (!sub) return null;
  const endpoint = sub.endpoint;
  await sub.unsubscribe();
  return endpoint;
}
