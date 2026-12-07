"use client";

import { useEffect, useState, type FormEvent } from "react";
import { api, message } from "@/lib/api";
import {
  addDays,
  amount,
  clock,
  dateKey,
  labels,
  request,
  zoned,
  type Option,
  type Slot,
} from "./shared";

type BranchChoice = Option & { timezone: string };
type PublicOption = Option & { branches: string[] };
export type PublicOptions = {
  branches: BranchChoice[];
  services: PublicOption[];
  packages: (PublicOption & {
    steps: { service_id: string; variant_codes: string[] }[];
  })[];
  specialists: PublicOption[];
  currency: string;
  rules: {
    choose_specialist: boolean;
    automatic_specialist: boolean;
    multiple_services: boolean;
    public_parallel: boolean;
    require_email: boolean;
    cancellation: string;
    rescheduling: string;
    public_cancel: boolean;
    public_reschedule: boolean;
  };
};
type Hold = { id: string; expires_at: string; summary: Slot };
type Receipt = {
  code: string;
  start: string;
  end: string;
  timezone: string;
  status: string;
  version: number;
  price_minor: number | null;
  currency: string;
  services: Slot["steps"];
};
const emptyLine = () => ({
  key: crypto.randomUUID(),
  service: "",
  specialist: "",
  variant: "",
  offset: "",
  addons: {} as Record<string, number>,
});
const sessionToken = () =>
  [...crypto.getRandomValues(new Uint8Array(32))]
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("");

