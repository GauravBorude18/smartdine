import { useEffect, useRef, useState } from "react";
import { getStoredToken } from "../api/axiosClient";

function buildSocketUrl(pathAndQuery) {
  const envWs = (import.meta.env.VITE_WS_BASE_URL || "").trim();
  if (envWs) {
    const base = envWs.replace(/\/+$/, "").replace(/\/ws$/, "");
    return `${base}${pathAndQuery}`;
  }
  const apiBase = import.meta.env.VITE_API_BASE_URL || "";
  if (apiBase.startsWith("http://") || apiBase.startsWith("https://")) {
    const url = new URL(apiBase);
    const proto = url.protocol === "https:" ? "wss:" : "ws:";
    return `${proto}//${url.host}${pathAndQuery}`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}${pathAndQuery}`;
}

/**
 * Connect to SmartDine WebSocket stream for live staff or customer updates.
 * Automatically reconnects on transient drops while keeping polling fallback safe.
 */
export function useSmartDineSocket({
  mode = "staff",
  qrToken = "",
  enabled = true,
  onEvent,
}) {
  const [connected, setConnected] = useState(false);
  const [lastEvent, setLastEvent] = useState(null);
  const onEventRef = useRef(onEvent);

  useEffect(() => {
    onEventRef.current = onEvent;
  }, [onEvent]);

  useEffect(() => {
    if (!enabled) {
      setConnected(false);
      return undefined;
    }

    let pathAndQuery = "";
    if (mode === "staff") {
      const token = getStoredToken("smartdine_access_token");
      if (!token) return undefined;
      pathAndQuery = `/ws/staff/?token=${encodeURIComponent(token)}`;
    } else if (mode === "customer") {
      const guestToken = getStoredToken("smartdine_guest_session");
      if (!qrToken || !guestToken) return undefined;
      pathAndQuery = `/ws/customer/${encodeURIComponent(qrToken)}/?guest_session=${encodeURIComponent(guestToken)}`;
    } else {
      return undefined;
    }

    let ws = null;
    let reconnectTimer = null;
    let closedByHook = false;
    let retryDelayMs = 1500;

    const connect = () => {
      if (closedByHook) return;
      try {
        ws = new WebSocket(buildSocketUrl(pathAndQuery));
      } catch {
        return;
      }

      ws.onopen = () => {
        setConnected(true);
        retryDelayMs = 1500;
      };

      ws.onmessage = (evt) => {
        try {
          const payload = JSON.parse(evt.data);
          setLastEvent(payload);
          if (payload?.event && payload.event !== "CONNECTED" && onEventRef.current) {
            onEventRef.current(payload);
          }
        } catch {
          // ignore malformed messages
        }
      };

      ws.onclose = () => {
        setConnected(false);
        if (!closedByHook) {
          reconnectTimer = setTimeout(connect, retryDelayMs);
          retryDelayMs = Math.min(retryDelayMs * 1.5, 10000);
        }
      };

      ws.onerror = () => {
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.close();
        }
      };
    };

    connect();

    return () => {
      closedByHook = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (ws) {
        try {
          ws.close();
        } catch {
          // ignore
        }
      }
      setConnected(false);
    };
  }, [mode, qrToken, enabled]);

  return { connected, lastEvent };
}
