"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { message, workspaceApi } from "@/lib/api";

export type Option = {
  id: string;
  name: string;
  variants?: { code: string; name: string }[];
  addons?: { id: string; name: string; max_quantity: number }[];
};
export type Choice = {
  service_id: string;
  variant_code: string | null;
  specialist_id: string | null;
  addons: { id: string; quantity: number }[];
};
export type Slot = {
  start: string;
  end: string;
  price_minor: number | null;
  deposit_minor?: number;
  steps: {
    service_name: string;
    specialist_name: string;
    start: string;
    end: string;
  }[];
};

export const labels: Record<string, string> = {
  PENDING_CONFIRMATION: "Pendiente de confirmación",
  PENDING_DEPOSIT: "Pendiente de anticipo",
  CONFIRMED: "Confirmada",
  CHECKED_IN: "Cliente presente",
  IN_PROGRESS: "En atención",
  COMPLETED: "Completada",
  CANCELLED: "Cancelada",
  NO_SHOW: "Cliente ausente",
  PENDING: "Pendiente",
  WAITING: "En espera",
};

export function dateKey(timezone: string, instant: Date | string = new Date()) {
  return new Intl.DateTimeFormat("sv-SE", {
    timeZone: timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(instant));
}

export function addDays(day: string, count: number) {
  const time = new Date(day + "T12:00:00Z");
  time.setUTCDate(time.getUTCDate() + count);
  return time.toISOString().slice(0, 10);
}

export function zoned(day: string, time: string, timezone: string) {
  const source = Date.parse(day + "T" + time + ":00Z");
  const parts = new Intl.DateTimeFormat("sv-SE", {
    timeZone: timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  });
  let timestamp = source;
  for (let attempt = 0; attempt < 3; attempt++) {
    const local = parts.format(new Date(timestamp)).replace(" ", "T");
    const correction = source - Date.parse(local + "Z");
    if (correction === 0) break;
    timestamp += correction;
  }
  return new Date(timestamp).toISOString();
}

export function clock(value: string, zone: string) {
  return new Intl.DateTimeFormat("es-GT", {
    timeZone: zone,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date(value));
}

export function amount(value: number | null | undefined, currency = "GTQ") {
  return value == null
    ? "Sujeto a cotización"
    : new Intl.NumberFormat("es-GT", {
        style: "currency",
        currency,
      }).format(value / 100);
}

export function request(
  method: string,
  body?: unknown,
  headers?: HeadersInit,
): RequestInit {
  return {
    method,
    body: body === undefined ? undefined : JSON.stringify(body),
    headers,
  };
}

export function SearchOptions({
  scope,
  branch,
  kind,
  label,
  value,
  onChange,
}: {
  scope: string;
  branch: string;
  kind: string;
  label: string;
  value: Option | null;
  onChange: (item: Option | null) => void;
}) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState(1);
  const options = useQuery({
    queryKey: ["booking-options", scope, branch, kind, query, page],
    enabled: open && !!branch,
    queryFn: () =>
      workspaceApi<{ items: Option[]; has_more: boolean }>(
        scope,
        "/tenant/calendar/options/" +
          kind +
          "?" +
          new URLSearchParams({
            branch_id: branch,
            q: query,
            page: String(page),
          }),
      ),
  });
  return (
    <div className="booking-picker">
      <label>
        {label}
        <input
          value={open ? query : (value?.name ?? "")}
          autoComplete="off"
          onFocus={() => {
            setOpen(true);
            setQuery("");
            setPage(1);
          }}
          onChange={(event) => {
            setQuery(event.target.value);
            setPage(1);
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape") setOpen(false);
          }}
          placeholder="Buscar"
          aria-expanded={open}
        />
      </label>
      {open && (
        <div className="booking-options" role="group" aria-label={label}>
          {options.isPending && <p role="status">Cargando…</p>}
          {options.error && <p role="alert">{message(options.error)}</p>}
          {options.data?.items.map((item) => (
            <button
              type="button"
              className="button secondary"
              key={item.id}
              onClick={() => {
                onChange(item);
                setOpen(false);
              }}
            >
              {item.name}
            </button>
          ))}
          {options.data?.items.length === 0 && <p>Sin coincidencias.</p>}
          <div className="booking-actions">
            {page > 1 && (
              <button type="button" onClick={() => setPage(page - 1)}>
                Anterior
              </button>
            )}
            {options.data?.has_more && (
              <button type="button" onClick={() => setPage(page + 1)}>
                Más resultados
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                onChange(null);
                setOpen(false);
              }}
            >
              Limpiar
            </button>
            <button type="button" onClick={() => setOpen(false)}>
              Cerrar
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