export function PublicBooking({
  slug,
  options,
}: {
  slug: string;
  options: PublicOptions;
}) {
  const [branchId, setBranch] = useState(options.branches[0]?.id ?? "");
  const branch = options.branches.find((item) => item.id === branchId);
  const zone = branch?.timezone ?? "America/Guatemala";
  const [day, setDay] = useState(() => dateKey(zone));
  const [lines, setLines] = useState(() => [emptyLine()]);
  const [packageId, setPackage] = useState("");
  const packages = options.packages ?? [];
  const selectedPackage = packages.find((item) => item.id === packageId);
  const [slots, setSlots] = useState<Slot[]>();
  const [hold, setHold] = useState<Hold>();
  const [remaining, setRemaining] = useState(0);
  const [contact, setContact] = useState({ name: "", phone: "", email: "" });
  const [notes, setNotes] = useState("");
  const [agree, setAgree] = useState(false);
  const [receipt, setReceipt] = useState<Receipt>();
  const [token, setToken] = useState("");
  const [move, setMove] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [session, setSession] = useState("");
  const [confirmKey, setConfirmKey] = useState("");
  const endpoint = "/public/businesses/" + encodeURIComponent(slug);
  const selection = {
    branch_id: branchId,
    package_id: packageId || undefined,
    services: lines.map((line) => ({
      service_id: line.service,
      specialist_id: line.specialist || null,
      variant_code: line.variant || null,
      offset_minutes: line.offset === "" ? undefined : Number(line.offset),
      addons: Object.entries(line.addons)
        .filter(([, quantity]) => quantity > 0)
        .map(([id, quantity]) => ({ id, quantity })),
    })),
  };
  useEffect(() => {
    if (!hold) return;
    const timer = window.setInterval(
      () =>
        setRemaining(
          Math.max(
            0,
            Math.ceil((Date.parse(hold.expires_at) - Date.now()) / 1000),
          ),
        ),
      500,
    );
    return () => window.clearInterval(timer);
  }, [hold]);
  function updateLine(key: string, update: Partial<(typeof lines)[number]>) {
    setLines(
      lines.map((line) => (line.key === key ? { ...line, ...update } : line)),
    );
    setSlots(undefined);
  }
  async function perform(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
    }
  }
  function search(event: FormEvent) {
    event.preventDefault();
    void perform(async () => {
      const result = await api<{ items: Slot[] }>(
        endpoint + "/availability",
        request("POST", {
          ...selection,
          start: zoned(day, "00:00", zone),
          end: zoned(addDays(day, 1), "00:00", zone),
        }),
        false,
      );
      setSlots(result.items);
    });
  }
  function pick(slot: Slot) {
    void perform(async () => {
      const owner = session || sessionToken();
      setSession(owner);
      const result = await api<Hold>(
        endpoint + "/holds",
        request(
          "POST",
          {
            ...selection,
            start: slot.start,
          },
          {
            "X-Booking-Session": owner,
            "Idempotency-Key": crypto.randomUUID(),
          },
        ),
        false,
      );
      setHold(result);
      setRemaining(
        Math.ceil((Date.parse(result.expires_at) - Date.now()) / 1000),
      );
      setConfirmKey(crypto.randomUUID());
    });
  }
  function release() {
    void perform(async () => {
      if (hold && remaining > 0)
        await api(
          endpoint + "/holds/" + hold.id,
          request("DELETE", undefined, { "X-Booking-Session": session }),
          false,
        );
      setHold(undefined);
      setSlots(undefined);
      setAgree(false);
    });
  }
  function confirm(event: FormEvent) {
    event.preventDefault();
    if (!hold || remaining <= 0 || !agree) return;
    void perform(async () => {
      const result = await api<{
        appointment: Receipt;
        management_token: string;
      }>(
        endpoint + "/appointments",
        request(
          "POST",
          {
            hold_id: hold.id,
            accepted_policy: true,
            customer: { ...contact, email: contact.email || null },
            notes,
          },
          { "X-Booking-Session": session, "Idempotency-Key": confirmKey },
        ),
        false,
      );
      setReceipt(result.appointment);
      setToken(result.management_token);
      setHold(undefined);
      window.history.replaceState(
        null,
        "",
        "#gestion=" + result.management_token,
      );
    });
  }
  function load() {
    void perform(async () => {
      const key =
        new URLSearchParams(window.location.hash.slice(1)).get("gestion") ?? "";
      if (!key) throw new Error("Enlace de gestión requerido.");
      const result = await api<Receipt>(
        "/public/appointments/manage",
        { headers: { "X-Booking-Token": key } },
        false,
      );
      setReceipt(result);
      setToken(key);
    });
  }
  function manage(action: "cancel" | "reschedule") {
    if (!receipt) return;
    void perform(async () => {
      const body =
        action === "cancel"
          ? { version: receipt.version, reason: "Solicitud del cliente" }
          : {
              version: receipt.version,
              start: zoned(move.slice(0, 10), move.slice(11), receipt.timezone),
            };
      setReceipt(
        await api<Receipt>(
          "/public/appointments/" + action,
          request("POST", body, { "X-Booking-Token": token }),
          false,
        ),
      );
    });
  }
  return (
    <section className="panel booking-form" aria-labelledby="public-booking">
      <h2 id="public-booking">Reservar cita</h2>
      {!receipt && !hold && (
        <>
          <form className="booking-form" onSubmit={search}>
            <label>
              Sucursal
              <select
                value={branchId}
                onChange={(event) => {
                  setBranch(event.target.value);
                  setPackage("");
                  setLines([emptyLine()]);
                  setSlots(undefined);
                }}
              >
                {options.branches.map((item) => (
                  <option value={item.id} key={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
            </label>
            {packages.some((item) => item.branches.includes(branchId)) && (
              <label>
                Paquete
                <select
                  value={packageId}
                  onChange={(event) => {
                    const choice = packages.find(
                      (item) => item.id === event.target.value,
                    );
                    setPackage(event.target.value);
                    setSlots(undefined);
                    setLines(
                      choice
                        ? choice.steps.map((item) => ({
                            ...emptyLine(),
                            service: item.service_id,
                            variant:
                              item.variant_codes.length === 1
                                ? item.variant_codes[0]
                                : "",
                          }))
                        : [emptyLine()],
                    );
                  }}
                >
                  <option value="">Servicios individuales</option>
                  {packages
                    .filter((item) => item.branches.includes(branchId))
                    .map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name}
                      </option>
                    ))}
                </select>
              </label>
            )}
            {lines.map((line, index) => {
              const service = options.services.find(
                (item) => item.id === line.service,
              );
              const allowedVariants =
                selectedPackage?.steps[index]?.variant_codes ?? [];
              return (
                <fieldset key={line.key} className="booking-form-grid">
                  <legend>Servicio</legend>
                  <label>
                    Servicio
                    <select
                      aria-label="Servicio"
                      disabled={!!selectedPackage}
                      required
                      value={line.service}
                      onChange={(event) =>
                        updateLine(line.key, {
                          service: event.target.value,
                          variant: "",
                          addons: {},
                        })
                      }
                    >
                      <option value="">Elige un servicio</option>
                      {options.services
                        .filter((item) => item.branches.includes(branchId))
                        .map((item) => (
                          <option key={item.id} value={item.id}>
                            {item.name}
                          </option>
                        ))}
                    </select>
                  </label>
                  {!!service?.variants?.length && (
                    <label>
                      Variante
                      <select
                        required={allowedVariants.length > 0}
                        value={line.variant}
                        onChange={(event) =>
                          updateLine(line.key, { variant: event.target.value })
                        }
                      >
                        <option value="">Sin variante</option>
                        {service.variants
                          .filter(
                            (item) =>
                              !allowedVariants.length ||
                              allowedVariants.includes(item.code),
                          )
                          .map((item) => (
                            <option key={item.code} value={item.code}>
                              {item.name}
                            </option>
                          ))}
                      </select>
                    </label>
                  )}
                  {service?.addons?.map((item) => (
                    <label key={item.id}>
                      {item.name}
                      <input
                        type="number"
                        min="0"
                        max={item.max_quantity}
                        value={line.addons[item.id] ?? 0}
                        onChange={(event) =>
                          updateLine(line.key, {
                            addons: {
                              ...line.addons,
                              [item.id]: Number(event.target.value),
                            },
                          })
                        }
                      />
                    </label>
                  ))}
                  {options.rules.choose_specialist && (
                    <label>
                      Especialista
                      <select
                        required={!options.rules.automatic_specialist}
                        value={line.specialist}
                        onChange={(event) =>
                          updateLine(line.key, {
                            specialist: event.target.value,
                          })
                        }
                      >
                        <option value="">
                          {options.rules.automatic_specialist
                            ? "Cualquiera disponible"
                            : "Selecciona especialista"}
                        </option>
                        {options.specialists
                          .filter((item) => item.branches.includes(branchId))
                          .map((item) => (
                            <option key={item.id} value={item.id}>
                              {item.name}
                            </option>
                          ))}
                      </select>
                    </label>
                  )}
                  {options.rules.public_parallel &&
                    !selectedPackage &&
                    index > 0 && (
                      <label>
                        Inicio relativo en minutos
                        <input
                          type="number"
                          min={0}
                          max={720}
                          value={line.offset}
                          placeholder="Después del servicio anterior"
                          onChange={(event) =>
                            updateLine(line.key, { offset: event.target.value })
                          }
                        />
                      </label>
                    )}
                  {lines.length > 1 && !selectedPackage && (
                    <button
                      type="button"
                      onClick={() => {
                        setLines(lines.filter((item) => item.key !== line.key));
                        setSlots(undefined);
                      }}
                    >
                      Quitar servicio
                    </button>
                  )}
                </fieldset>
              );
            })}
            {options.rules.multiple_services &&
              !selectedPackage &&
              lines.length < 12 && (
                <button
                  type="button"
                  onClick={() => {
                    setLines([...lines, emptyLine()]);
                    setSlots(undefined);
                  }}
                >
                  Agregar servicio
                </button>
              )}
            <label>
              Fecha
              <input
                type="date"
                min={dateKey(zone)}
                required
                value={day}
                onChange={(event) => {
                  setDay(event.target.value);
                  setSlots(undefined);
                }}
              />
            </label>
            <button
              type="submit"
              className="button primary"
              disabled={busy || !branch}
            >
              Consultar horarios
            </button>
          </form>
          {slots?.length === 0 && (
            <p role="status">No hay horarios reservables en esta fecha.</p>
          )}
          {!!slots?.length && (
            <div className="booking-actions">
              {slots.map((slot) => (
                <button
                  type="button"
                  className="button secondary"
                  key={slot.start}
                  disabled={busy}
                  onClick={() => pick(slot)}
                >
                  {clock(slot.start, zone)} ·{" "}
                  {amount(slot.price_minor, options.currency)}
                </button>
              ))}
            </div>
          )}
          <button type="button" disabled={busy} onClick={load}>
            Abrir enlace de gestión
          </button>
        </>
      )}
      {hold && (
        <form className="booking-form" onSubmit={confirm}>
          <p role="status">
            {remaining > 0
              ? "Horario retenido · " + remaining + " s"
              : "El horario retenido venció."}
          </p>
          <p>
            {clock(hold.summary.start, zone)}–{clock(hold.summary.end, zone)} ·{" "}
            {amount(hold.summary.price_minor, options.currency)}
          </p>
          <ul>
            {hold.summary.steps.map((step, index) => (
              <li key={index}>
                {step.service_name} · {step.specialist_name}
              </li>
            ))}
          </ul>
          <label>
            Nombre
            <input
              autoComplete="name"
              required
              minLength={2}
              value={contact.name}
              onChange={(event) =>
                setContact({ ...contact, name: event.target.value })
              }
            />
          </label>
          <label>
            Teléfono
            <input
              autoComplete="tel"
              type="tel"
              required
              value={contact.phone}
              onChange={(event) =>
                setContact({ ...contact, phone: event.target.value })
              }
            />
          </label>
          <label>
            Correo
            <input
              autoComplete="email"
              type="email"
              required={options.rules.require_email}
              value={contact.email}
              onChange={(event) =>
                setContact({ ...contact, email: event.target.value })
              }
            />
          </label>
          <label>
            Observaciones
            <textarea
              value={notes}
              maxLength={2000}
              onChange={(event) => setNotes(event.target.value)}
            />
          </label>
          {!!options.rules.cancellation && <p>{options.rules.cancellation}</p>}
          {!!options.rules.rescheduling && <p>{options.rules.rescheduling}</p>}
          <label>
            <input
              type="checkbox"
              required
              checked={agree}
              onChange={(event) => setAgree(event.target.checked)}
            />{" "}
            Acepto las políticas de reservación del salón
          </label>
          <div className="booking-actions">
            <button type="button" onClick={release} disabled={busy}>
              Elegir otro horario
            </button>
            <button
              type="submit"
              className="button primary"
              disabled={busy || remaining <= 0 || !agree}
            >
              Enviar reservación
            </button>
          </div>
        </form>
      )}
      {receipt && (
        <div className="booking-form">
          <p>
            <strong>{receipt.code}</strong> · {labels[receipt.status]} ·{" "}
            {dateKey(receipt.timezone, receipt.start)}{" "}
            {clock(receipt.start, receipt.timezone)}
          </p>
          <p>{amount(receipt.price_minor, receipt.currency)}</p>
          <ul>
            {receipt.services.map((step, index) => (
              <li key={index}>
                {step.service_name} · {step.specialist_name}
              </li>
            ))}
          </ul>
          <div className="booking-actions">
            <button
              type="button"
              onClick={() =>
                void perform(async () => {
                  await navigator.clipboard.writeText(
                    window.location.origin +
                      window.location.pathname +
                      "#gestion=" +
                      token,
                  );
                })
              }
            >
              Copiar enlace de gestión
            </button>
            {options.rules.public_cancel &&
              ["CONFIRMED", "PENDING_CONFIRMATION", "PENDING_DEPOSIT"].includes(
                receipt.status,
              ) && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => manage("cancel")}
                >
                  Cancelar reservación
                </button>
              )}
          </div>
          {options.rules.public_reschedule &&
            ["CONFIRMED", "PENDING_CONFIRMATION", "PENDING_DEPOSIT"].includes(
              receipt.status,
            ) && (
              <div className="booking-actions">
                <label>
                  Nueva fecha y hora
                  <input
                    type="datetime-local"
                    value={move}
                    onChange={(event) => setMove(event.target.value)}
                  />
                </label>
                <button
                  type="button"
                  disabled={busy || !move}
                  onClick={() => manage("reschedule")}
                >
                  Reprogramar
                </button>
              </div>
            )}
        </div>
      )}
      {error && (
        <p className="notice" role="alert">
          {message(error)}
        </p>
      )}
    </section>
  );
}
