export interface WsEvent {
  event: string;
  payload: Record<string, unknown>;
  ts?: string;
}

export function connectParentWs(
  onEvent: (ev: WsEvent) => void,
  onVisibilityRefresh: () => void,
  onConnectionLost: () => void = () => {},
): () => void {
  let ws: WebSocket | null = null;
  let closedByUser = false;
  let retryDelay = 1000;
  let retryTimer: number | null = null;
  let pingTimer: number | null = null;

  const open = () => {
    if (closedByUser) return;
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(`${proto}//${window.location.host}/ws/parent`);

    ws.onopen = () => {
      retryDelay = 1000;
      if (pingTimer) window.clearInterval(pingTimer);
      pingTimer = window.setInterval(() => {
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ event: "ping" }));
        }
      }, 25000);
    };

    ws.onmessage = (e) => {
      try {
        const parsed = JSON.parse(String(e.data)) as WsEvent;
        if (parsed.event && parsed.event !== "pong") {
          onEvent(parsed);
        }
      } catch {
        // ignore invalid frames
      }
    };

    ws.onclose = () => {
      if (pingTimer) {
        window.clearInterval(pingTimer);
        pingTimer = null;
      }
      if (!closedByUser) {
        // The browser hides why a handshake was refused, so let the app check whether we are still logged in.
        onConnectionLost();
        retryTimer = window.setTimeout(open, retryDelay);
        retryDelay = Math.min(10000, retryDelay * 1.8);
      }
    };
  };

  const handleVisibility = () => {
    if (document.visibilityState === "visible") {
      onVisibilityRefresh();
      if (!ws || ws.readyState === WebSocket.CLOSED) {
        open();
      }
    }
  };

  document.addEventListener("visibilitychange", handleVisibility);
  open();

  return () => {
    closedByUser = true;
    document.removeEventListener("visibilitychange", handleVisibility);
    if (retryTimer) window.clearTimeout(retryTimer);
    if (pingTimer) window.clearInterval(pingTimer);
    if (ws) ws.close();
  };
}
