"use client";

import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { AppointmentAccount } from "@/features/pos/workspace";
import { CalendarDays, ChevronLeft, ChevronRight, Plus } from "lucide-react";
import { toast } from "sonner";
import { Dialog } from "@/components/ui/dialog";
import { useAgendaLive } from "./live";
import { SeriesManagement } from "./operations";
import { encodedFile } from "@/features/commercial/ui";
import { message, workspaceApi, type Me } from "@/lib/api";
import {
  addDays,
  amount,
  clock,
  dateKey,
  labels,
  request,
  SearchOptions,
  zoned,
  type Option,
  type Slot,
} from "./shared";

type Step = Slot["steps"][number] & {
  id: string;
  status: string;
  specialist_id: string;
  duration: number;
};
type Appointment = {
  id: string;
  code: string;
  customer_name: string;
  branch_id: string;
  start: string;
  end: string;
  status: string;
  version: number;
  notes?: string;
  timezone: string;
  price_minor?: number;
  deposit_required?: number;
  deposit_received?: number;
  currency: string;
  services: Step[];
  series_key?: string;
};
const statuses: Record<string, [string, string][]> = {
  PENDING_CONFIRMATION: [
    ["confirm", "Confirmar"],
    ["cancel", "Cancelar"],
  ],
  PENDING_DEPOSIT: [
    ["confirm", "Confirmar"],
    ["cancel", "Cancelar"],
  ],
  CONFIRMED: [
    ["check-in", "Registrar llegada"],
    ["no-show", "Marcar ausencia"],
    ["cancel", "Cancelar"],
  ],
  CHECKED_IN: [["start", "Iniciar cita"]],
  IN_PROGRESS: [["complete", "Completar cita"]],
};
const views = {
  day: "Día",
  week: "Semana",
  month: "Mes",
  list: "Lista",
  specialist: "Por especialista",
  resource: "Por recurso",
};
type Mode = keyof typeof views;
type CalendarWorker = Option & {
  specialties: string[];
  windows: [string, string][];
};
const newLine = () => ({
  id: crypto.randomUUID(),
  service: null as Option | null,
  specialist: null as Option | null,
  variant: "",
  offset: "",
  addons: {} as Record<string, number>,
});

