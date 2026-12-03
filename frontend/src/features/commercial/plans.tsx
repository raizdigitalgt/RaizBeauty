"use client";

import { useState } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import {
  ActionDialog,
  Badge,
  label,
  ListScreen,
  money,
  mutate,
  string,
  useResource,
  type Action,
  type Data,
  type Field,
  type Option,
  type RecordRow,
} from "./ui";
import type { Page } from "@/lib/api";

export const cycles = ["MONTHLY", "QUARTERLY", "SEMIANNUAL", "ANNUAL"].map(
  (value) => ({ value, label: label(value) }),
);
export const reasons: Field[] = [
  { key: "reason", label: "Motivo", type: "textarea", required: true },
];
export const availableVersions = (result?: Page<RecordRow>): Option[] =>
  (result?.items ?? [])
    .filter((row) => row.state === "ACTIVE" && row.current_version)
    .map((row) => ({
      value: string((row.current_version as Data).id),
      label: string(row.name) + " · v" + (row.current_version as Data).number,
    }));

function metadata(row?: Data): Field[] {
  return [
    { key: "name", label: "Nombre", initial: row?.name, required: true },
    ...(!row
      ? [{ key: "code", label: "Código interno (mayúsculas)", required: true }]
      : []),
    {
      key: "description",
      label: "Descripción",
      type: "textarea",
      initial: row?.description,
    },
    {
      key: "color",
      label: "Color",
      type: "color",
      initial: row?.color ?? "#b784f5",
    },
    {
      key: "display_order",
      label: "Orden",
      type: "number",
      initial: row?.display_order ?? 0,
    },
    {
      key: "state",
      label: "Estado del plan",
      options: ["ACTIVE", "INACTIVE"].map((value) => ({
        value,
        label: label(value),
      })),
      initial: row?.state ?? "ACTIVE",
    },
    {
      key: "featured",
      label: "Plan destacado",
      type: "checkbox",
      initial: row?.featured,
    },
  ];
}

function terms(row: Data | undefined, features: Option[]): Field[] {
  const prices = row?.prices_minor as Data | undefined;
  const limits = row?.limits as Data | undefined;
  return [
    {
      key: "currency",
      label: "Moneda ISO",
      initial: row?.currency ?? "GTQ",
      required: true,
    },
    ...cycles.map(({ value, label }) => ({
      key: value,
      label: "Precio " + label.toLowerCase(),
      type: "money",
      initial:
        typeof prices?.[value] === "number" ? prices[value] / 100 : undefined,
    })),
    {
      key: "users",
      label: "Usuarios (vacío para ilimitado)",
      type: "number",
      nullable: true,
      initial: row ? limits?.users : 3,
    },
    {
      key: "branches",
      label: "Sucursales (vacío para ilimitado)",
      type: "number",
      nullable: true,
      initial: row ? limits?.branches : 1,
    },
    {
      key: "storage_mb",
      label: "Almacenamiento (vacío para ilimitado)",
      type: "number",
      nullable: true,
      initial: limits?.storage_mb,
    },
    {
      key: "storage_unit",
      label: "Unidad de almacenamiento",
      options: [
        { value: "MB", label: "MB" },
        { value: "GB", label: "GB" },
      ],
      initial: "MB",
    },
    {
      key: "trial_days",
      label: "Días de prueba",
      type: "number",
      initial: row?.trial_days ?? 14,
      required: true,
    },
    {
      key: "grace_days",
      label: "Días de gracia",
      type: "number",
      initial: row?.grace_days ?? 5,
      required: true,
    },
    {
      key: "support",
      label: "Nivel de soporte",
      options: [
        { value: "STANDARD", label: "Estándar" },
        { value: "PRIORITY", label: "Prioritario" },
      ],
      initial: row?.support ?? "STANDARD",
    },
    {
      key: "features",
      label: "Funcionalidades",
      options: features,
      multiple: true,
      initial: row?.features ?? [
        "dashboard",
        "user_management",
        "business_settings",
      ],
    },
  ];
}

function pack(values: Data) {
  const {
    name,
    code,
    description,
    color,
    display_order,
    state,
    featured,
    ...rest
  } = values;
  const {
    MONTHLY,
    QUARTERLY,
    SEMIANNUAL,
    ANNUAL,
    storage_unit,
    storage_mb,
    ...conditions
  } = rest;
  return {
    info: { name, code, description, color, display_order, state, featured },
    version: {
      ...conditions,
      storage_mb:
        typeof storage_mb === "number"
          ? storage_mb * (storage_unit === "GB" ? 1024 : 1)
          : null,
      prices_minor: { MONTHLY, QUARTERLY, SEMIANNUAL, ANNUAL },
    },
  };
}

