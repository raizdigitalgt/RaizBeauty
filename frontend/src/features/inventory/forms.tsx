"use client";

import { useRef, useState, type FormEvent } from "react";
import { Plus, X } from "lucide-react";
import { toast } from "sonner";
import { Dialog } from "@/components/ui/dialog";
import { encodedFile } from "@/features/commercial/ui";
import { message, workspaceApi } from "@/lib/api";

export type Option = { id: string; name: string };
export type Field = {
  name: string;
  label: string;
  type?: string;
  options?: Option[];
  value?: string | number;
  optional?: boolean;
  min?: number;
  step?: number;
};

export type Action = {
  title: string;
  path: string;
  method?: string;
  fields?: Field[];
  lines?: Field[];
  initialLines?: Record<string, unknown>[];
  allowEmpty?: boolean;
  attachmentLabel?: string;
  values?: Record<string, unknown>;
  serialize?: (values: Record<string, unknown>) => Record<string, unknown>;
};

export function quantity(value: number) {
  return new Intl.NumberFormat("es-GT", { maximumFractionDigits: 3 }).format(
    value / 1000,
  );
}

export async function inventoryWrite<T>(
  scope: string,
  path: string,
  method: string,
  body: unknown,
  key: string,
) {
  return workspaceApi<T>(scope, "/tenant/inventory/" + path, {
    method,
    body: JSON.stringify(body),
    headers: { "Idempotency-Key": key },
  });
}

function readField(data: FormData, field: Field, prefix = "") {
  const value = String(data.get(prefix + field.name) ?? "").trim();
  if (field.type === "checkbox") return value === "on";
  if (!value && field.optional) return undefined;
  if (field.type === "quantity") return Math.round(Number(value) * 1000);
  if (field.type === "money") return Math.round(Number(value) * 100);
  if (field.type === "number") return Number(value);
  return value;
}

function FormField({
  field,
  prefix = "",
  value,
}: {
  field: Field;
  prefix?: string;
  value?: unknown;
}) {
  const name = prefix + field.name;
  const baseValue =
    field.type === "quantity" && typeof value === "number"
      ? value / 1000
      : field.type === "money" && typeof value === "number"
        ? value / 100
        : (value ?? field.value);
  const defaultValue = baseValue == null ? "" : String(baseValue);
  return (
    <div className="booking-form">
      <label htmlFor={name}>{field.label}</label>
      {field.options ? (
        <select
          id={name}
          name={name}
          required={!field.optional}
          defaultValue={defaultValue}
        >
          <option value="">
            {field.optional ? "Sin asignar" : "Selecciona una opción"}
          </option>
          {field.options.map((option) => (
            <option key={option.id} value={option.id}>
              {option.name}
            </option>
          ))}
        </select>
      ) : field.type === "checkbox" ? (
        <input
          id={name}
          name={name}
          type="checkbox"
          defaultChecked={Boolean(value)}
        />
      ) : (
        <input
          id={name}
          name={name}
          required={!field.optional}
          type={
            ["quantity", "money"].includes(field.type ?? "")
              ? "number"
              : (field.type ?? "text")
          }
          min={field.min}
          step={field.step}
          maxLength={field.type == null ? 500 : undefined}
          defaultValue={defaultValue}
        />
      )}
    </div>
  );
}

export function InventoryDialog({
  scope,
  action,
  close,
  saved,
}: {
  scope: string;
  action: Action;
  close: () => void;
  saved: () => void;
}) {
  const [rows, setRows] = useState(() =>
    (action.initialLines ?? (action.allowEmpty ? [] : [{}])).map((values) => ({
      id: crypto.randomUUID(),
      values,
    })),
  );
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const last = useRef<{ signature: string; key: string } | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const data = new FormData(event.currentTarget);
    const fields = {
      ...action.values,
      ...Object.fromEntries(
        (action.fields ?? []).map((field) => [
          field.name,
          readField(data, field),
        ]),
      ),
    };
    if (action.lines) {
      fields.lines = rows.map(({ id }) =>
        Object.fromEntries(
          action.lines!.map((field) => [
            field.name,
            readField(data, field, id),
          ]),
        ),
      );
    }
    setPending(true);
    setError("");
    try {
      const file = data.get("attachment");
      if (file instanceof File && file.size > 0)
        fields.attachment = await encodedFile(file);
      const body = action.serialize ? action.serialize(fields) : fields;
      const signature = JSON.stringify(body);
      if (last.current?.signature !== signature)
        last.current = { signature, key: crypto.randomUUID() };
      await inventoryWrite(
        scope,
        action.path,
        action.method ?? "POST",
        body,
        last.current.key,
      );
      toast.success("Operación registrada.");
      saved();
      close();
    } catch (error) {
      setError(error instanceof Error ? error.message : message(error));
    } finally {
      setPending(false);
    }
  }
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !pending) close();
      }}
      title={action.title}
      description="Revisa los datos de inventario antes de guardar."
    >
      <form className="booking-form" onSubmit={submit}>
        <div className="booking-form-grid">
          {action.fields?.map((field) => (
            <FormField key={field.name} field={field} />
          ))}
        </div>
        {action.attachmentLabel && (
          <label>
            {action.attachmentLabel}
            <input
              type="file"
              name="attachment"
              accept=".pdf,.png,.jpg,.jpeg,.webp"
            />
          </label>
        )}
        {action.lines && (
          <fieldset className="booking-form">
            <legend>Productos y lotes</legend>
            {rows.map(({ id, values }) => (
              <div key={id} className="notice booking-form">
                <div className="booking-form-grid">
                  {action.lines!.map((field) => (
                    <FormField
                      key={field.name}
                      field={field}
                      prefix={id}
                      value={values[field.name]}
                    />
                  ))}
                </div>
                <button
                  type="button"
                  className="button"
                  disabled={rows.length === 1 && !action.allowEmpty}
                  onClick={() =>
                    setRows((current) => current.filter((row) => row.id !== id))
                  }
                >
                  <X size={16} aria-hidden /> Quitar línea
                </button>
              </div>
            ))}
            <button
              type="button"
              className="button"
              onClick={() =>
                setRows((current) => [
                  ...current,
                  { id: crypto.randomUUID(), values: {} },
                ])
              }
            >
              <Plus size={16} aria-hidden /> Agregar línea
            </button>
          </fieldset>
        )}
        {error && (
          <p role="alert" className="notice">
            {error}
          </p>
        )}
        <button type="submit" className="button primary" disabled={pending}>
          {pending ? "Guardando…" : "Confirmar"}
        </button>
      </form>
    </Dialog>
  );
}
