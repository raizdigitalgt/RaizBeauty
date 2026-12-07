"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Search } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { toast } from "sonner";
import { Empty, Skeleton, Spinner } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { message, workspaceApi, type Page } from "@/lib/api";
import { formatDate } from "@/lib/utils";

export type Data = Record<string, unknown>;
export type RecordRow = Data & { id: string };
export type Option = { value: string; label: string };
export type Field = {
  key: string;
  label: string;
  type?: string;
  options?: Option[];
  required?: boolean;
  initial?: unknown;
  multiple?: boolean;
  nullable?: boolean;
  accept?: string;
};
export type Action = {
  title: string;
  description?: string;
  fields?: Field[];
  run: (values: Data) => Promise<unknown>;
  result?: (data: unknown) => void;
};

const labels: Record<string, string> = {
  SENDING: "En proceso",
  SKIPPED: "Omitido",
  UNASSIGNED: "Pendiente de asignación",
  ACTIVE: "Activo",
  INACTIVE: "Inactivo",
  ARCHIVED: "Archivado",
  TRIALING: "En prueba",
  GRACE_PERIOD: "En gracia",
  PAST_DUE: "Vencida",
  EXPIRED: "Expirada",
  SUSPENDED: "Suspendida",
  CANCELLED: "Cancelada",
  PENDING: "Pendiente",
  REJECTED: "Rechazado",
  VOIDED: "Anulado",
  REFUNDED: "Devuelto",
  CONFIRMED: "Confirmado",
  PAID: "Pagado",
  DRAFT: "Borrador",
  ISSUED: "Emitido",
  OVERDUE: "Vencido",
  PARTIALLY_PAID: "Pago parcial",
  OPEN: "Abierto",
  CLOSED: "Cerrado",
  IN_PROGRESS: "En curso",
  WAITING_CUSTOMER: "En espera del negocio",
  RESOLVED: "Resuelto",
  HIGH: "Alta",
  NORMAL: "Normal",
  LOW: "Baja",
  URGENT: "Urgente",
  SCHEDULED: "Programada",
  BLOCKED: "Bloqueada",
  APPLIED: "Aplicada",
  SENT: "Enviado",
  FAILED: "Fallido",
  MONTHLY: "Mensual",
  QUARTERLY: "Trimestral",
  SEMIANNUAL: "Semestral",
  ANNUAL: "Anual",
  CHANGE: "Cambio de plan",
  RENEW: "Renovación",
};

export const label = (value: unknown) =>
  labels[String(value)] ?? String(value ?? "—");
export const string = (value: unknown) => String(value ?? "");
export const date = (value: unknown) =>
  value ? formatDate(String(value)) : "—";
export const money = (value: unknown, currency = "GTQ") =>
  typeof value === "number"
    ? new Intl.NumberFormat("es-GT", { style: "currency", currency }).format(
        value / 100,
      )
    : "—";

export function Badge({ value }: { value: unknown }) {
  const state = String(value);
  const good = [
    "ACTIVE",
    "PAID",
    "CONFIRMED",
    "SENT",
    "RESOLVED",
    "APPLIED",
  ].includes(state);
  const bad = [
    "VOIDED",
    "FAILED",
    "CANCELLED",
    "EXPIRED",
    "SUSPENDED",
    "BLOCKED",
  ].includes(state);
  const wait = [
    "PENDING",
    "TRIALING",
    "GRACE_PERIOD",
    "OVERDUE",
    "PAST_DUE",
    "SCHEDULED",
  ].includes(state);
  return (
    <span
      className={
        "status " +
        (good
          ? "status-active"
          : bad
            ? "status-suspended"
            : wait
              ? "status-pending"
              : "")
      }
    >
      <i />
      {label(value)}
    </span>
  );
}

function decimalToMinor(value: string) {
  if (!/^\d{1,9}([.,]\d{1,2})?$/.test(value))
    throw new Error("Ingresa un importe con hasta dos decimales.");
  const [whole, fraction = ""] = value.split(/[.,]/);
  return Number(whole + fraction.padEnd(2, "0"));
}

