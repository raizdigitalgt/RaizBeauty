"use client";

import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

export function useAgendaLive(scope: string) {
  const cache = useQueryClient();
  const [state, setState] = useState("Reconectando");
  useEffect(() => {
    let socket: WebSocket | undefined;
    let timer: ReturnType<typeof setTimeout>;
    let disposed = false;
    let failures = 0;
    let cursor: number | undefined;
    function sync() {
      for (const key of [
        "agenda",
        "agenda-staff",
        "appointment",
        "appointment-history",
        "appointment-deposits",
        "appointment-communications",
        "waiting",
        "series",
      ]) {
        void cache.invalidateQueries({ queryKey: [key, scope] });
      }
    }
    function connect() {
      if (disposed || !navigator.onLine) return;
      const url = new URL("/api/v1/tenant/calendar/live", window.location.href);
      url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
      url.searchParams.set("scope", scope);
      if (cursor !== undefined) url.searchParams.set("after", String(cursor));
      socket = new WebSocket(url);
      socket.onopen = () => {
        failures = 0;
        setState("Conectado");
        sync();
      };
      socket.onmessage = (event) => {
        try {
          const update = JSON.parse(event.data) as {
            cursor: number;
            events: { sequence: number }[];
          };
          if (update.events.some((item) => item.sequence > (cursor ?? -1)))
            sync();
          cursor = update.cursor;
        } catch {
          socket?.close();
        }
      };
      socket.onclose = () => {
        if (disposed) return;
        setState(
          !navigator.onLine
            ? "Sin conexión"
            : failures
              ? "Actualización periódica"
              : "Reconectando",
        );
        clearTimeout(timer);
        timer = setTimeout(connect, Math.min(30000, 1500 * 2 ** failures++));
      };
      socket.onerror = () => socket?.close();
    }
    const online = () => {
      clearTimeout(timer);
      connect();
    };
    const offline = () => {
      setState("Sin conexión");
      socket?.close();
    };
    window.addEventListener("online", online);
    window.addEventListener("offline", offline);
    timer = setTimeout(() => {
      if (navigator.onLine) connect();
      else offline();
    }, 0);
    return () => {
      disposed = true;
      clearTimeout(timer);
      socket?.close();
      window.removeEventListener("online", online);
      window.removeEventListener("offline", offline);
    };
  }, [cache, scope]);
  return state;
}