export function Plans({ can }: { can: (permission: string) => boolean }) {
  const [action, setAction] = useState<Action | null>(null);
  const [selected, setSelected] = useState<RecordRow | null>(null);
  const [compare, setCompare] = useState(false);
  const catalog = useResource<RecordRow[]>("platform", "/platform/features");
  const planList = useResource<Page<RecordRow>>(
    "platform",
    "/platform/plans?size=100",
    compare,
  );
  const options = (catalog.data ?? [])
    .filter((record) => record.marketable)
    .map((record) => ({
      value: string(record.code),
      label: string(record.name) + (record.implemented ? "" : " · futura"),
    }));
  const add = () =>
    setAction({
      title: "Crear plan comercial",
      fields: [...metadata(), ...terms(undefined, options)],
      run: (values) => {
        const formatted = pack(values);
        return mutate("platform", "/platform/plans", "POST", {
          ...formatted.info,
          terms: formatted.version,
        });
      },
    });
  return (
    <>
      <div className="page-heading">
        <h1>Planes</h1>
        <Button variant="outline" onClick={() => setCompare(!compare)}>
          {compare ? "Cerrar comparación" : "Comparar planes"}
        </Button>
      </div>
      {compare && (
        <div className="summary-grid">
          {planList.data?.items.map((plan) => {
            const version = plan.current_version as Data;
            const limits = version.limits as Data;
            return (
              <section className="panel padded" key={plan.id}>
                <h2>{string(plan.name)}</h2>
                <p>
                  {money(
                    (version.prices_minor as Data).MONTHLY,
                    string(version.currency),
                  )}{" "}
                  al mes
                </p>
                <p>
                  Usuarios {string(limits.users ?? "ilimitados")} · Sucursales{" "}
                  {string(limits.branches ?? "ilimitadas")}
                </p>
                <p className="muted">
                  {(version.features as string[])
                    .map(
                      (key) =>
                        options.find((option) => option.value === key)?.label ??
                        key,
                    )
                    .join(" · ")}
                </p>
              </section>
            );
          })}
        </div>
      )}
      <ListScreen
        scope="platform"
        path="/platform/plans"
        title="Catálogo comercial"
        search
        columns={[
          {
            label: "Plan",
            render: (row) => <strong>{string(row.name)}</strong>,
          },
          { label: "Código", render: (row) => string(row.code) },
          {
            label: "Precio mensual",
            render: (row) => {
              const version = row.current_version as Data;
              return money(
                (version.prices_minor as Data).MONTHLY,
                string(version.currency),
              );
            },
          },
          { label: "Negocios", render: (row) => string(row.businesses) },
          { label: "Estado", render: (row) => <Badge value={row.state} /> },
        ]}
        create={
          can("plans.manage") && (
            <Button onClick={add} disabled={!catalog.data}>
              <Plus size={16} /> Crear plan
            </Button>
          )
        }
        actions={(row) => (
          <>
            <Button
              size="small"
              variant="outline"
              onClick={() => setSelected(row)}
            >
              Versiones
            </Button>
            {can("plans.manage") && (
              <Button
                size="small"
                variant="outline"
                disabled={!catalog.data}
                onClick={() =>
                  setAction({
                    title: "Duplicar plan",
                    fields: metadata().map((field) =>
                      field.key === "name"
                        ? { ...field, initial: string(row.name) + " copia" }
                        : field,
                    ),
                    run: (values) => {
                      const version = row.current_version as Data;
                      const limits = version.limits as Data;
                      return mutate("platform", "/platform/plans", "POST", {
                        ...values,
                        terms: {
                          ...limits,
                          currency: version.currency,
                          prices_minor: version.prices_minor,
                          features: version.features,
                          trial_days: version.trial_days,
                          grace_days: version.grace_days,
                          support: version.support,
                        },
                      });
                    },
                  })
                }
              >
                Duplicar
              </Button>
            )}
            {can("plans.manage") && row.state !== "ARCHIVED" && (
              <>
                <Button
                  size="small"
                  variant="outline"
                  onClick={() =>
                    setAction({
                      title: "Editar plan",
                      fields: metadata(row),
                      run: (data) =>
                        mutate(
                          "platform",
                          "/platform/plans/" + row.id,
                          "PATCH",
                          data,
                        ),
                    })
                  }
                >
                  Editar
                </Button>
                <Button
                  size="small"
                  variant="outline"
                  onClick={() =>
                    setAction({
                      title: "Archivar plan",
                      description: "Los contratos conservan sus condiciones.",
                      run: () =>
                        mutate(
                          "platform",
                          "/platform/plans/" + row.id + "/archive",
                          "POST",
                        ),
                    })
                  }
                >
                  Archivar
                </Button>
              </>
            )}
            {can("plans.publish") && row.state !== "ARCHIVED" && (
              <Button
                size="small"
                onClick={() =>
                  setAction({
                    title: "Publicar nueva versión",
                    fields: terms(row.current_version as Data, options),
                    run: (values) =>
                      mutate(
                        "platform",
                        "/platform/plans/" + row.id + "/versions",
                        "POST",
                        pack(values).version,
                      ),
                  })
                }
              >
                Nueva versión
              </Button>
            )}
          </>
        )}
      />
      {selected && (
        <Dialog
          title={"Versiones de " + selected.name}
          description="Las condiciones históricas se conservan."
          open
          onOpenChange={(open) => !open && setSelected(null)}
        >
          <ListScreen
            scope="platform"
            path={"/platform/plans/" + selected.id + "/versions"}
            title="Historial"
            columns={[
              { label: "Versión", render: (row) => string(row.number) },
              {
                label: "Mensual",
                render: (row) =>
                  money(
                    (row.prices_minor as Data).MONTHLY,
                    string(row.currency),
                  ),
              },
              {
                label: "Usuarios",
                render: (row) =>
                  string((row.limits as Data).users ?? "Ilimitados"),
              },
              {
                label: "Sucursales",
                render: (row) =>
                  string((row.limits as Data).branches ?? "Ilimitadas"),
              },
            ]}
          />
        </Dialog>
      )}
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </>
  );
}