export function encodedFile(file: File) {
  if (file.size > 2 * 1024 * 1024) throw new Error("El archivo supera 2 MB.");
  return new Promise<{ name: string; content: string }>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () =>
      resolve({
        name: file.name,
        content: String(reader.result).split(",")[1],
      });
    reader.onerror = () => reject(new Error("No se pudo leer el adjunto."));
    reader.readAsDataURL(file);
  });
}

async function fieldValue(field: Field, form: FormData) {
  if (field.multiple) return form.getAll(field.key).map(String);
  if (field.type === "checkbox") return form.has(field.key);
  const raw = form.get(field.key);
  if (raw instanceof File) return raw.size ? encodedFile(raw) : undefined;
  const value = String(raw ?? "").trim();
  if (!value) return field.nullable ? null : undefined;
  if (field.type === "number") return Number(value);
  if (field.type === "money") return decimalToMinor(value);
  if (field.type === "datetime-local") return new Date(value).toISOString();
  return field.type === "password" ? String(raw) : value;
}

export function ActionDialog({
  action,
  close,
}: {
  action: Action;
  close: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const client = useQueryClient();
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const form = new FormData(event.currentTarget);
      const entries = await Promise.all(
        (action.fields ?? []).map(async (field) => [
          field.key,
          await fieldValue(field, form),
        ]),
      );
      const result = await action.run(Object.fromEntries(entries));
      await client.invalidateQueries();
      toast.success("Operación completada.");
      close();
      action.result?.(result);
    } catch (failure) {
      setError(
        failure instanceof Error && failure.constructor === Error
          ? failure.message
          : message(failure),
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog
      title={action.title}
      description={action.description ?? "Revisa los datos antes de confirmar."}
      open
      onOpenChange={(open) => !open && !busy && close()}
    >
      <form className="form-stack" onSubmit={submit}>
        <div className="form-grid">
          {action.fields?.map((field) =>
            field.multiple ? (
              <fieldset className="commercial-span" key={field.key}>
                <legend>{field.label}</legend>
                <div className="check-grid">
                  {field.options?.map((option) => (
                    <label className="check-row" key={option.value}>
                      <input
                        name={field.key}
                        type="checkbox"
                        value={option.value}
                        defaultChecked={
                          Array.isArray(field.initial) &&
                          field.initial.includes(option.value)
                        }
                      />
                      {option.label}
                    </label>
                  ))}
                </div>
              </fieldset>
            ) : field.type === "checkbox" ? (
              <label className="check-row" key={field.key}>
                <input
                  type="checkbox"
                  name={field.key}
                  defaultChecked={Boolean(field.initial)}
                />
                {field.label}
              </label>
            ) : (
              <label key={field.key}>
                {field.label}
                {field.options ? (
                  <select
                    name={field.key}
                    defaultValue={string(field.initial)}
                    required={field.required}
                  >
                    <option value="">Seleccionar</option>
                    {field.options.map((item) => (
                      <option key={item.value} value={item.value}>
                        {item.label}
                      </option>
                    ))}
                  </select>
                ) : field.type === "textarea" ? (
                  <textarea
                    name={field.key}
                    defaultValue={string(field.initial)}
                    rows={4}
                    required={field.required}
                  />
                ) : (
                  <input
                    name={field.key}
                    type={
                      field.type === "money" ? "text" : (field.type ?? "text")
                    }
                    inputMode={field.type === "money" ? "decimal" : undefined}
                    autoComplete={field.type === "password" ? "off" : undefined}
                    accept={
                      field.type === "file"
                        ? (field.accept ?? ".pdf,.png,.jpg,.jpeg")
                        : undefined
                    }
                    defaultValue={
                      field.type === "file" || field.type === "password"
                        ? undefined
                        : string(field.initial)
                    }
                    required={field.required}
                  />
                )}
              </label>
            ),
          )}
        </div>
        {error && (
          <p className="alert" role="alert">
            {error}
          </p>
        )}
        <div className="inline-actions form-actions">
          <Button
            type="button"
            variant="outline"
            disabled={busy}
            onClick={close}
          >
            Cancelar
          </Button>
          <Button disabled={busy}>{busy && <Spinner />}Confirmar</Button>
        </div>
      </form>
    </Dialog>
  );
}

export function useResource<T>(scope: string, path: string, enabled = true) {
  return useQuery({
    queryKey: [scope, path],
    queryFn: () => workspaceApi<T>(scope, path),
    enabled,
  });
}

export async function mutate<T>(
  scope: string,
  endpoint: string,
  method: string,
  data?: Data,
) {
  return workspaceApi<T>(scope, endpoint, {
    method,
    body: data === undefined ? undefined : JSON.stringify(data),
  });
}

export function DownloadLink({
  path,
  children,
}: {
  path: string;
  children: ReactNode;
}) {
  return (
    <Button size="small" variant="outline" asChild>
      <a href={"/api/v1" + path} download>
        <Download size={15} />
        {children}
      </a>
    </Button>
  );
}

export async function protectedDownload(path: string, values: Data) {
  const response = await fetch("/api/v1" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Raiz-Request": "1" },
    body: JSON.stringify(values),
  });
  if (!response.ok) {
    const failure = await response.json();
    throw new Error(failure.detail ?? "No se pudo descargar el respaldo.");
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = "respaldo-raiz.rbk";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function ListScreen({
  scope,
  path,
  title,
  columns,
  actions,
  create,
  search = false,
}: {
  scope: string;
  path: string;
  title: string;
  columns: { label: string; render: (row: RecordRow) => ReactNode }[];
  actions?: (row: RecordRow) => ReactNode;
  create?: ReactNode;
  search?: boolean;
}) {
  const [page, setPage] = useState(1);
  const [query, setQuery] = useState("");
  const separator = path.includes("?") ? "&" : "?";
  const data = useResource<Page<RecordRow>>(
    scope,
    path +
      separator +
      new URLSearchParams({
        page: String(page),
        ...(query ? { q: query } : {}),
      }),
  );
  const result = data.data;
  return (
    <section className="panel padded commercial-list">
      <div className="section-heading">
        <h2>{title}</h2>
        {create}
      </div>
      {search && (
        <div className="toolbar">
          <label className="input-icon">
            <Search size={16} />
            <input
              aria-label={"Buscar " + title.toLowerCase()}
              value={query}
              maxLength={120}
              onChange={(event) => {
                setQuery(event.target.value);
                setPage(1);
              }}
            />
          </label>
        </div>
      )}
      {data.isPending ? (
        <Skeleton />
      ) : data.isError ? (
        <p role="alert" className="alert">
          {message(data.error)}
        </p>
      ) : result?.items.length ? (
        <div
          className="commercial-table"
          tabIndex={0}
          role="region"
          aria-label={title}
        >
          <table>
            <thead>
              <tr>
                {columns.map((column) => (
                  <th scope="col" key={column.label}>
                    {column.label}
                  </th>
                ))}
                {actions && <th scope="col">Acciones</th>}
              </tr>
            </thead>
            <tbody>
              {result.items.map((row) => (
                <tr key={row.id}>
                  {columns.map((column) => (
                    <td key={column.label}>{column.render(row)}</td>
                  ))}
                  {actions && (
                    <td>
                      <div className="invitation-actions">{actions(row)}</div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Empty title="No hay registros" />
      )}
      {result && (page > 1 || result.total > result.size) && (
        <footer className="pagination">
          <span>
            Página {page} · {result.total} registros
          </span>
          <div className="inline-actions">
            <Button
              size="small"
              variant="outline"
              disabled={page === 1}
              onClick={() => setPage(page - 1)}
            >
              Anterior
            </Button>
            <Button
              size="small"
              variant="outline"
              disabled={page * result.size >= result.total}
              onClick={() => setPage(page + 1)}
            >
              Siguiente
            </Button>
          </div>
        </footer>
      )}
    </section>
  );
}
