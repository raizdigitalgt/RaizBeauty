"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { message, workspaceApi, type Me } from "@/lib/api";
import {
  addDays,
  amount,
  dateKey,
  labels,
  request,
  SearchOptions,
  zoned,
  type Option,
} from "./shared";

type Waiting = {
  id: string;
  status: string;
  customer_name: string;
  appointment_id: string | null;
};
const waitingStates: Record<string, string> = {
  WAITING: "En espera",
  OFFERED: "Ofrecida",
  CONVERTED: "Convertida",
  EXPIRED: "Vencida",
  CANCELLED: "Cancelada",
};

export function Waitlist({ scope, me }: { scope: string; me: Me }) {
  const [branch, setBranch] = useState(
    me.branch_id ?? me.branches[0]?.id ?? "",
  );
  const zone =
    me.branches.find((item) => item.id === branch)?.timezone ??
    "America/Guatemala";
  const [customer, setCustomer] = useState<Option | null>(null);
  const [service, setService] = useState<Option | null>(null);
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");
  const [offer, setOffer] = useState({ id: "", date: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [page, setPage] = useState(1);
  const manage = me.permissions.includes("tenant.waitlist.manage");
  const data = useQuery({
    queryKey: ["waiting", scope, branch, page],
    enabled: !!branch,
    queryFn: () =>
      workspaceApi<{ items: Waiting[]; has_more: boolean }>(
        scope,
        "/tenant/waitlist?branch_id=" + branch + "&page=" + page,
      ),
  });
  const fromLocal = (local: string) =>
    zoned(local.slice(0, 10), local.slice(11), zone);
  async function mutate(path: string, body?: object) {
    setBusy(true);
    setError("");
    try {
      await workspaceApi(
        scope,
        "/tenant/waitlist" + path,
        request("POST", body),
      );
      await data.refetch();
      return true;
    } catch (failure) {
      setError(message(failure));
      return false;
    } finally {
      setBusy(false);
    }
  }
  async function create(event: FormEvent) {
    event.preventDefault();
    if (!customer || !service || !first || !last) return;
    if (
      await mutate("", {
        customer_id: customer.id,
        branch_id: branch,
        start: fromLocal(first),
        end: fromLocal(last),
        services: [{ service_id: service.id }],
      })
    ) {
      setCustomer(null);
      setService(null);
      setFirst("");
      setLast("");
    }
  }
  return (
    <section className="booking-form">
      <h1>Lista de espera</h1>
      <label>
        Sucursal
        <select
          value={branch}
          onChange={(event) => {
            setBranch(event.target.value);
            setCustomer(null);
            setService(null);
            setPage(1);
          }}
        >
          {me.branches.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
        </select>
      </label>
      {manage && (
        <form className="panel booking-form" onSubmit={create}>
          <h2>Nueva solicitud</h2>
          <div className="booking-form-grid">
            <SearchOptions
              scope={scope}
              branch={branch}
              kind="customers"
              label="Cliente"
              value={customer}
              onChange={setCustomer}
            />
            <SearchOptions
              scope={scope}
              branch={branch}
              kind="services"
              label="Servicio"
              value={service}
              onChange={setService}
            />
            <label>
              Desde
              <input
                required
                type="datetime-local"
                value={first}
                onChange={(event) => setFirst(event.target.value)}
              />
            </label>
            <label>
              Hasta
              <input
                required
                type="datetime-local"
                value={last}
                onChange={(event) => setLast(event.target.value)}
              />
            </label>
          </div>
          <button
            type="submit"
            className="button primary"
            disabled={busy || !customer || !service}
          >
            Registrar solicitud
          </button>
        </form>
      )}
      {data.isPending && branch && <p role="status">Cargando solicitudes…</p>}
      {data.data?.items.length === 0 && (
        <p>No hay solicitudes en esta sucursal.</p>
      )}
      {data.data?.items.map((row) => (
        <article className="panel booking-form" key={row.id}>
          <strong>
            {row.customer_name} · {waitingStates[row.status]}
          </strong>
          {manage && (
            <div className="booking-actions">
              {row.status === "WAITING" && (
                <>
                  <label>
                    Horario para ofrecer
                    <input
                      type="datetime-local"
                      value={offer.id === row.id ? offer.date : ""}
                      onChange={(event) =>
                        setOffer({ id: row.id, date: event.target.value })
                      }
                    />
                  </label>
                  <button
                    disabled={busy || offer.id !== row.id || !offer.date}
                    onClick={() =>
                      mutate("/" + row.id + "/offer", {
                        start: fromLocal(offer.date),
                      })
                    }
                  >
                    Ofrecer horario
                  </button>
                </>
              )}
              {row.status === "OFFERED" && (
                <button
                  disabled={busy}
                  onClick={() => mutate("/" + row.id + "/convert")}
                >
                  Confirmar aceptación y crear cita
                </button>
              )}
              {["WAITING", "OFFERED"].includes(row.status) && (
                <button
                  disabled={busy}
                  onClick={() => mutate("/" + row.id + "/cancel")}
                >
                  Cancelar solicitud
                </button>
              )}
              {row.appointment_id && (
                <Link href={"/app/citas?cita=" + row.appointment_id}>
                  Ver cita
                </Link>
              )}
            </div>
          )}
        </article>
      ))}
      <div className="booking-actions">
        {page > 1 && (
          <button onClick={() => setPage(page - 1)}>Anterior</button>
        )}
        {data.data?.has_more && (
          <button onClick={() => setPage(page + 1)}>Siguiente</button>
        )}
      </div>
      {(error || data.error) && (
        <p role="alert" className="notice">
          {error || message(data.error)}
        </p>
      )}
    </section>
  );
}

type Report = {
  total: number;
  estimated_minor: number;
  currency: string;
  states: Record<string, number>;
  origins: Record<string, number>;
  days: Record<string, number>;
  services: Record<string, number>;
};
export function AppointmentReport({
  scope,
  me,
  compact = false,
}: {
  scope: string;
  me: Me;
  compact?: boolean;
}) {
  const [branchId, setBranch] = useState(
    me.branch_id ?? me.branches[0]?.id ?? "",
  );
  const zone =
    me.branches.find((item) => item.id === branchId)?.timezone ??
    "America/Guatemala";
  const [day, setDay] = useState(() => dateKey(zone));
  const params = new URLSearchParams({
    branch_id: branchId,
    start: zoned(day, "00:00", zone),
    end: zoned(addDays(day, compact ? 1 : 7), "00:00", zone),
  });
  const report = useQuery({
    queryKey: ["appointment-report", scope, params.toString()],
    enabled: !!branchId,
    queryFn: () =>
      workspaceApi<Report>(scope, "/tenant/reports/appointments?" + params),
    refetchInterval: compact ? 15000 : false,
  });
  const row = report.data;
  return (
    <section className="panel booking-form">
      <h2>{compact ? "Citas de hoy" : "Reporte de citas por semana"}</h2>
      {!compact && (
        <div className="booking-actions">
          <label>
            Sucursal
            <select
              value={branchId}
              onChange={(event) => setBranch(event.target.value)}
            >
              {me.branches.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Desde
            <input
              type="date"
              value={day}
              onChange={(event) =>
                event.target.value && setDay(event.target.value)
              }
            />
          </label>
          {me.permissions.includes("tenant.appointments.export") && (
            <a
              href={
                "/api/v1/tenant/reports/appointments?" + params + "&format=csv"
              }
            >
              Descargar CSV
            </a>
          )}
          {me.permissions.includes(
            "tenant.appointment_reports.export_advanced",
          ) && (
            <>
              <a
                href={
                  "/api/v1/tenant/reports/appointments?" +
                  params +
                  "&format=xlsx"
                }
              >
                Descargar Excel
              </a>
              <a
                href={
                  "/api/v1/tenant/reports/appointments?" +
                  params +
                  "&format=pdf"
                }
              >
                Descargar PDF
              </a>
            </>
          )}
        </div>
      )}
      {row && (
        <>
          <div className="booking-actions">
            <strong>{row.total} citas</strong>
            <span>
              Valor estimado {amount(row.estimated_minor, row.currency)}
            </span>
          </div>
          <div className="booking-actions">
            {Object.entries(row.states).map(([state, count]) => (
              <span key={state}>
                {labels[state] ?? state} · {count}
              </span>
            ))}
          </div>
          {!compact && (
            <div className="booking-form-grid">
              <section>
                <h3>Por día</h3>
                <ul>
                  {Object.entries(row.days).map(([date, count]) => (
                    <li key={date}>
                      {date} · {count}
                    </li>
                  ))}
                </ul>
              </section>
              <section>
                <h3>Por servicio</h3>
                <ul>
                  {Object.entries(row.services).map(([name, count]) => (
                    <li key={name}>
                      {name} · {count}
                    </li>
                  ))}
                </ul>
              </section>
            </div>
          )}
        </>
      )}
      {report.error && <p role="alert">{message(report.error)}</p>}
      {compact && <Link href="/app/agenda">Abrir agenda</Link>}
    </section>
  );
}

export function CustomerAppointments({
  scope,
  id,
  servicesOnly,
}: {
  scope: string;
  id: string;
  servicesOnly: boolean;
}) {
  const [page, setPage] = useState(1);
  const result = useQuery({
    queryKey: ["customer-appointments", scope, id, page],
    queryFn: () =>
      workspaceApi<{
        items: {
          id: string;
          code: string;
          status: string;
          start: string;
          timezone: string;
          currency: string;
          price_minor: number;
          services: {
            id: string;
            service_name: string;
            status: string;
            specialist_name: string;
          }[];
        }[];
        has_more: boolean;
      }>(scope, "/tenant/customers/" + id + "/appointments?page=" + page),
  });
  return (
    <section className="booking-form">
      {result.error && <p role="alert">{message(result.error)}</p>}
      {result.isPending && <p role="status">Cargando historial…</p>}
      {result.data?.items.length === 0 && <p>Sin citas registradas.</p>}
      {result.data?.items.map((row) => (
        <article className="notice" key={row.id}>
          <Link href={"/app/citas?cita=" + row.id}>{row.code}</Link> ·{" "}
          {dateKey(row.timezone, row.start)}
          {" · "}
          {labels[row.status]}
          {!servicesOnly && " · " + amount(row.price_minor, row.currency)}
          <ul>
            {row.services
              .filter((step) => !servicesOnly || step.status === "COMPLETED")
              .map((step) => (
                <li key={step.id}>
                  {step.service_name} · {step.specialist_name}
                </li>
              ))}
          </ul>
        </article>
      ))}
      <div className="booking-actions">
        {page > 1 && (
          <button onClick={() => setPage(page - 1)}>Anterior</button>
        )}
        {result.data?.has_more && (
          <button onClick={() => setPage(page + 1)}>Siguiente</button>
        )}
      </div>
    </section>
  );
}
