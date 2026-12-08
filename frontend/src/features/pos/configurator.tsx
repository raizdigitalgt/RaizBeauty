"use client";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Dialog } from "@/components/ui/dialog";
import { amount, request } from "@/features/appointments/shared";
import { message, workspaceApi } from "@/lib/api";

export type Selection = {
  service_id: string;
  variant_code?: string;
  specialist_id?: string;
  notes?: string;
  addons?: { id: string; quantity: number }[];
};
export type PackageSelection = { package_id: string; selections: Selection[] };
type Variant = {
  code: string | null;
  name: string;
  price_minor: number;
  total_minutes: number;
  specialists: {
    id: string;
    name: string;
    price_minor: number;
    total_minutes: number;
  }[];
};
export type ServiceConfig = {
  id: string;
  name: string;
  variants: Variant[];
  addons: {
    id: string;
    name: string;
    price_minor: number;
    duration: number;
    max_quantity: number;
    state: string;
    variant_codes: string[];
  }[];
};
export type PackageConfig = {
  id: string;
  name: string;
  price_minor: number;
  items: { service_id: string; variant_codes: string[] }[];
};
export type CatalogConfig = {
  services: ServiceConfig[];
  packages: PackageConfig[];
  currency: string;
};

export function Configurator({
  scope,
  branch,
  catalog,
  service,
  pack,
  initial,
  initialSelections,
  save,
  close,
}: {
  scope: string;
  branch: string;
  catalog: CatalogConfig;
  service?: ServiceConfig;
  pack?: PackageConfig;
  initial?: Selection;
  initialSelections?: Selection[];
  save: (lines: Selection[], unit: number) => void;
  close: () => void;
}) {
  const services = service
    ? [service]
    : catalog.services.filter((item) =>
        pack?.items.some((entry) => entry.service_id === item.id),
      );
  const [choices, setChoices] = useState<Selection[]>(() =>
    services.map(
      (item) =>
        initial ??
        initialSelections?.find((entry) => entry.service_id === item.id) ?? {
          service_id: item.id,
          variant_code: pack?.items.find(
            (entry) => entry.service_id === item.id,
          )?.variant_codes[0],
        },
    ),
  );
  const quote = useMutation({
    mutationFn: (commit: boolean) =>
      workspaceApi<{ total_minor: number; total_minutes: number }>(
        scope,
        "/tenant/pos/quote",
        request("POST", {
          branch_id: branch,
          lines: pack ? [] : choices,
          packages: pack ? [{ package_id: pack.id, selections: choices }] : [],
        }),
      ).then((value) => {
        if (commit) save(choices, value.total_minor);
        return value;
      }),
  });
  function edit(id: string, values: Partial<Selection>) {
    quote.reset();
    setChoices(
      choices.map((item) =>
        item.service_id === id ? { ...item, ...values } : item,
      ),
    );
  }
  return (
    <Dialog
      open
      drawer
      title={service?.name ?? pack?.name ?? "Configurar concepto"}
      description="Selecciona las opciones para cotizar el concepto."
      onOpenChange={(open) => {
        if (!open) close();
      }}
    >
      <div className="booking-form">
        {services.map((item) => {
          const choice = choices.find((entry) => entry.service_id === item.id)!;
          const allowed =
            pack?.items.find((entry) => entry.service_id === item.id)
              ?.variant_codes ?? [];
          const variants = item.variants.filter(
            (variant) =>
              !allowed.length ||
              (variant.code && allowed.includes(variant.code)),
          );
          const variant =
            variants.find(
              (entry) => (entry.code ?? "") === (choice.variant_code ?? ""),
            ) ?? variants[0];
          const priced =
            variant?.specialists.find(
              (entry) => entry.id === choice.specialist_id,
            ) ?? variant;
          return (
            <fieldset
              className="booking-form"
              key={item.id}
              disabled={quote.isPending}
            >
              <legend>{item.name}</legend>
              <label>
                Variante
                <select
                  value={choice.variant_code ?? ""}
                  onChange={(event) =>
                    edit(item.id, {
                      variant_code: event.target.value || undefined,
                      specialist_id: undefined,
                      addons: choice.addons?.filter((entry) =>
                        item.addons.some(
                          (addon) =>
                            addon.id === entry.id &&
                            (!addon.variant_codes.length ||
                              addon.variant_codes.includes(event.target.value)),
                        ),
                      ),
                    })
                  }
                >
                  {variants.map((entry) => (
                    <option key={entry.code ?? "base"} value={entry.code ?? ""}>
                      {entry.name} ·{" "}
                      {amount(entry.price_minor, catalog.currency)} ·{" "}
                      {entry.total_minutes} min
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Especialista
                <select
                  value={choice.specialist_id ?? ""}
                  onChange={(event) =>
                    edit(item.id, {
                      specialist_id: event.target.value || undefined,
                    })
                  }
                >
                  <option value="">Sin asignar</option>
                  {variant?.specialists.map((person) => (
                    <option key={person.id} value={person.id}>
                      {person.name}
                    </option>
                  ))}
                </select>
              </label>
              {priced && (
                <p>
                  {amount(priced.price_minor, catalog.currency)} ·{" "}
                  {priced.total_minutes} min
                </p>
              )}
              {item.addons
                .filter(
                  (addon) =>
                    !addon.variant_codes.length ||
                    addon.variant_codes.includes(choice.variant_code ?? ""),
                )
                .map((addon) => (
                  <label key={addon.id}>
                    {addon.name} · {amount(addon.price_minor, catalog.currency)}{" "}
                    · +{addon.duration} min · Máximo {addon.max_quantity}
                    <input
                      aria-label={"Cantidad de " + addon.name}
                      type="number"
                      min={0}
                      max={addon.max_quantity}
                      value={
                        choice.addons?.find((entry) => entry.id === addon.id)
                          ?.quantity ?? 0
                      }
                      onChange={(event) => {
                        const quantity = Math.floor(
                          Math.min(
                            addon.max_quantity,
                            Math.max(0, Number(event.target.value)),
                          ),
                        );
                        edit(item.id, {
                          addons: [
                            ...(choice.addons ?? []).filter(
                              (entry) => entry.id !== addon.id,
                            ),
                            ...(quantity ? [{ id: addon.id, quantity }] : []),
                          ],
                        });
                      }}
                    />
                  </label>
                ))}
              <label>
                Observaciones del servicio
                <input
                  maxLength={500}
                  value={choice.notes ?? ""}
                  onChange={(event) =>
                    edit(item.id, { notes: event.target.value })
                  }
                />
              </label>
            </fieldset>
          );
        })}
        {quote.data && (
          <p role="status">
            Total {amount(quote.data.total_minor, catalog.currency)} ·{" "}
            {quote.data.total_minutes} min
          </p>
        )}
        {quote.error && <p role="alert">{message(quote.error)}</p>}
        <div className="booking-actions">
          <button
            type="button"
            disabled={quote.isPending}
            onClick={() => quote.mutate(false)}
          >
            Calcular precio
          </button>
          <button
            type="button"
            className="button primary"
            disabled={quote.isPending}
            onClick={() => quote.mutate(true)}
          >
            Guardar concepto
          </button>
        </div>
      </div>
    </Dialog>
  );
}
