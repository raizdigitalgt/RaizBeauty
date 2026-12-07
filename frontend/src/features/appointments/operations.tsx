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
const templateKinds = {
  appointment_confirmed: "Confirmación",
  appointment_requested: "Solicitud",
  appointment_reminder: "Recordatorio",
  appointment_deposit_required: "Anticipo requerido",
  appointment_deposit_received: "Comprobante recibido",
  appointment_deposit_confirmed: "Anticipo confirmado",
  appointment_deposit_rejected: "Anticipo rechazado",
  appointment_rescheduled: "Reprogramación",
  appointment_cancelled: "Cancelación",
  appointment_slot_offered: "Oferta de horario",
  appointment_series_confirmed: "Serie registrada",
  appointment_completed: "Cita completada",
};

export function BookingRules({
  scope,
  branch,
  rules,
  changed,
}: {
  scope: string;
  branch: string;
  rules: Record<string, unknown>;
  changed: () => void;
}) {
  const pairs = (rules.parallel_services ?? []) as {
    branch_id: string;
    service_ids: string[];
  }[];
  const [first, setFirst] = useState<Option | null>(null);
  const [second, setSecond] = useState<Option | null>(null);
  const [reminders, setReminders] = useState(
    ((rules.reminder_minutes ?? [1440, 120]) as number[]).join(", "),
  );
  const [publicParallel, setPublicParallel] = useState(
    Boolean(rules.public_parallel),
  );
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const templates = (rules.appointment_templates ?? {}) as Record<
    string,
    [string, string]
  >;
  const [template, setTemplate] = useState("appointment_confirmed");
  const [content, setContent] = useState<[string, string]>(
    () => templates[template] ?? ["", ""],
  );
  async function save(values: object) {
    setSaving(true);
    setError("");
    setSaved(false);
    try {
      await workspaceApi(
        scope,
        "/tenant/booking-settings",
        request("PATCH", values),
      );
      changed();
      setSaved(true);
    } catch (failure) {
      setError(message(failure));
    } finally {
      setSaving(false);
    }
  }
  return (
    <section className="booking-form">
      <h3>Servicios compatibles</h3>
      <p>
        Autoriza únicamente servicios que el mismo cliente puede recibir juntos
        en esta sucursal.
      </p>
      {!!branch && (
        <div className="booking-form-grid">
          <SearchOptions
            scope={scope}
            branch={branch}
            kind="services"
            label="Primer servicio compatible"
            value={first}
            onChange={setFirst}
          />
          <SearchOptions
            scope={scope}
            branch={branch}
            kind="services"
            label="Segundo servicio compatible"
            value={second}
            onChange={setSecond}
          />
          <button
            type="button"
            disabled={saving || !first || !second || first.id === second.id}
            onClick={() =>
              first &&
              second &&
              save({
                parallel_services: [
                  ...pairs,
                  { branch_id: branch, service_ids: [first.id, second.id] },
                ],
              })
            }
          >
            Autorizar combinación
          </button>
        </div>
      )}
      <ul>
        {pairs.map(
          (pair, index) =>
            pair.branch_id === branch && (
              <li key={pair.service_ids.join(":")}>
                {pair.service_ids.join(" · ")}{" "}
                <button
                  type="button"
                  disabled={saving}
                  onClick={() =>
                    save({
                      parallel_services: pairs.filter(
                        (_, position) => position !== index,
                      ),
                    })
                  }
                >
                  Quitar autorización
                </button>
              </li>
            ),
        )}
      </ul>
      <div className="booking-actions">
        <label>
          Recordatorios en minutos
          <input
            value={reminders}
            onChange={(event) => setReminders(event.target.value)}
            aria-describedby="booking-reminder-example"
          />
        </label>
        <span id="booking-reminder-example">Ej. 1440, 120</span>
        <label>
          <input
            type="checkbox"
            checked={publicParallel}
            onChange={(event) => setPublicParallel(event.target.checked)}
          />{" "}
          Permitir simultaneidad en el portal
        </label>
        <button
          type="button"
          disabled={saving}
          onClick={() =>
            save({
              reminder_minutes: reminders
                .split(",")
                .filter((value) => value.trim())
                .map(Number),
              public_parallel: publicParallel,
            })
          }
        >
          Guardar recordatorios y portal
        </button>
      </div>
      <details className="panel booking-form">
        <summary>Plantillas de citas</summary>
        <label>
          Mensaje
          <select
            value={template}
            onChange={(event) => {
              setTemplate(event.target.value);
              setContent(templates[event.target.value] ?? ["", ""]);
            }}
          >
            {Object.entries(templateKinds).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Asunto
          <input
            maxLength={160}
            value={content[0]}
            onChange={(event) => setContent([event.target.value, content[1]])}
          />
        </label>
        <label>
          Contenido
          <textarea
            maxLength={4000}
            value={content[1]}
            onChange={(event) => setContent([content[0], event.target.value])}
          />
        </label>
        <p className="muted">
          Variables disponibles{" "}
          {Object.keys({
            negocio: 1,
            cliente: 1,
            servicios: 1,
            especialistas: 1,
            fecha: 1,
            hora: 1,
            direccion: 1,
            codigo: 1,
            contacto: 1,
            llegada: 1,
            cancelacion: 1,
          })
            .map((value) => "{{" + value + "}}")
            .join(" · ")}
        </p>
        <button
          type="button"
          disabled={saving || content.some((value) => !value.trim())}
          onClick={() =>
            save({
              appointment_templates: { ...templates, [template]: content },
            })
          }
        >
          Guardar plantilla
        </button>
        {templates[template] && (
          <button
            type="button"
            disabled={saving}
            onClick={() => {
              const values = { ...templates };
              delete values[template];
              void save({ appointment_templates: values });
              setContent(["", ""]);
            }}
          >
            Restaurar plantilla predeterminada
          </button>
        )}
      </details>
      {saved && <p role="status">Políticas actualizadas</p>}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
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
type Series = {
  id: string;
  customer: string;
  frequency?: string;
  services: string[];
  specialists: string[];
  states: Record<string, number>;
  items: { id: string; start: string; version: number; status: string }[];
};

export function SeriesManagement({
  scope,
  branch,
  zone,
  open,
  canMove,
  canCancel,
}: {
  scope: string;
  branch: string;
  zone: string;
  open: (id: string) => void;
  canMove: boolean;
  canCancel: boolean;
}) {
  const [visible, setVisible] = useState(false);
  const [page, setPage] = useState(1);
  const [requestEdit, setRequestEdit] = useState({
    id: "",
    date: "",
    reason: "",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const items = useQuery({
    queryKey: ["series", scope, branch, page],
    enabled: visible,
    queryFn: () =>
      workspaceApi<{ items: Series[]; has_more: boolean }>(
        scope,
        "/tenant/appointment-series?branch_id=" + branch + "&page=" + page,
      ),
  });
  async function change(path: string, body?: unknown) {
    setBusy(true);
    setError("");
    try {
      await workspaceApi(
        scope,
        "/tenant/appointment-series/" + path,
        request("POST", body),
      );
      setRequestEdit({ id: "", date: "", reason: "" });
      await items.refetch();
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <details
      className="panel"
      onToggle={(event) => setVisible(event.currentTarget.open)}
    >
      <summary>Series recurrentes</summary>
      {items.data?.items.length === 0 && <p>Sin series recurrentes.</p>}
      {items.data?.items.map((series) => (
        <article key={series.id} className="booking-form panel">
          <h3>
            {series.customer} · {series.items.length} citas
          </h3>
          <p>
            {(
              {
                WEEKLY: "Semanal",
                BIWEEKLY: "Quincenal",
                MONTHLY: "Mensual",
                CUSTOM: "Días específicos",
              } as Record<string, string>
            )[series.frequency ?? ""] ?? "Serie previa"}
            {" · "}
            {series.services.join(", ")} · {series.specialists.join(", ")}
          </p>
          <p>
            {Object.entries(series.states)
              .map(([state, count]) => labels[state] + " " + count)
              .join(" · ")}
          </p>
          {series.items.map((item) => (
            <div className="booking-actions" key={item.id}>
              <button type="button" onClick={() => open(item.id)}>
                {dateKey(zone, item.start)} · {labels[item.status]}
              </button>
              {canMove &&
                Date.parse(item.start) > Date.now() &&
                [
                  "CONFIRMED",
                  "PENDING_CONFIRMATION",
                  "PENDING_DEPOSIT",
                ].includes(item.status) && (
                  <button
                    type="button"
                    onClick={() =>
                      setRequestEdit({ id: item.id, date: "", reason: "" })
                    }
                  >
                    Esta cita y las futuras
                  </button>
                )}
              {requestEdit.id === item.id && (
                <>
                  <label>
                    Nueva fecha y hora
                    <input
                      type="datetime-local"
                      value={requestEdit.date}
                      onChange={(event) =>
                        setRequestEdit({
                          ...requestEdit,
                          date: event.target.value,
                        })
                      }
                    />
                  </label>
                  <button
                    type="button"
                    disabled={busy || !requestEdit.date}
                    onClick={() =>
                      change(series.id + "/reschedule/" + item.id, {
                        start: zoned(
                          requestEdit.date.slice(0, 10),
                          requestEdit.date.slice(11),
                          zone,
                        ),
                        version: item.version,
                      })
                    }
                  >
                    Confirmar cambio futuro
                  </button>
                </>
              )}
            </div>
          ))}
          {canCancel && (
            <div className="booking-actions">
              <label>
                Motivo de cancelación de la serie
                <input
                  value={requestEdit.id === series.id ? requestEdit.reason : ""}
                  onChange={(event) =>
                    setRequestEdit({
                      id: series.id,
                      reason: event.target.value,
                      date: "",
                    })
                  }
                />
              </label>
              <button
                type="button"
                disabled={
                  busy ||
                  requestEdit.id !== series.id ||
                  !requestEdit.reason.trim()
                }
                onClick={() =>
                  change(
                    series.id +
                      "/cancel?reason=" +
                      encodeURIComponent(requestEdit.reason),
                  )
                }
              >
                Cancelar todas las futuras
              </button>
            </div>
          )}
        </article>
      ))}
      {page > 1 && (
        <button type="button" onClick={() => setPage(page - 1)}>
          Series anteriores
        </button>
      )}
      {items.data?.has_more && (
        <button type="button" onClick={() => setPage(page + 1)}>
          Más series
        </button>
      )}
      {(error || items.error) && (
        <p role="alert">{error || message(items.error)}</p>
      )}
    </details>
  );
}

function ConsolidatedReport({ scope, me }: { scope: string; me: Me }) {
  const zone = me.tenant?.timezone ?? "America/Guatemala";
  const [from, setFrom] = useState(() => addDays(dateKey(zone), -6));
  const [until, setUntil] = useState(() => dateKey(zone));
  const [branches, setBranches] = useState<string[]>([]);
  const [state, setState] = useState("");
  const [origin, setOrigin] = useState("");
  const params = new URLSearchParams({
    start: zoned(from, "00:00", zone),
    end: zoned(addDays(until, 1), "00:00", zone),
  });
  for (const branch of branches) params.append("branch_id", branch);
  if (state) params.set("status", state);
  if (origin) params.set("origin", origin);
  const url = "/tenant/reports/consolidated-appointments?" + params;
  const result = useQuery({
    queryKey: ["consolidated", scope, params.toString()],
    queryFn: () =>
      workspaceApi<{
        total: number;
        occupancy_percent: number | null;
        resources_percent: number | null;
        branches: {
          branch_id: string;
          name: string;
          total: number;
          occupancy_percent: number | null;
          states: Record<string, number>;
          origins: Record<string, number>;
        }[];
        money: Record<
          string,
          { estimated_minor: number; confirmed_deposits_minor: number }
        >;
      }>(scope, url),
  });
  return (
    <section className="panel booking-form">
      <h2>Reporte consolidado</h2>
      <fieldset className="booking-form-grid">
        <legend>Sucursales</legend>
        {me.branches.map((branch) => (
          <label key={branch.id}>
            <input
              type="checkbox"
              checked={branches.includes(branch.id)}
              onChange={(event) =>
                setBranches(
                  event.target.checked
                    ? [...branches, branch.id]
                    : branches.filter((id) => id !== branch.id),
                )
              }
            />{" "}
            {branch.name}
          </label>
        ))}
        {!branches.length && <small>Todas las sucursales autorizadas</small>}
      </fieldset>
      <div className="booking-actions">
        <label>
          Desde
          <input
            type="date"
            value={from}
            onChange={(event) =>
              event.target.value && setFrom(event.target.value)
            }
          />
        </label>
        <label>
          Hasta
          <input
            type="date"
            value={until}
            onChange={(event) =>
              event.target.value && setUntil(event.target.value)
            }
          />
        </label>
        <label>
          Estado
          <select
            value={state}
            onChange={(event) => setState(event.target.value)}
          >
            <option value="">Todos</option>
            {Object.entries(labels)
              .slice(0, 8)
              .map(([key, name]) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))}
          </select>
        </label>
        <label>
          Origen
          <select
            value={origin}
            onChange={(event) => setOrigin(event.target.value)}
          >
            <option value="">Todos</option>
            <option value="INTERNAL">Interna</option>
            <option value="PUBLIC">Portal</option>
            <option value="WALK_IN">Sin cita previa</option>
          </select>
        </label>
      </div>
      {result.error && <p role="alert">{message(result.error)}</p>}
      {result.data && (
        <>
          <p>
            {result.data.total} citas · Ocupación{" "}
            {result.data.occupancy_percent ?? "—"} % · Recursos{" "}
            {result.data.resources_percent ?? "—"} %
          </p>
          {Object.entries(result.data.money).map(([currency, row]) => (
            <p key={currency}>
              Estimado {amount(row.estimated_minor, currency)}
              {" · "}Anticipos confirmados{" "}
              {amount(row.confirmed_deposits_minor, currency)}
            </p>
          ))}
          <ul>
            {result.data.branches.map((row) => (
              <li key={row.branch_id}>
                {row.name} · {row.total} citas · {row.occupancy_percent ?? "—"}{" "}
                %
              </li>
            ))}
          </ul>
        </>
      )}
      <div className="booking-actions">
        {me.permissions.includes("tenant.appointments.export") && (
          <a href={"/api/v1" + url + "&format=csv"}>Exportar CSV</a>
        )}
        {me.permissions.includes(
          "tenant.appointment_reports.export_advanced",
        ) &&
          ["xlsx", "pdf"].map((format) => (
            <a key={format} href={"/api/v1" + url + "&format=" + format}>
              Exportar {format === "xlsx" ? "Excel" : "PDF"}
            </a>
          ))}
      </div>
    </section>
  );
}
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
      {!compact &&
        me.permissions.includes("tenant.appointment_reports.consolidated") && (
          <ConsolidatedReport scope={scope} me={me} />
        )}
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