function BookingForm({
  scope,
  branch,
  zone,
  initialDay,
  initialTime,
  saved,
}: {
  scope: string;
  branch: string;
  zone: string;
  initialDay: string;
  initialTime?: string;
  saved: (id: string) => void;
}) {
  const [lines, setLines] = useState(() => [newLine()]);
  const [group, setGroup] = useState<Option | null>(null);
  const [person, setPerson] = useState<Option | null>(null);
  const [isNew, setIsNew] = useState(false);
  const [walkIn, setWalkIn] = useState(false);
  const [pending, setPending] = useState(false);
  const [day, setDay] = useState(initialDay);
  const [time, setTime] = useState(initialTime ?? "08:00");
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [notes, setNotes] = useState("");
  const [slots, setSlots] = useState<Slot[]>();
  const [slot, setSlot] = useState<Slot>();
  const [busy, setBusy] = useState(false);
  const [key, setKey] = useState(() => crypto.randomUUID());
  const [error, setError] = useState("");
  const [frequency, setFrequency] = useState("");
  const [count, setCount] = useState(4);
  const [until, setUntil] = useState("");
  const [weekdays, setWeekdays] = useState<number[]>([]);
  const [omit, setOmit] = useState<number[]>([]);
  const [preview, setPreview] =
    useState<{ index: number; start: string; available: boolean }[]>();
  const selection = {
    branch_id: branch,
    package_id: group?.id,
    services: lines
      .filter((line) => line.service)
      .map((line) => ({
        service_id: line.service?.id,
        specialist_id: line.specialist?.id,
        variant_code: line.variant || null,
        offset_minutes:
          !group && line.offset !== "" ? Number(line.offset) : undefined,
        addons: Object.entries(line.addons)
          .filter(([, quantity]) => quantity > 0)
          .map(([id, quantity]) => ({ id, quantity })),
      })),
  };
  function reset() {
    setSlots(undefined);
    setSlot(undefined);
    setKey(crypto.randomUUID());
    setPreview(undefined);
    setOmit([]);
  }
  function seriesBody() {
    return {
      ...selection,
      start: zoned(day, time, zone),
      customer_id: isNew ? null : person?.id,
      customer: isNew ? { name, phone } : null,
      notes,
      pending,
      frequency,
      count,
      until: until || null,
      weekdays,
      exclude: omit,
    };
  }
  async function previewSeries() {
    setBusy(true);
    setError("");
    try {
      const result = await workspaceApi<{
        occurrences: NonNullable<typeof preview>;
      }>(
        scope,
        "/tenant/appointment-series/preview",
        request("POST", { ...seriesBody(), exclude: [] }),
      );
      setPreview(result.occurrences);
      setOmit([]);
      setKey(crypto.randomUUID());
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
    }
  }
  function update(id: string, next: Partial<(typeof lines)[number]>) {
    setLines(
      lines.map((line) => (line.id === id ? { ...line, ...next } : line)),
    );
    reset();
  }
  async function search() {
    reset();
    setBusy(true);
    setError("");
    try {
      const start = walkIn ? new Date().toISOString() : zoned(day, time, zone);
      if (walkIn) {
        const result = await workspaceApi<Slot>(
          scope,
          "/tenant/availability/validate",
          request("POST", { ...selection, start }),
        );
        setSlots([result]);
        setSlot(result);
      } else {
        const result = await workspaceApi<{ items: Slot[] }>(
          scope,
          "/tenant/availability/search",
          request("POST", {
            ...selection,
            start,
            end: zoned(addDays(day, 1), "00:00", zone),
          }),
        );
        setSlots(result.items);
      }
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
    }
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (frequency) {
      setBusy(true);
      setError("");
      try {
        const result = await workspaceApi<{ appointments: string[] }>(
          scope,
          "/tenant/appointment-series",
          request("POST", seriesBody(), { "Idempotency-Key": key }),
        );
        toast.success("Serie registrada");
        saved(result.appointments[0]);
      } catch (failure) {
        setError(message(failure));
      } finally {
        setBusy(false);
      }
      return;
    }
    if (!slot) return;
    setBusy(true);
    setError("");
    try {
      const row = await workspaceApi<{ id: string }>(
        scope,
        "/tenant/appointments",
        request(
          "POST",
          {
            ...selection,
            start: slot.start,
            customer_id: isNew ? null : person?.id,
            customer: isNew ? { name, phone } : null,
            notes,
            pending,
            origin: walkIn ? "WALK_IN" : "INTERNAL",
          },
          { "Idempotency-Key": key },
        ),
      );
      toast.success("Cita registrada");
      saved(row.id);
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="booking-form" onSubmit={submit}>
      <div className="booking-actions">
        <label>
          <input
            type="checkbox"
            checked={isNew}
            onChange={(event) => setIsNew(event.target.checked)}
          />{" "}
          Registrar cliente nuevo
        </label>
        <label>
          <input
            type="checkbox"
            checked={walkIn}
            onChange={(event) => {
              setWalkIn(event.target.checked);
              reset();
            }}
          />{" "}
          Sin cita previa
        </label>
      </div>
      {isNew ? (
        <div className="booking-form-grid">
          <label>
            Nombre del cliente
            <input
              required
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
          </label>
          <label>
            Teléfono
            <input
              type="tel"
              value={phone}
              onChange={(event) => setPhone(event.target.value)}
            />
          </label>
        </div>
      ) : (
        <SearchOptions
          scope={scope}
          branch={branch}
          kind="customers"
          label="Cliente"
          value={person}
          onChange={setPerson}
        />
      )}
      <SearchOptions
        scope={scope}
        branch={branch}
        kind="packages"
        label="Paquete opcional"
        value={group}
        onChange={(value) => {
          setGroup(value);
          setLines([newLine()]);
          reset();
        }}
      />
      {lines.map((line, index) => (
        <fieldset className="booking-form-grid" key={line.id}>
          <legend>
            {group ? "Configuración de servicio del paquete" : "Servicio"}
          </legend>
          <SearchOptions
            scope={scope}
            branch={branch}
            kind="services"
            label="Buscar servicio"
            value={line.service}
            onChange={(value) =>
              update(line.id, { service: value, variant: "", addons: {} })
            }
          />
          <SearchOptions
            scope={scope}
            branch={branch}
            kind="specialists"
            label="Especialista"
            value={line.specialist}
            onChange={(value) => update(line.id, { specialist: value })}
          />
          {!group && index > 0 && (
            <label>
              Inicio relativo en minutos
              <input
                type="number"
                min="0"
                max="720"
                placeholder="Después del servicio anterior"
                value={line.offset}
                onChange={(event) =>
                  update(line.id, { offset: event.target.value })
                }
              />
            </label>
          )}
          {index > 0 && (
            <button
              type="button"
              onClick={() => {
                const next = [...lines];
                [next[index - 1], next[index]] = [next[index], next[index - 1]];
                setLines(next);
                reset();
              }}
            >
              Subir servicio
            </button>
          )}
          {!!line.service?.variants?.length && (
            <label>
              Variante
              <select
                value={line.variant}
                onChange={(event) =>
                  update(line.id, { variant: event.target.value })
                }
              >
                <option value="">Sin variante</option>
                {line.service.variants.map((variant) => (
                  <option key={variant.code} value={variant.code}>
                    {variant.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          {line.service?.addons?.map((addon) => (
            <label key={addon.id}>
              {addon.name}
              <input
                type="number"
                min="0"
                max={addon.max_quantity}
                value={line.addons[addon.id] ?? 0}
                onChange={(event) =>
                  update(line.id, {
                    addons: {
                      ...line.addons,
                      [addon.id]: Number(event.target.value),
                    },
                  })
                }
              />
            </label>
          ))}
          {lines.length > 1 && (
            <button
              type="button"
              onClick={() => {
                setLines(lines.filter((item) => item.id !== line.id));
                reset();
              }}
            >
              Quitar servicio
            </button>
          )}
        </fieldset>
      ))}
      <div className="booking-actions">
        {lines.length < 12 && (
          <button
            type="button"
            onClick={() => {
              setLines([...lines, newLine()]);
              reset();
            }}
          >
            Agregar servicio
          </button>
        )}
        {!walkIn && (
          <>
            <label>
              Fecha
              <input
                type="date"
                required
                value={day}
                onChange={(event) => {
                  setDay(event.target.value);
                  reset();
                }}
              />
            </label>
            <label>
              Desde
              <input
                type="time"
                required
                value={time}
                onChange={(event) => {
                  setTime(event.target.value);
                  reset();
                }}
              />
            </label>
          </>
        )}
        <button
          type="button"
          className="button secondary"
          onClick={frequency ? previewSeries : search}
          disabled={
            busy || (!selection.services.length && !group) || !day || !time
          }
        >
          {frequency ? "Previsualizar serie" : "Consultar disponibilidad"}
        </button>
      </div>
      {slots?.length === 0 && (
        <p role="status">
          No hay espacios disponibles en ese intervalo. Si hay inicios
          relativos, prueba quitarlos para reservar en secuencia.
        </p>
      )}
      {!walkIn && (
        <fieldset className="booking-form-grid">
          <legend>Repetición</legend>
          <label>
            Frecuencia
            <select
              aria-label="Frecuencia"
              value={frequency}
              onChange={(event) => {
                setFrequency(event.target.value);
                reset();
              }}
            >
              <option value="">Una cita</option>
              <option value="WEEKLY">Semanal</option>
              <option value="BIWEEKLY">Cada dos semanas</option>
              <option value="MONTHLY">Mensual</option>
              <option value="CUSTOM">Días específicos</option>
            </select>
          </label>
          {frequency && (
            <>
              <label>
                Ocurrencias
                <input
                  type="number"
                  min={2}
                  max={52}
                  value={count}
                  onChange={(event) => {
                    setCount(Number(event.target.value));
                    reset();
                  }}
                />
              </label>
              <label>
                Fecha final opcional
                <input
                  type="date"
                  value={until}
                  onChange={(event) => {
                    setUntil(event.target.value);
                    reset();
                  }}
                />
              </label>
              {frequency === "CUSTOM" &&
                [
                  "Lunes",
                  "Martes",
                  "Miércoles",
                  "Jueves",
                  "Viernes",
                  "Sábado",
                  "Domingo",
                ].map((name, index) => (
                  <label key={name}>
                    <input
                      type="checkbox"
                      checked={weekdays.includes(index)}
                      onChange={(event) => {
                        setWeekdays(
                          event.target.checked
                            ? [...weekdays, index]
                            : weekdays.filter((day) => day !== index),
                        );
                        reset();
                      }}
                    />{" "}
                    {name}
                  </label>
                ))}
            </>
          )}
        </fieldset>
      )}
      {preview && (
        <div className="notice" aria-label="Vista previa de la serie">
          {preview.map((item) => (
            <label key={item.index}>
              <input
                type="checkbox"
                checked={omit.includes(item.index)}
                onChange={(event) =>
                  setOmit(
                    event.target.checked
                      ? [...omit, item.index]
                      : omit.filter((value) => value !== item.index),
                  )
                }
              />
              {" Excluir "}
              {dateKey(zone, item.start)} ·{" "}
              {item.available ? "Disponible" : "En conflicto"}
            </label>
          ))}
        </div>
      )}
      {!!slots?.length && (
        <label>
          Horario disponible
          <select
            value={slot?.start ?? ""}
            onChange={(event) =>
              setSlot(slots.find((item) => item.start === event.target.value))
            }
          >
            <option value="">Selecciona un horario</option>
            {slots.map((item) => (
              <option key={item.start} value={item.start}>
                {clock(item.start, zone)}–{clock(item.end, zone)}
              </option>
            ))}
          </select>
        </label>
      )}
      {slot && (
        <section className="notice">
          <strong>Estimado {amount(slot.price_minor)}</strong>
          <p>
            Visita de{" "}
            {Math.round(
              (Date.parse(slot.end) - Date.parse(slot.start)) / 60000,
            )}{" "}
            minutos
          </p>
          <ul className="booking-timeline">
            {slot.steps.map((item, index) => (
              <li key={index}>
                {item.service_name} · {item.specialist_name} ·{" "}
                {clock(item.start, zone)}–{clock(item.end, zone)}
              </li>
            ))}
          </ul>
        </section>
      )}
      <label>
        Observaciones internas
        <textarea
          value={notes}
          maxLength={2000}
          onChange={(event) => setNotes(event.target.value)}
        />
      </label>
      {!walkIn && (
        <label>
          <input
            type="checkbox"
            checked={pending}
            onChange={(event) => setPending(event.target.checked)}
          />{" "}
          Pendiente de confirmación
        </label>
      )}
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      <button
        type="submit"
        className="button primary"
        disabled={
          busy ||
          !(isNew ? name.trim().length >= 2 : person) ||
          (frequency
            ? !preview?.some(
                (item) => item.available && !omit.includes(item.index),
              ) ||
              preview.some(
                (item) => !item.available && !omit.includes(item.index),
              )
            : !slot)
        }
      >
        {frequency ? "Registrar serie" : "Registrar cita"}
      </button>
    </form>
  );
}

function Detail({
  id,
  scope,
  me,
  changed,
}: {
  id: string;
  scope: string;
  me: Me;
  changed: () => void;
}) {
  const endpoint = "/tenant/appointments/" + id;
  const item = useQuery({
    queryKey: ["appointment", scope, id],
    queryFn: () => workspaceApi<Appointment>(scope, endpoint),
  });
  const allowed = (action: string) =>
    me.permissions.includes("tenant.appointments." + action);
  const history = useQuery({
    queryKey: ["appointment-history", scope, id],
    enabled: allowed("history.view"),
    queryFn: () =>
      workspaceApi<{ kind: string; at: string }[]>(
        scope,
        endpoint + "/history",
      ),
  });
  const communications = useQuery({
    queryKey: ["appointment-communications", scope, id],
    enabled: allowed("communications.view"),
    queryFn: () =>
      workspaceApi<
        {
          id: string;
          kind: string;
          status: string;
          scheduled_at: string;
          processed_at?: string;
          attempts: number;
          error_code?: string;
        }[]
      >(scope, endpoint + "/communications"),
  });
  const deposits = useQuery({
    queryKey: ["appointment-deposits", scope, id],
    enabled: allowed("deposits.view"),
    queryFn: () =>
      workspaceApi<{ id: string; status: string; amount_minor: number }[]>(
        scope,
        endpoint + "/deposits",
      ),
  });
  const [reason, setReason] = useState("");
  const [local, setLocal] = useState("");
  const [duration, setDuration] = useState("");
  const [note, setNote] = useState<string>();
  const [specialist, setSpecialist] = useState<Option | null>(null);
  const [deposit, setDeposit] = useState("");
  const [proof, setProof] = useState<File>();
  const [method, setMethod] = useState("CASH");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const row = item.data;
  if (!row)
    return (
      <p role={item.error ? "alert" : "status"}>
        {item.error ? message(item.error) : "Cargando cita…"}
      </p>
    );
  const full = me.permissions.includes("tenant.calendar.view_all");
  async function mutate(path: string, values: object, httpMethod = "POST") {
    setBusy(true);
    setError("");
    try {
      await workspaceApi(
        scope,
        path,
        request(httpMethod, { version: row?.version, ...values }),
      );
      await Promise.all([
        item.refetch(),
        ...(history.isEnabled ? [history.refetch()] : []),
        ...(deposits.isEnabled ? [deposits.refetch()] : []),
      ]);
      changed();
      toast.success("Cita actualizada");
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
    }
  }
  const movable = [
    "CONFIRMED",
    "PENDING_CONFIRMATION",
    "PENDING_DEPOSIT",
  ].includes(row.status);
  return (
    <div className="booking-form">
      <p>
        <strong>{row.customer_name}</strong> · {row.code} · {labels[row.status]}
        <br />
        {dateKey(row.timezone, row.start)} · {clock(row.start, row.timezone)}–
        {clock(row.end, row.timezone)}
      </p>
      {full && (
        <p>
          Estimado {amount(row.price_minor, row.currency)} · Anticipo{" "}
          {amount(row.deposit_received, row.currency)}
          {" / "}
          {amount(row.deposit_required, row.currency)}
        </p>
      )}
      {allowed("update") && (
        <label>
          Observaciones internas
          <textarea
            value={note ?? row.notes ?? ""}
            maxLength={2000}
            onChange={(event) => setNote(event.target.value)}
          />
          <button
            type="button"
            disabled={busy || note === undefined}
            onClick={() => mutate(endpoint, { notes: note }, "PATCH")}
          >
            Guardar observaciones
          </button>
        </label>
      )}
      {row.services.map((step) => (
        <section key={step.id} className="notice">
          <strong>{step.service_name}</strong> · {step.specialist_name} ·{" "}
          {labels[step.status]}
          {["CHECKED_IN", "IN_PROGRESS"].includes(row.status) && (
            <div className="booking-actions">
              {["PENDING", "WAITING"].includes(step.status) &&
                allowed("start") && (
                  <button
                    disabled={busy}
                    type="button"
                    onClick={() =>
                      mutate(endpoint + "/steps/" + step.id, {
                        status: "IN_PROGRESS",
                      })
                    }
                  >
                    Iniciar servicio
                  </button>
                )}
              {step.status === "IN_PROGRESS" && allowed("complete") && (
                <button
                  disabled={busy}
                  type="button"
                  onClick={() =>
                    mutate(endpoint + "/steps/" + step.id, {
                      status: "COMPLETED",
                    })
                  }
                >
                  Completar servicio
                </button>
              )}
            </div>
          )}
        </section>
      ))}
      {full && statuses[row.status] && (
        <div className="booking-form">
          {movable && allowed("cancel") && (
            <label>
              Motivo
              <input
                value={reason}
                onChange={(event) => setReason(event.target.value)}
              />
            </label>
          )}
          <div className="booking-actions">
            {statuses[row.status]
              .filter(([action]) => allowed(action.replaceAll("-", "_")))
              .map(([action, label]) => (
                <button
                  key={action}
                  disabled={busy || (action === "cancel" && !reason.trim())}
                  type="button"
                  onClick={() => mutate(endpoint + "/" + action, { reason })}
                >
                  {label}
                </button>
              ))}
          </div>
        </div>
      )}
      {movable && allowed("reschedule") && (
        <fieldset className="booking-form-grid">
          <legend>Reprogramar</legend>
          <label>
            Fecha y hora nueva
            <input
              type="datetime-local"
              value={local}
              onChange={(event) => setLocal(event.target.value)}
            />
          </label>
          <SearchOptions
            scope={scope}
            branch={row.branch_id}
            kind="specialists"
            label="Cambiar especialista"
            value={specialist}
            onChange={setSpecialist}
          />
          {row.services.length === 1 && allowed("update") && (
            <label>
              Duración del servicio en minutos
              <input
                type="number"
                min={1}
                max={720}
                value={duration}
                onChange={(event) => setDuration(event.target.value)}
              />
            </label>
          )}
          <button
            type="button"
            disabled={
              busy ||
              (!local && !duration) ||
              (!!duration && (Number(duration) < 1 || Number(duration) > 720))
            }
            onClick={() =>
              mutate(endpoint + "/reschedule", {
                start: local
                  ? zoned(local.slice(0, 10), local.slice(11), row.timezone)
                  : row.start,
                duration_minutes: duration ? Number(duration) : undefined,
                specialist_id: specialist?.id,
                reason,
              })
            }
          >
            Reprogramar
          </button>
        </fieldset>
      )}
      {allowed("deposits.create") && movable && (
        <fieldset className="booking-form-grid">
          <legend>Registrar anticipo</legend>
          <label>
            Monto
            <input
              type="number"
              min="0.01"
              step="0.01"
              value={deposit}
              onChange={(event) => setDeposit(event.target.value)}
            />
          </label>
          <label>
            Método
            <select
              value={method}
              onChange={(event) => setMethod(event.target.value)}
            >
              <option value="CASH">Efectivo</option>
              <option value="TRANSFER">Transferencia</option>
              <option value="DEPOSIT">Depósito</option>
              <option value="OTHER">Otro</option>
            </select>
          </label>
          <label>
            Comprobante opcional
            <input
              type="file"
              accept="application/pdf,image/png,image/jpeg"
              onChange={(event) => setProof(event.target.files?.[0])}
            />
          </label>
          <button
            type="button"
            disabled={busy || !Number(deposit)}
            onClick={async () => {
              try {
                const attachment = proof ? await encodedFile(proof) : undefined;
                await mutate(endpoint + "/deposits", {
                  amount_minor: Math.round(Number(deposit) * 100),
                  method,
                  attachment,
                });
              } catch (failure) {
                setError(
                  failure instanceof Error ? failure.message : message(failure),
                );
              }
            }}
          >
            Registrar anticipo
          </button>
        </fieldset>
      )}
      {deposits.data?.map((entry) => (
        <div key={entry.id} className="booking-actions">
          <span>
            {amount(entry.amount_minor, row.currency)} ·{" "}
            {entry.status === "UNDER_REVIEW"
              ? "En revisión"
              : (labels[entry.status] ?? entry.status)}
          </span>
          {entry.status === "UNDER_REVIEW" &&
            ["confirm", "reject"].map(
              (action) =>
                allowed("deposits." + action) && (
                  <button
                    key={action}
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      mutate("/tenant/deposits/" + entry.id + "/" + action, {
                        reason,
                      })
                    }
                  >
                    {action === "confirm"
                      ? "Confirmar anticipo"
                      : "Rechazar anticipo"}
                  </button>
                ),
            )}
        </div>
      ))}
      {!!history.data?.length && (
        <details>
          <summary>Historial</summary>
          <ul>
            {history.data.map((entry, index) => (
              <li key={index}>
                {dateKey(row.timezone, entry.at)} ·{" "}
                {entry.kind.replaceAll("_", " ")}
              </li>
            ))}
          </ul>
        </details>
      )}
      {row.status === "COMPLETED" &&
        me.permissions.includes("tenant.sales.view") && (
          <AppointmentAccount
            scope={scope}
            id={row.id}
            canCreate={me.permissions.includes("tenant.sales.create")}
          />
        )}
      {communications.isEnabled && (
        <details>
          <summary>Comunicaciones</summary>
          {communications.data?.length === 0 && (
            <p>Sin comunicaciones registradas.</p>
          )}
          {communications.error && (
            <p role="alert">{message(communications.error)}</p>
          )}
          {communications.data?.map((entry) => (
            <div key={entry.id}>
              {entry.kind.replace("appointment_", "").replaceAll("_", " ")} ·
              SMTP ·{" "}
              {
                (
                  {
                    PENDING: "En cola",
                    SENDING: "Procesando",
                    SENT: "Aceptado por SMTP",
                    SKIPPED: "Omitido",
                    FAILED: "Fallido",
                  } as Record<string, string>
                )[entry.status]
              }{" "}
              · {entry.attempts} intentos ·{" "}
              {clock(entry.scheduled_at, row.timezone)}
              {entry.processed_at &&
                " · Procesado " + clock(entry.processed_at, row.timezone)}
              {entry.error_code && " · " + entry.error_code}
              {allowed("communications.resend") &&
                ["SENT", "FAILED"].includes(entry.status) &&
                entry.kind !== "appointment_reminder" && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true);
                      setError("");
                      try {
                        await workspaceApi(
                          scope,
                          endpoint + "/communications/" + entry.id + "/resend",
                          request("POST"),
                        );
                        await communications.refetch();
                        toast.success("Correo encolado");
                      } catch (failure) {
                        setError(message(failure));
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    Reenviar
                  </button>
                )}
            </div>
          ))}
        </details>
      )}
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
    </div>
  );
}

export function Agenda({
  scope,
  me,
  route,
}: {
  scope: string;
  me: Me;
  route: string;
}) {
  const cache = useQueryClient();
  const connection = useAgendaLive(scope);
  const search = useSearchParams();
  const own = route === "mi-agenda";
  const [branch, setBranch] = useState(
    me.branch_id ?? me.branches[0]?.id ?? "",
  );
  const zone =
    me.branches.find((item) => item.id === branch)?.timezone ??
    me.tenant?.timezone ??
    "America/Guatemala";
  const [day, setDay] = useState(() => dateKey(zone));
  const [view, setView] = useState<Mode>(route === "citas" ? "list" : "day");
  const [status, setStatus] = useState("");
  const [customer, setCustomer] = useState<Option | null>(null);
  const [specialist, setSpecialist] = useState<Option | null>(null);
  const [station, setStation] = useState<Option | null>(null);
  const [creation, setCreation] = useState<{
    day: string;
    time?: string;
  } | null>(null);
  const [details, setDetails] = useState(() => search.get("cita") ?? "");
  const [resize, setResize] = useState<{
    row: Appointment;
    step: Step;
    minutes: number;
  }>();
  const [page, setPage] = useState(1);
  const [staffPage, setStaffPage] = useState(1);
  const month = day.slice(0, 7) + "-01";
  const dayMode = ["day", "specialist", "resource"].includes(view);
  const anchor = view === "month" ? month : day;
  const first = dayMode
    ? day
    : addDays(anchor, -((new Date(anchor).getUTCDay() + 6) % 7));
  const days = Array.from(
    { length: dayMode ? 1 : view === "month" ? 42 : 7 },
    (_, index) => addDays(first, index),
  );
  const parameters = new URLSearchParams({
    start: zoned(first, "00:00", zone),
    end: zoned(addDays(days.at(-1) ?? day, 1), "00:00", zone),
    page: String(page),
  });
  if (!own && branch) parameters.set("branch_id", branch);
  if (!own && status) parameters.set("status", status);
  if (view === "month") parameters.set("counts", "true");
  if (!own && customer) parameters.set("customer_id", customer.id);
  if (!own && specialist) parameters.set("specialist_id", specialist.id);
  if (!own && view === "resource" && station)
    parameters.set("resource_id", station.id);
  const appointments = useQuery({
    queryKey: ["agenda", scope, own, parameters.toString()],
    queryFn: () =>
      workspaceApi<{
        items: Appointment[];
        has_more?: boolean;
        counts?: Record<string, number>;
      }>(
        scope,
        "/tenant/calendar" + (own ? "/my-agenda" : "") + "?" + parameters,
      ),
    refetchInterval: connection === "Conectado" ? 60000 : 12000,
  });
  const staff = useQuery({
    queryKey: ["agenda-staff", scope, branch, day, specialist?.id, staffPage],
    enabled: !!branch && ["day", "specialist"].includes(view),
    queryFn: () =>
      workspaceApi<{ items: CalendarWorker[]; has_more: boolean }>(
        scope,
        "/tenant/calendar/specialists?" +
          new URLSearchParams({
            branch_id: branch,
            day,
            page: String(specialist ? 1 : staffPage),
            ...(specialist ? { specialist_id: specialist.id } : {}),
          }),
      ),
  });
  const canCreate =
    !!branch && me.permissions.includes("tenant.appointments.create");
  const canMove = me.permissions.includes("tenant.appointments.reschedule");
  const refresh = () =>
    void cache.invalidateQueries({ queryKey: ["agenda", scope] });
  const rows = appointments.data?.items ?? [];
  function shift(direction: number) {
    if (view === "month") {
      const target = new Date(month + "T12:00:00Z");
      target.setUTCMonth(target.getUTCMonth() + direction);
      setDay(target.toISOString().slice(0, 10));
    } else setDay(addDays(day, direction * (dayMode ? 1 : 7)));
    setPage(1);
  }
  async function drop(
    event: React.DragEvent,
    nextDay: string,
    worker?: string,
    time?: string,
  ) {
    event.preventDefault();
    const row = rows.find(
      (item) => item.id === event.dataTransfer.getData("text/plain"),
    );
    if (!row || !canMove) return;
    try {
      await workspaceApi(
        scope,
        "/tenant/appointments/" + row.id + "/reschedule",
        request("POST", {
          version: row.version,
          start: zoned(nextDay, time ?? clock(row.start, zone), zone),
          specialist_id: worker,
        }),
      );
      refresh();
      toast.success("Cita reprogramada");
    } catch (failure) {
      refresh();
      toast.error(message(failure));
    }
  }
  function card(row: Appointment) {
    const movable = [
      "CONFIRMED",
      "PENDING_CONFIRMATION",
      "PENDING_DEPOSIT",
    ].includes(row.status);
    return (
      <div key={row.id} className="booking-card">
        <button
          type="button"
          className="booking-event"
          draggable={canMove && movable}
          onDragStart={(event) =>
            event.dataTransfer.setData("text/plain", row.id)
          }
          onClick={() => setDetails(row.id)}
          title={row.customer_name + " · " + labels[row.status]}
        >
          <small>
            {clock(row.start, row.timezone)} · {labels[row.status]}
          </small>
          <strong>{row.customer_name}</strong>
          {row.series_key && <small>Serie recurrente</small>}
          <span>
            {row.services.map((step) => step.service_name).join(", ")}
          </span>
        </button>
        {movable &&
          canMove &&
          me.permissions.includes("tenant.appointments.update") &&
          row.services.map((step) => (
            <input
              key={step.id}
              type="range"
              min={1}
              max={720}
              step={1}
              aria-label={"Redimensionar " + step.service_name}
              value={
                resize?.row.id === row.id && resize.step.id === step.id
                  ? resize.minutes
                  : step.duration
              }
              onChange={(event) =>
                setResize({ row, step, minutes: Number(event.target.value) })
              }
            />
          ))}
      </div>
    );
  }
  const columns = staff.data?.items ?? [];
  return (
    <section className="booking-agenda">
      <header className="booking-actions booking-heading">
        <h1>{own ? "Mi agenda" : route === "citas" ? "Citas" : "Agenda"}</h1>
        <span className="muted" role="status">
          {connection}
        </span>
        <button type="button" onClick={refresh}>
          Actualizar
        </button>
        {canCreate && (
          <button
            type="button"
            className="button primary"
            onClick={() => setCreation({ day })}
          >
            <Plus size={18} /> Nueva cita
          </button>
        )}
      </header>
      {route === "citas" && branch && (
        <SeriesManagement
          scope={scope}
          branch={branch}
          zone={zone}
          open={setDetails}
          canMove={canMove}
          canCancel={me.permissions.includes("tenant.appointments.cancel")}
        />
      )}
      {resize && (
        <div
          className="panel booking-actions"
          aria-label="Vista previa de duración"
        >
          <strong>
            {resize.step.service_name} · {resize.step.duration} →{" "}
            {resize.minutes} min
          </strong>
          <button type="button" onClick={() => setResize(undefined)}>
            Descartar duración
          </button>
          <button
            type="button"
            onClick={async () => {
              try {
                await workspaceApi(
                  scope,
                  "/tenant/appointments/" + resize.row.id + "/reschedule",
                  request("POST", {
                    version: resize.row.version,
                    start: resize.row.start,
                    step_id: resize.step.id,
                    duration_minutes: resize.minutes,
                  }),
                );
                toast.success("Duración actualizada");
              } catch (failure) {
                toast.error(message(failure));
              } finally {
                setResize(undefined);
                refresh();
              }
            }}
          >
            Confirmar duración
          </button>
        </div>
      )}
      <div className="panel booking-form">
        <div className="booking-actions">
          <button
            type="button"
            aria-label="Período anterior"
            onClick={() => shift(-1)}
          >
            <ChevronLeft size={20} />
          </button>
          <button
            type="button"
            onClick={() => {
              setDay(dateKey(zone));
              setPage(1);
            }}
          >
            <CalendarDays size={16} /> Hoy
          </button>
          <button
            type="button"
            aria-label="Período siguiente"
            onClick={() => shift(1)}
          >
            <ChevronRight size={20} />
          </button>
          <label>
            Fecha
            <input
              type="date"
              value={day}
              onChange={(event) => {
                if (event.target.value) setDay(event.target.value);
                setPage(1);
              }}
            />
          </label>
          <label>
            Vista
            <select
              value={view}
              onChange={(event) => {
                setView(event.target.value as Mode);
                setPage(1);
              }}
            >
              {Object.entries(views)
                .filter(
                  ([key]) => !own || ["day", "week", "list"].includes(key),
                )
                .map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
            </select>
          </label>
          {!own && (
            <>
              <label>
                Sucursal
                <select
                  value={branch}
                  onChange={(event) => {
                    setBranch(event.target.value);
                    setCustomer(null);
                    setSpecialist(null);
                    setStation(null);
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
              <label>
                Estado
                <select
                  value={status}
                  onChange={(event) => {
                    setStatus(event.target.value);
                    setPage(1);
                  }}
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
            </>
          )}
        </div>
        {!own && !!branch && (
          <div className="booking-form-grid">
            {me.permissions.includes("tenant.customers.view") && (
              <SearchOptions
                scope={scope}
                branch={branch}
                kind="customers"
                label="Filtrar por cliente"
                value={customer}
                onChange={(value) => {
                  setCustomer(value);
                  setPage(1);
                }}
              />
            )}
            <SearchOptions
              scope={scope}
              branch={branch}
              kind="specialists"
              label="Filtrar por especialista"
              value={specialist}
              onChange={(value) => {
                setSpecialist(value);
                setPage(1);
              }}
            />
            {view === "resource" && (
              <SearchOptions
                scope={scope}
                branch={branch}
                kind="resources"
                label="Recurso"
                value={station}
                onChange={(value) => {
                  setStation(value);
                  setPage(1);
                }}
              />
            )}
          </div>
        )}
      </div>
      {appointments.error && (
        <p role="alert" className="notice">
          {message(appointments.error)}
        </p>
      )}
      {appointments.isPending && <p role="status">Cargando agenda…</p>}
      {view === "month" ? (
        <div className="booking-month">
          {days.map((key) => (
            <button
              type="button"
              key={key}
              onClick={() => {
                setDay(key);
                setView("day");
                setPage(1);
              }}
            >
              <strong>{key.slice(-2)}</strong>
              <small>{appointments.data?.counts?.[key] ?? 0} citas</small>
            </button>
          ))}
        </div>
      ) : view === "list" ? (
        <div className="booking-list">{rows.map(card)}</div>
      ) : (
        <div className="booking-columns">
          {["day", "specialist"].includes(view) && columns.length
            ? columns.map((person) => (
                <section
                  key={person.id}
                  className="panel booking-column"
                  onDragOver={(event) => event.preventDefault()}
                  onDrop={(event) => drop(event, day, person.id)}
                >
                  <h2>{person.name}</h2>
                  {person.specialties.length > 0 && (
                    <small>{person.specialties.join(", ")}</small>
                  )}
                  {person.windows.length === 0 ? (
                    <p className="muted">Sin jornada disponible</p>
                  ) : (
                    <ul
                      className="booking-hours"
                      aria-label="Jornada disponible"
                    >
                      {person.windows.map(([start, end]) => (
                        <li key={start}>
                          {clock(start, zone)}–{clock(end, zone)}
                        </li>
                      ))}
                    </ul>
                  )}
                  {rows
                    .filter((row) =>
                      row.services.some(
                        (item) => item.specialist_id === person.id,
                      ),
                    )
                    .map(card)}
                  {canCreate &&
                    person.windows
                      .map(([start]) => clock(start, zone))
                      .map((time) => (
                        <button
                          key={time}
                          type="button"
                          className="booking-time"
                          onDrop={(event) => {
                            event.stopPropagation();
                            void drop(event, day, person.id, time);
                          }}
                          onClick={() => setCreation({ day, time })}
                        >
                          {time}
                        </button>
                      ))}
                </section>
              ))
            : days.map((key) => (
                <section
                  key={key}
                  className="panel booking-column"
                  onDragOver={(event) => event.preventDefault()}
                  onDrop={(event) => drop(event, key)}
                >
                  <h2>
                    {new Intl.DateTimeFormat("es-GT", {
                      dateStyle: "medium",
                      timeZone: "UTC",
                    }).format(new Date(key + "T12:00Z"))}
                  </h2>
                  {rows
                    .filter((row) => dateKey(zone, row.start) === key)
                    .map(card)}
                  {canCreate && (
                    <button
                      type="button"
                      className="booking-time"
                      onClick={() => setCreation({ day: key })}
                    >
                      Buscar un espacio
                    </button>
                  )}
                </section>
              ))}
        </div>
      )}
      {!appointments.isPending && !rows.length && !appointments.error && (
        <p className="muted">No hay citas en este período.</p>
      )}
      {page > 1 && (
        <button onClick={() => setPage(page - 1)}>Página anterior</button>
      )}
      {appointments.data?.has_more && (
        <button onClick={() => setPage(page + 1)}>Página siguiente</button>
      )}
      {["day", "specialist"].includes(view) && !specialist && staffPage > 1 && (
        <button type="button" onClick={() => setStaffPage(staffPage - 1)}>
          Especialistas anteriores
        </button>
      )}
      {staff.data?.has_more && !specialist && (
        <button type="button" onClick={() => setStaffPage(staffPage + 1)}>
          Más especialistas
        </button>
      )}
      <Dialog
        title="Nueva cita"
        description="Selecciona al cliente, los servicios y un horario disponible."
        open={!!creation}
        onOpenChange={(open) => !open && setCreation(null)}
      >
        {creation && (
          <BookingForm
            scope={scope}
            branch={branch}
            zone={zone}
            initialDay={creation.day}
            initialTime={creation.time}
            saved={(id) => {
              setCreation(null);
              setDetails(id);
              refresh();
            }}
          />
        )}
      </Dialog>
      <Dialog
        title="Detalle de cita"
        description="Servicios, historial y acciones disponibles."
        open={!!details}
        onOpenChange={(open) => !open && setDetails("")}
      >
        {details && (
          <Detail
            key={details}
            id={details}
            scope={scope}
            me={me}
            changed={refresh}
          />
        )}
      </Dialog>
    </section>
  );
}
