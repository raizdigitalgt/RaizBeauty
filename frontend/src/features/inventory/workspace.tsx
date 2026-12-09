"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Boxes,
  ClipboardList,
  Download,
  PackageOpen,
  Plus,
  Warehouse,
} from "lucide-react";
import { toast } from "sonner";
import { amount, dateKey } from "@/features/appointments/shared";
import { message, workspaceApi, type Me } from "@/lib/api";
import { InventoryReports } from "./reports";
import { InventoryHistory } from "./history";
import {
  InventoryDialog,
  quantity,
  type Action,
  type Field,
  type Option,
} from "./forms";

type BranchWarehouse = Option & {
  branch_id: string;
  active: boolean;
  code: string;
  kind: string;
};
type Item = {
  id: string;
  product_id: string;
  unit_id: string;
  material_id?: string;
  lot_required: boolean;
  minimum_milli: number;
};
type Catalog = {
  entries: (Option & { kind: string; active: boolean })[];
  products: (Option & { sku: string })[];
  materials: Option[];
  items: Item[];
};
type Opening = {
  id: string;
  version: number;
  confirmed_at: string | null;
  effective_on: string;
  note: string;
  lines: Record<string, unknown>[];
};
type Position = {
  item_id: string;
  warehouse_id: string;
  warehouse: string;
  product: string;
  quantity_milli: number;
  available_milli: number;
  reserved_milli: number;
  value_minor: number;
  below_minimum: boolean;
  lots: {
    id: string | null;
    code: string | null;
    expires_on: string | null;
    expired: boolean;
    available: boolean;
    quantity_milli: number;
  }[];
};
type Move = {
  id: string;
  created_at: string;
  item_id: string;
  kind: string;
  quantity_milli: number;
  value_minor: number;
  balance_milli: number;
  balance_minor: number;
  effective_at: string;
  recorded_at: string;
  unit_cost_minor: number;
  actor_name: string | null;
  warehouse: string;
  branch: string;
  lot_code: string | null;
  origin_id: string;
  currency: string;
};
type Summary = {
  currency: string;
  valuation_minor: number;
  below_minimum: number;
  expired_lots: number;
  transit: { quantity_milli?: number; value_minor?: number };
  fulfillment_costs: {
    pending?: number;
    estimated_minor?: number;
    realized_minor?: number;
  };
  margin: {
    estimated_margin_minor?: number;
    observed_margin_minor?: number;
    lines_without_real_cost?: number;
  };
  movement_values_minor: Record<string, number>;
};
type Replenishment = {
  item_id: string;
  product: string;
  warehouse_id: string;
  warehouse: string;
  available_milli: number;
  pending_milli: number;
  suggested_milli: number;
  supplier_id?: string;
};
type Document = {
  id: string;
  kind: string;
  status: string;
  version: number;
  actor_id: string;
  destination_branch_id?: string;
  data: {
    note: string;
    mode?: string;
    approval_required?: boolean;
    assignee_id?: string;
    lines?: {
      item_id: string;
      lot_code?: string;
      expires_on?: string;
      counted_milli: number | null;
      expected_milli?: number;
    }[];
  };
};
type Supplier = Option & {
  code: string;
  active: boolean;
  data: {
    contact?: string;
    terms_days: number;
    catalog?: Record<string, unknown>[];
  };
};
type Payable = {
  id: string;
  invoice: string;
  due_on: string;
  aging: string;
  status: string;
  currency: string;
  balance_minor: number;
};
type Fulfillment = {
  id: string;
  kind: string;
  source_id: string;
  snapshot: {
    status?: string;
    reason?: string;
    estimated_minor?: number;
    actual_minor?: number;
    recipe?: {
      material_id: string;
      item_id: string | null;
      quantity_milli: number;
    }[];
    actual_milli?: number[];
  };
};

const labels: Record<string, string> = {
  DRAFT: "Borrador",
  PENDING: "Pendiente",
  APPROVED: "Aprobada",
  RESOLVED: "Resuelta",
  PARTIAL: "Parcial",
  RECEIVED: "Recibida",
  REJECTED: "Rechazada",
  CANCELLED: "Cancelada",
  IN_TRANSIT: "En tránsito",
  CONFIRMED: "Confirmado",
  PAID: "Pagado",
  OVERDUE: "Vencido",
  PURCHASE: "Compra",
  COUNT: "Conteo",
  TRANSFER: "Transferencia",
  OPENING: "Apertura",
  TRANSFER_IN: "Entrada por transferencia",
  TRANSFER_OUT: "Salida por transferencia",
  COUNT_IN: "Sobrante",
  COUNT_OUT: "Faltante",
  DELIVERY: "Entrega",
  CONSUMPTION: "Consumo",
  RETURN: "Devolución física",
  RECORDED: "Registrado",
  POS_SERVICE: "Servicio directo",
  APPOINTMENT_SERVICE: "Servicio de cita",
  PHYSICAL_RETURN: "Devolución física",
};
const option = (id: string, name: string) => ({ id, name });
const select = (
  name: string,
  label: string,
  options: Option[],
  optional = false,
): Field => ({ name, label, options, optional });
const note: Field = {
  name: "note",
  label: "Motivo o referencia de verificación",
};
const number = (
  name: string,
  label: string,
  type: string,
  min: number,
  value?: number,
): Field => ({
  name,
  label,
  type,
  min,
  step: type === "quantity" ? 0.001 : type === "money" ? 0.01 : 1,
  value,
});

function useInventory<T>(scope: string, path: string, enabled = true) {
  return useQuery({
    queryKey: ["inventory", scope, path],
    queryFn: () => workspaceApi<T>(scope, "/tenant/inventory/" + path),
    enabled,
  });
}

export function InventoryWorkspace({
  scope,
  me,
  route,
}: {
  scope: string;
  me: Me;
  route: string;
}) {
  const [action, setAction] = useState<Action>();
  const [history, setHistory] = useState<{
    id: string;
    target: "document" | "payable";
  }>();
  const [pane, setPane] = useState("stock");
  const [filters, setFilters] = useState({
    warehouse_id: "",
    item_id: "",
    kind: "",
    start: "",
    end: "",
  });
  const [offset, setOffset] = useState(0);
  const client = useQueryClient();
  const allowed = (permission: string) =>
    me.permissions.includes("tenant.inventory." + permission);
  const branch = me.branches.find((entry) => entry.id === me.branch_id);
  const id = branch?.id ?? "";
  const today = dateKey(branch?.timezone ?? "America/Guatemala");
  const search = new URLSearchParams({ branch_id: id }).toString();
  const cash = useQuery({
    queryKey: ["inventory", scope, "cash", id],
    queryFn: () =>
      workspaceApi<Option[]>(scope, "/tenant/cash-sessions/current?" + search),
    enabled:
      !!id &&
      route === "cuentas-por-pagar" &&
      me.permissions.includes("tenant.cash_register.movements.create"),
  });
  const kardexParams = new URLSearchParams(search);
  Object.entries(filters)
    .filter(([, value]) => value)
    .forEach(([key, value]) => kardexParams.set(key, value));
  const opening = useInventory<Opening | null>(
    scope,
    "openings/" + id,
    !!id && route === "inventario",
  );
  const catalog = useInventory<Catalog>(scope, "catalog", allowed("view"));
  const warehouses = useInventory<BranchWarehouse[]>(
    scope,
    "warehouses",
    route !== "proveedores",
  );
  const stock = useInventory<Position[]>(
    scope,
    "stock?" + search,
    !!id && route === "inventario" && pane === "stock",
  );
  const kardex = useInventory<Move[]>(
    scope,
    "kardex?" + kardexParams + "&offset=" + offset,
    !!id && route === "inventario" && pane === "kardex",
  );
  const summary = useInventory<Summary>(
    scope,
    "reports/summary?" + search,
    !!id && route === "inventario" && pane === "summary" && allowed("reports"),
  );
  const documents = useInventory<Document[]>(
    scope,
    "documents?" + search,
    !!id &&
      (route === "compras" || (route === "inventario" && pane === "documents")),
  );
  const suppliers = useInventory<Supplier[]>(
    scope,
    "suppliers",
    route === "proveedores" || (route === "compras" && allowed("suppliers")),
  );
  const payables = useInventory<Payable[]>(
    scope,
    "payables?" + search,
    !!id && route === "cuentas-por-pagar",
  );
  const replenishment = useInventory<Replenishment[]>(
    scope,
    "reports/replenishment?" + search,
    !!id && route === "compras",
  );
  const fulfillments = useInventory<Fulfillment[]>(
    scope,
    "fulfillments?" + search,
    !!id &&
      route === "inventario" &&
      pane === "fulfillments" &&
      allowed("fulfill"),
  );
  const activeWarehouses = (warehouses.data ?? []).filter((wh) => wh.active);
  const localWarehouses = activeWarehouses.filter((wh) => wh.branch_id === id);
  const counters = useInventory<Option[]>(
    scope,
    "counts/assignees?" + search,
    Boolean(
      id && allowed("count") && route === "inventario" && pane === "documents",
    ),
  );
  const items = (catalog.data?.items ?? []).map((item) =>
    option(
      item.id,
      catalog.data?.products.find((product) => product.id === item.product_id)
        ?.name ?? item.id,
    ),
  );
  const entries = (kind: string) =>
    (catalog.data?.entries ?? []).filter(
      (entry) => entry.kind === kind && entry.active,
    );
  const warehouse: Field = select("warehouse_id", "Almacén", localWarehouses);
  const itemFields: Field[] = [
    select("item_id", "Producto o insumo", items),
    number("quantity_milli", "Cantidad", "quantity", 0.001),
    select("unit_id", "Unidad de presentación", entries("UNIT"), true),
    { name: "lot_code", label: "Lote", optional: true },
    {
      name: "expires_on",
      label: "Vencimiento del lote",
      type: "date",
      optional: true,
    },
  ];
  const valued = [
    ...itemFields,
    number("value_minor", "Costo total de la línea", "money", 0),
  ];
  const current = opening.data;
  const save = () => {
    void client.invalidateQueries({ queryKey: ["inventory", scope] });
  };
  const errors = [
    opening,
    catalog,
    warehouses,
    stock,
    kardex,
    documents,
    suppliers,
    payables,
    fulfillments,
  ]
    .filter((query) => query.isError)
    .map((query) => message(query.error));
  const stateAction = (title: string, path: string, version: number) =>
    setAction({ title, path, fields: [note], values: { version } });

  async function exportKardex(format: string) {
    try {
      const response = await fetch(
        "/api/v1/tenant/inventory/reports/kardex/" +
          format +
          "?" +
          kardexParams,
        {
          method: "POST",
          headers: { "X-Raiz-Workspace": scope, "X-Raiz-Request": "1" },
        },
      );
      if (!response.ok) throw new Error();
      const url = URL.createObjectURL(await response.blob());
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "kardex." + format;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch {
      toast.error("No se pudo descargar el Kardex.");
    }
  }

  return (
    <section className="booking-form">
      {errors.length > 0 && (
        <p role="alert" className="notice">
          {[...new Set(errors)].join(" ")}
        </p>
      )}
      {!id && route !== "proveedores" && (
        <p className="notice">Selecciona una sucursal.</p>
      )}
      {route === "inventario" && id && (
        <>
          <section
            className="panel booking-form"
            aria-label="Apertura de inventario"
          >
            <h2>
              <Warehouse size={20} aria-hidden /> Apertura de inventario
            </h2>
            {opening.isPending ? (
              <p role="status">Consultando apertura…</p>
            ) : current?.confirmed_at ? (
              <p>Apertura confirmada · {current.effective_on}</p>
            ) : (
              <p>
                {current
                  ? "Borrador pendiente de confirmación."
                  : "Esta sucursal aún no controla existencias."}
              </p>
            )}
            {!opening.isPending &&
              !current?.confirmed_at &&
              allowed("open") && (
                <div className="pos-actions">
                  <button
                    type="button"
                    className="button"
                    onClick={() =>
                      setAction({
                        title: current
                          ? "Editar apertura"
                          : "Registrar apertura",
                        path: "openings/" + id,
                        method: "PUT",
                        fields: [
                          {
                            name: "effective_on",
                            label: "Fecha operativa",
                            type: "date",
                            value: today,
                          },
                          { ...note, value: current?.note },
                        ],
                        lines: [warehouse, ...valued],
                        allowEmpty: true,
                        initialLines: current?.lines,
                        values: current ? { version: current.version } : {},
                      })
                    }
                  >
                    {current ? "Editar borrador" : "Registrar apertura"}
                  </button>
                  {current && (
                    <button
                      type="button"
                      className="button primary"
                      onClick={() =>
                        stateAction(
                          "Confirmar apertura",
                          "openings/" + id + "/confirm",
                          current.version,
                        )
                      }
                    >
                      Confirmar apertura
                    </button>
                  )}
                </div>
              )}
          </section>
          <nav className="pos-actions" aria-label="Secciones de inventario">
            {[
              ["stock", "Existencias"],
              ["catalog", "Catálogo y almacenes"],
              ["kardex", "Kardex"],
              ["documents", "Transferencias y conteos"],
              ...(allowed("reports")
                ? [
                    ["summary", "Resumen de inventario"],
                    ["reports", "Reportes"],
                  ]
                : []),
              ...(allowed("fulfill")
                ? [["fulfillments", "Consumos y entregas"]]
                : []),
            ].map(([key, title]) => (
              <button
                type="button"
                key={key}
                aria-pressed={pane === key}
                className={pane === key ? "button primary" : "button"}
                onClick={() => setPane(key)}
              >
                {title}
              </button>
            ))}
          </nav>
          {pane === "reports" && (
            <InventoryReports
              scope={scope}
              me={me}
              warehouses={activeWarehouses}
              items={items}
            />
          )}
          {pane === "summary" && (
            <section className="panel booking-form">
              <h2>Resumen de inventario</h2>
              {summary.isError && (
                <p role="alert" className="notice">
                  {message(summary.error)}
                </p>
              )}
              {summary.data && (
                <>
                  <dl className="booking-form-grid">
                    <div>
                      <dt>Valor de existencias</dt>
                      <dd>
                        {amount(
                          summary.data.valuation_minor,
                          summary.data.currency,
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt>Existencias bajo mínimo</dt>
                      <dd>{summary.data.below_minimum}</dd>
                    </div>
                    <div>
                      <dt>Lotes vencidos</dt>
                      <dd>{summary.data.expired_lots}</dd>
                    </div>
                    <div>
                      <dt>En tránsito</dt>
                      <dd>
                        {amount(
                          summary.data.transit.value_minor ?? 0,
                          summary.data.currency,
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt>Consumos pendientes</dt>
                      <dd>{summary.data.fulfillment_costs.pending ?? 0}</dd>
                    </div>
                    <div>
                      <dt>Costo realizado</dt>
                      <dd>
                        {amount(
                          summary.data.fulfillment_costs.realized_minor ?? 0,
                          summary.data.currency,
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt>Margen bruto estimado</dt>
                      <dd>
                        {amount(
                          summary.data.margin.estimated_margin_minor ?? 0,
                          summary.data.currency,
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt>Margen bruto con costo real registrado</dt>
                      <dd>
                        {amount(
                          summary.data.margin.observed_margin_minor ?? 0,
                          summary.data.currency,
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt>Líneas sin costo real registrado</dt>
                      <dd>
                        {summary.data.margin.lines_without_real_cost ?? 0}
                      </dd>
                    </div>
                  </dl>
                  <h3>Valor de movimientos del mes</h3>
                  <ul className="booking-list">
                    {Object.entries(summary.data.movement_values_minor).map(
                      ([name, value]) => (
                        <li key={name}>
                          {labels[name] ?? name} ·{" "}
                          {amount(value, summary.data.currency)}
                        </li>
                      ),
                    )}
                  </ul>
                </>
              )}
            </section>
          )}
          {pane === "stock" && (
            <section className="panel booking-form">
              <h2>
                <Boxes size={20} aria-hidden /> Existencias
              </h2>
              {stock.data?.length === 0 && (
                <p className="muted">Sin existencias registradas.</p>
              )}
              {stock.data?.map((row) => (
                <article
                  className="notice booking-form"
                  key={row.warehouse_id + row.item_id}
                >
                  <strong>
                    {row.product} · {row.warehouse}
                  </strong>
                  <span>
                    Físico {quantity(row.quantity_milli)} · Disponible{" "}
                    {quantity(row.available_milli)}
                    {row.reserved_milli > 0 &&
                      ` · Reservado ${quantity(row.reserved_milli)}`}{" "}
                    · Valor {amount(row.value_minor)}
                  </span>
                  {row.below_minimum && <span>Por debajo del mínimo</span>}
                  {row.lots
                    .filter((lot) => lot.code)
                    .map((lot) => (
                      <small key={lot.id}>
                        Lote {lot.code} · {quantity(lot.quantity_milli)} ·{" "}
                        {lot.expires_on ?? "Sin vencimiento"}
                        {lot.expired
                          ? " · Vencido"
                          : !lot.available
                            ? " · Bloqueado"
                            : ""}
                      </small>
                    ))}
                </article>
              ))}
            </section>
          )}
          {pane === "catalog" && (
            <section className="panel booking-form">
              <h2>Catálogo y almacenes</h2>
              {allowed("configure") && (
                <div className="pos-actions">
                  <button
                    className="button"
                    type="button"
                    onClick={() =>
                      setAction({
                        title: "Registrar almacén",
                        path: "warehouses",
                        values: { branch_id: id },
                        fields: [
                          { name: "code", label: "Código" },
                          { name: "name", label: "Nombre" },
                          select("kind", "Tipo", [
                            option("PRIMARY", "Principal"),
                            option("RETAIL", "Venta"),
                            option("SERVICE", "Servicios"),
                            option("QUARANTINE", "Cuarentena"),
                          ]),
                        ],
                      })
                    }
                  >
                    <Plus size={16} aria-hidden /> Almacén
                  </button>
                  <button
                    className="button"
                    type="button"
                    onClick={() =>
                      setAction({
                        title: "Registrar unidad, categoría o marca",
                        path: "catalog/entries",
                        fields: [
                          select("kind", "Tipo", [
                            option("UNIT", "Unidad"),
                            option("CATEGORY", "Categoría"),
                            option("BRAND", "Marca"),
                          ]),
                          { name: "code", label: "Código" },
                          { name: "name", label: "Nombre" },
                        ],
                      })
                    }
                  >
                    <Plus size={16} aria-hidden /> Entrada de catálogo
                  </button>
                  <button
                    className="button"
                    type="button"
                    onClick={() =>
                      setAction({
                        title: "Vincular producto al inventario",
                        path: "catalog/items",
                        fields: [
                          select(
                            "product_id",
                            "Producto del POS",
                            catalog.data?.products ?? [],
                          ),
                          select(
                            "material_id",
                            "Material operativo",
                            catalog.data?.materials ?? [],
                            true,
                          ),
                          select("unit_id", "Unidad base", entries("UNIT")),
                          select(
                            "category_id",
                            "Categoría",
                            entries("CATEGORY"),
                            true,
                          ),
                          select("brand_id", "Marca", entries("BRAND"), true),
                          number(
                            "minimum_milli",
                            "Existencia mínima",
                            "quantity",
                            0,
                            0,
                          ),
                          {
                            name: "lot_required",
                            label: "Requiere lote",
                            type: "checkbox",
                          },
                          select(
                            "conversion_unit",
                            "Presentación alternativa",
                            entries("UNIT"),
                            true,
                          ),
                          number(
                            "numerator",
                            "Factor numerador",
                            "number",
                            1,
                            1,
                          ),
                          number(
                            "denominator",
                            "Factor denominador",
                            "number",
                            1,
                            1,
                          ),
                        ],
                        serialize: ({
                          conversion_unit,
                          numerator,
                          denominator,
                          ...rest
                        }) => ({
                          ...rest,
                          conversions: conversion_unit
                            ? {
                                [String(conversion_unit)]: {
                                  numerator,
                                  denominator,
                                },
                              }
                            : {},
                        }),
                      })
                    }
                  >
                    <Plus size={16} aria-hidden /> Producto
                  </button>
                </div>
              )}
              <h3>Almacenes de la sucursal</h3>
              <ul className="booking-list">
                {localWarehouses.map((wh) => (
                  <li key={wh.id}>
                    {wh.name} · {wh.code}
                  </li>
                ))}
              </ul>
              <h3>Productos vinculados</h3>
              <ul className="booking-list">
                {items.map((row) => (
                  <li key={row.id}>{row.name}</li>
                ))}
              </ul>
            </section>
          )}
          {pane === "kardex" && (
            <section className="panel booking-form">
              <h2>
                <ClipboardList size={20} aria-hidden /> Kardex
              </h2>
              <div className="booking-form-grid">
                {(
                  [
                    ["warehouse_id", "Almacén", localWarehouses],
                    ["item_id", "Producto", items],
                    [
                      "kind",
                      "Movimiento",
                      Object.entries(labels)
                        .filter(([key]) =>
                          [
                            "OPENING",
                            "PURCHASE",
                            "TRANSFER_IN",
                            "TRANSFER_OUT",
                            "COUNT_IN",
                            "COUNT_OUT",
                            "DELIVERY",
                            "CONSUMPTION",
                            "RETURN",
                            "SUPPLIER_RETURN",
                          ].includes(key),
                        )
                        .map(([id, name]) => option(id, name)),
                    ],
                    ["start", "Desde", null],
                    ["end", "Hasta", null],
                  ] satisfies [keyof typeof filters, string, Option[] | null][]
                ).map(([key, label, options]) => {
                  const update = (value: string) => {
                    setFilters((current) => ({ ...current, [key]: value }));
                    setOffset(0);
                  };
                  return (
                    <label key={key}>
                      {label}
                      {options ? (
                        <select
                          value={filters[key]}
                          onChange={(event) => update(event.target.value)}
                        >
                          <option value="">Todos</option>
                          {options.map((row) => (
                            <option key={row.id} value={row.id}>
                              {row.name}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <input
                          type="date"
                          value={filters[key]}
                          onChange={(event) => update(event.target.value)}
                        />
                      )}
                    </label>
                  );
                })}
              </div>
              {allowed("reports") &&
                me.permissions.includes(
                  "tenant.financial_reports.export_advanced",
                ) && (
                  <div className="pos-actions">
                    {["csv", "xlsx", "pdf"].map((format) => (
                      <button
                        type="button"
                        key={format}
                        className="button"
                        onClick={() => void exportKardex(format)}
                      >
                        <Download size={16} aria-hidden /> Descargar{" "}
                        {format.toUpperCase()}
                      </button>
                    ))}
                  </div>
                )}
              {kardex.data?.length === 0 && (
                <p className="muted">Sin movimientos.</p>
              )}
              <ul className="booking-list">
                {kardex.data?.map((move) => (
                  <li key={move.id}>
                    {dateKey(
                      branch?.timezone ?? "America/Guatemala",
                      move.created_at,
                    )}{" "}
                    · {labels[move.kind] ?? move.kind} ·{" "}
                    {items.find((row) => row.id === move.item_id)?.name} ·{" "}
                    {quantity(move.quantity_milli)} ·{" "}
                    {amount(move.value_minor, move.currency)} · Saldo{" "}
                    {quantity(move.balance_milli)}
                    <p>
                      {move.branch} · {move.warehouse}
                      {move.lot_code ? " · Lote " + move.lot_code : ""} ·{" "}
                      {move.actor_name}
                    </p>
                    <p>
                      Fecha efectiva{" "}
                      {new Date(move.effective_at).toLocaleString("es-GT")} ·
                      Registro{" "}
                      {new Date(move.recorded_at).toLocaleString("es-GT")}
                    </p>
                    <p>
                      Costo unitario{" "}
                      {amount(move.unit_cost_minor, move.currency)} · Valor
                      acumulado {amount(move.balance_minor, move.currency)}
                    </p>
                    {["TRANSFER_OUT", "COUNT_IN", "COUNT_OUT"].includes(
                      move.kind,
                    ) && (
                      <button
                        type="button"
                        className="button"
                        onClick={() =>
                          setHistory({ id: move.origin_id, target: "document" })
                        }
                      >
                        Consultar origen
                      </button>
                    )}
                  </li>
                ))}
              </ul>
              <div className="pos-actions">
                <button
                  className="button"
                  type="button"
                  disabled={offset === 0}
                  onClick={() => setOffset((value) => value - 100)}
                >
                  Anterior
                </button>
                <button
                  className="button"
                  type="button"
                  disabled={kardex.data?.length !== 100}
                  onClick={() => setOffset((value) => value + 100)}
                >
                  Siguiente
                </button>
              </div>
            </section>
          )}
          {pane === "fulfillments" && (
            <section className="panel booking-form">
              <h2>Consumos y entregas</h2>
              {fulfillments.data?.length === 0 && (
                <p className="muted">Sin registros.</p>
              )}
              {fulfillments.data?.map((row) => (
                <article className="notice booking-form" key={row.id}>
                  <strong>
                    {labels[row.kind] ?? row.kind} ·{" "}
                    {labels[row.snapshot.status ?? "RECORDED"]}
                  </strong>
                  {row.snapshot.estimated_minor !== undefined && (
                    <span>Estimado {amount(row.snapshot.estimated_minor)}</span>
                  )}
                  {row.snapshot.actual_minor !== undefined && (
                    <span>Real {amount(row.snapshot.actual_minor)}</span>
                  )}
                  {row.snapshot.recipe?.map((part, index) => (
                    <p key={index}>
                      {items.find((item) => item.id === part.item_id)?.name ??
                        "Material"}{" "}
                      · Estimado {quantity(part.quantity_milli)}
                      {row.snapshot.actual_milli?.[index] !== undefined &&
                        " · Real " + quantity(row.snapshot.actual_milli[index])}
                    </p>
                  ))}
                  {row.snapshot.status === "PENDING" && (
                    <>
                      <p>
                        {row.snapshot.reason ??
                          "Selecciona un almacén para registrar el consumo."}
                      </p>
                      <button
                        type="button"
                        className="button"
                        onClick={() =>
                          setAction({
                            title: "Registrar consumo",
                            path: "consumptions/" + row.id + "/record",
                            fields: [
                              warehouse,
                              note,
                              ...(allowed("adjust")
                                ? (row.snapshot.recipe ?? []).map(
                                    (part, index) => ({
                                      ...number(
                                        String(index),
                                        "Cantidad real · " +
                                          (items.find(
                                            (item) => item.id === part.item_id,
                                          )?.name ?? "Material " + (index + 1)),
                                        "quantity",
                                        0,
                                      ),
                                      optional: true,
                                    }),
                                  )
                                : []),
                            ],
                            serialize: ({
                              warehouse_id,
                              note,
                              ...actual_milli
                            }) => ({
                              warehouse_id,
                              note,
                              actual_milli: Object.fromEntries(
                                Object.entries(actual_milli).filter(
                                  ([, value]) => value !== undefined,
                                ),
                              ),
                            }),
                          })
                        }
                      >
                        Registrar consumo
                      </button>
                    </>
                  )}
                </article>
              ))}
            </section>
          )}
        </>
      )}
      {(route === "compras" ||
        (route === "inventario" && pane === "documents")) &&
        id && (
          <section className="panel booking-form">
            <h2>
              <PackageOpen size={20} aria-hidden />{" "}
              {route === "compras"
                ? "Órdenes de compra"
                : "Transferencias y conteos"}
            </h2>
            {route === "compras" &&
              replenishment.data &&
              replenishment.data.length > 0 && (
                <details className="notice booking-form">
                  <summary>Sugerencias de reposición</summary>
                  <p>
                    El objetivo suma el mínimo y el consumo diario promedio de
                    los últimos 30 días durante el plazo del proveedor. Se resta
                    el stock disponible y la compra aprobada pendiente.
                  </p>
                  {replenishment.data.map((row) => (
                    <article
                      className="booking-form"
                      key={row.warehouse_id + row.item_id}
                    >
                      <strong>
                        {row.product} · {row.warehouse}
                      </strong>
                      <span>
                        Sugerido {quantity(row.suggested_milli)} · Disponible{" "}
                        {quantity(row.available_milli)} · En compras{" "}
                        {quantity(row.pending_milli)}
                      </span>
                      <button
                        type="button"
                        className="button"
                        onClick={() =>
                          setAction({
                            title: "Borrador de reposición",
                            path: "purchases",
                            fields: [
                              {
                                ...select(
                                  "supplier_id",
                                  "Proveedor",
                                  suppliers.data?.filter((row) => row.active) ??
                                    [],
                                ),
                                value: row.supplier_id,
                              },
                              { ...warehouse, value: row.warehouse_id },
                              note,
                            ],
                            lines: valued,
                            initialLines: [
                              {
                                item_id: row.item_id,
                                quantity_milli: row.suggested_milli,
                              },
                            ],
                          })
                        }
                      >
                        Preparar borrador
                      </button>
                    </article>
                  ))}
                </details>
              )}
            <div className="pos-actions">
              {route === "compras" && allowed("purchases") && (
                <button
                  type="button"
                  className="button"
                  onClick={() =>
                    setAction({
                      title: "Nueva orden de compra",
                      path: "purchases",
                      fields: [
                        select(
                          "supplier_id",
                          "Proveedor",
                          suppliers.data?.filter((row) => row.active) ?? [],
                        ),
                        warehouse,
                        {
                          name: "expected_on",
                          label: "Fecha esperada",
                          type: "date",
                          optional: true,
                        },
                        note,
                      ],
                      lines: valued,
                    })
                  }
                >
                  <Plus size={16} aria-hidden /> Orden de compra
                </button>
              )}
              {route === "inventario" && allowed("transfer") && (
                <button
                  type="button"
                  className="button"
                  onClick={() =>
                    setAction({
                      title: "Nueva transferencia",
                      path: "transfers",
                      values: { approval_required: true },
                      fields: [
                        warehouse,
                        select(
                          "destination_id",
                          "Almacén de destino",
                          activeWarehouses.map((row) =>
                            option(
                              row.id,
                              me.branches.find((b) => b.id === row.branch_id)
                                ?.name +
                                " · " +
                                row.name,
                            ),
                          ),
                        ),
                        note,
                      ],
                      lines: itemFields,
                    })
                  }
                >
                  <Plus size={16} aria-hidden /> Transferencia
                </button>
              )}
              {route === "inventario" && allowed("count") && (
                <button
                  type="button"
                  className="button"
                  onClick={() =>
                    setAction({
                      title: "Nuevo conteo",
                      attachmentLabel: "Evidencia del conteo",
                      path: "counts",
                      fields: [
                        warehouse,
                        select(
                          "assignee_id",
                          "Responsable",
                          counters.data ?? [],
                          true,
                        ),
                        {
                          name: "cycle",
                          label: "Conteo cíclico",
                          type: "checkbox",
                        },
                        note,
                      ],
                      lines: [
                        itemFields[0],
                        itemFields[3],
                        itemFields[4],
                        number(
                          "counted_milli",
                          "Cantidad contada",
                          "quantity",
                          0,
                        ),
                        number(
                          "new_value_minor",
                          "Valor del sobrante",
                          "money",
                          0,
                          0,
                        ),
                      ],
                    })
                  }
                >
                  <Plus size={16} aria-hidden /> Conteo físico
                </button>
              )}
              {route === "inventario" && allowed("count") && (
                <button
                  type="button"
                  className="button"
                  onClick={() =>
                    setAction({
                      title: "Preparar conteo ciego",
                      path: "counts",
                      attachmentLabel: "Evidencia del conteo",
                      fields: [
                        warehouse,
                        select(
                          "assignee_id",
                          "Responsable",
                          counters.data ?? [],
                          true,
                        ),
                        {
                          name: "cycle",
                          label: "Conteo cíclico",
                          type: "checkbox",
                        },
                        note,
                      ],
                      lines: [itemFields[0], itemFields[3], itemFields[4]],
                      values: { mode: "BLIND" },
                      serialize: ({ lines, ...values }) => ({
                        ...values,
                        lines: (lines as Record<string, unknown>[]).map(
                          (line) => ({ ...line, counted_milli: 0 }),
                        ),
                      }),
                    })
                  }
                >
                  Conteo ciego
                </button>
              )}
            </div>
            {documents.data
              ?.filter(
                (row) => (route === "compras") === (row.kind === "PURCHASE"),
              )
              .map((row) => {
                const path =
                  (row.kind === "PURCHASE"
                    ? "purchases/"
                    : row.kind === "TRANSFER"
                      ? "transfers/"
                      : "counts/") + row.id;
                const isPurchase = row.kind === "PURCHASE";
                const isCounter =
                  (row.data.assignee_id || row.actor_id) === me.user.id;
                const isBlind =
                  row.kind === "COUNT" && row.data.mode === "BLIND";
                const blindLines = row.data.lines ?? [];
                return (
                  <article className="notice booking-form" key={row.id}>
                    <strong>
                      {labels[row.kind]} · {labels[row.status]}
                    </strong>
                    <span>{row.data.note}</span>
                    {isBlind && (
                      <ul className="booking-list">
                        {blindLines.map((line) => (
                          <li key={line.item_id + (line.lot_code ?? "")}>
                            {items.find((item) => item.id === line.item_id)
                              ?.name ?? line.item_id}
                            {line.lot_code && " · " + line.lot_code}
                            {" · "}
                            {line.counted_milli === null
                              ? "Pendiente de captura"
                              : quantity(line.counted_milli)}
                            {line.expected_milli !== undefined &&
                              line.counted_milli !== null &&
                              " · Diferencia " +
                                quantity(
                                  line.counted_milli - line.expected_milli,
                                )}
                          </li>
                        ))}
                      </ul>
                    )}
                    <div className="pos-actions">
                      <button
                        type="button"
                        className="button"
                        onClick={() =>
                          setHistory({ id: row.id, target: "document" })
                        }
                      >
                        Historial
                      </button>
                      {row.kind === "TRANSFER" &&
                        row.data.approval_required &&
                        row.status === "DRAFT" &&
                        allowed("transfer") && (
                          <button
                            type="button"
                            className="button"
                            onClick={() =>
                              stateAction(
                                "Solicitar aprobación",
                                path + "/status/submit",
                                row.version,
                              )
                            }
                          >
                            Solicitar aprobación
                          </button>
                        )}
                      {row.kind === "TRANSFER" &&
                        row.status === "PENDING" &&
                        row.actor_id !== me.user.id &&
                        allowed("adjust") && (
                          <button
                            type="button"
                            className="button"
                            onClick={() =>
                              stateAction(
                                "Aprobar transferencia",
                                path + "/status/approve",
                                row.version,
                              )
                            }
                          >
                            Aprobar transferencia
                          </button>
                        )}
                      {isBlind &&
                        row.status === "DRAFT" &&
                        isCounter &&
                        allowed("count") && (
                          <button
                            type="button"
                            className="button"
                            onClick={() =>
                              setAction({
                                title: "Guardar lectura de conteo",
                                path: path + "/readings",
                                method: "PUT",
                                fields: [note],
                                values: { version: row.version },
                                lines: [
                                  itemFields[0],
                                  itemFields[3],
                                  itemFields[4],
                                  number(
                                    "counted_milli",
                                    "Cantidad contada",
                                    "quantity",
                                    0,
                                  ),
                                ],
                                initialLines: blindLines.map(
                                  ({
                                    item_id,
                                    lot_code,
                                    expires_on,
                                    counted_milli,
                                  }) => ({
                                    item_id,
                                    lot_code,
                                    expires_on,
                                    counted_milli,
                                  }),
                                ),
                                serialize: ({ lines, ...values }) => ({
                                  ...values,
                                  readings: lines,
                                }),
                              })
                            }
                          >
                            Guardar lecturas
                          </button>
                        )}
                      {row.status === "DRAFT" &&
                        (isPurchase
                          ? allowed("purchases")
                          : row.kind === "COUNT" &&
                            allowed("count") &&
                            isCounter &&
                            (!isBlind ||
                              blindLines.every(
                                (line) => line.counted_milli !== null,
                              ))) && (
                          <button
                            type="button"
                            className="button"
                            onClick={() =>
                              stateAction(
                                "Enviar a revisión",
                                path +
                                  (isPurchase ? "/status/submit" : "/submit"),
                                row.version,
                              )
                            }
                          >
                            Enviar a revisión
                          </button>
                        )}
                      {isPurchase &&
                        row.status === "PENDING" &&
                        allowed("approve") &&
                        ["approve", "reject"].map((step, index) => (
                          <button
                            key={step}
                            type="button"
                            className="button"
                            onClick={() =>
                              stateAction(
                                index ? "Rechazar compra" : "Aprobar compra",
                                path + "/status/" + step,
                                row.version,
                              )
                            }
                          >
                            {index ? "Rechazar" : "Aprobar"}
                          </button>
                        ))}
                      {isPurchase &&
                        ["APPROVED", "PARTIAL"].includes(row.status) &&
                        allowed("receive") && (
                          <button
                            type="button"
                            className="button"
                            onClick={() =>
                              setAction({
                                title: "Registrar recepción de compra",
                                attachmentLabel: "Comprobante del proveedor",
                                path: path + "/receipts",
                                values: { version: row.version },
                                fields: [
                                  {
                                    name: "invoice",
                                    label: "Número de factura",
                                  },
                                  {
                                    name: "due_on",
                                    label: "Vencimiento",
                                    type: "date",
                                    value: today,
                                  },
                                  number(
                                    "freight_minor",
                                    "Flete",
                                    "money",
                                    0,
                                    0,
                                  ),
                                  number(
                                    "other_cost_minor",
                                    "Otros costos",
                                    "money",
                                    0,
                                    0,
                                  ),
                                  number(
                                    "insurance_minor",
                                    "Seguro",
                                    "money",
                                    0,
                                    0,
                                  ),
                                  number(
                                    "nonrecoverable_tax_minor",
                                    "Impuestos no recuperables",
                                    "money",
                                    0,
                                    0,
                                  ),
                                  note,
                                ],
                                lines: valued,
                              })
                            }
                          >
                            Recibir productos
                          </button>
                        )}
                      {row.kind === "TRANSFER" &&
                        (row.status === "APPROVED" ||
                          (row.status === "DRAFT" &&
                            !row.data.approval_required)) &&
                        allowed("transfer") && (
                          <button
                            type="button"
                            className="button"
                            onClick={() =>
                              stateAction(
                                "Despachar transferencia",
                                path + "/dispatch",
                                row.version,
                              )
                            }
                          >
                            Despachar
                          </button>
                        )}
                      {row.kind === "TRANSFER" &&
                        ["IN_TRANSIT", "PARTIAL"].includes(row.status) &&
                        allowed("transfer") && (
                          <button
                            type="button"
                            className="button"
                            onClick={() =>
                              setAction({
                                title: "Recibir transferencia",
                                path: path + "/receipts",
                                values: { version: row.version },
                                fields: [note],
                                lines: itemFields,
                              })
                            }
                          >
                            Recibir
                          </button>
                        )}
                      {row.kind === "TRANSFER" &&
                        ["IN_TRANSIT", "PARTIAL"].includes(row.status) &&
                        allowed("adjust") && (
                          <button
                            className="button"
                            type="button"
                            onClick={() =>
                              setAction({
                                title: "Resolver diferencia",
                                path: path + "/resolve",
                                values: { version: row.version },
                                fields: [
                                  select("disposition", "Situación del saldo", [
                                    option("MISSING", "Faltante"),
                                    option(
                                      "QUARANTINE",
                                      "Dañado para cuarentena",
                                    ),
                                  ]),
                                  select(
                                    "warehouse_id",
                                    "Cuarentena",
                                    activeWarehouses.filter(
                                      (wh) =>
                                        wh.kind === "QUARANTINE" &&
                                        wh.branch_id ===
                                          row.destination_branch_id,
                                    ),
                                    true,
                                  ),
                                  note,
                                ],
                              })
                            }
                          >
                            Resolver diferencia
                          </button>
                        )}
                      {row.kind === "COUNT" &&
                        row.status === "PENDING" &&
                        row.actor_id !== me.user.id &&
                        !isCounter &&
                        allowed("adjust") && (
                          <button
                            type="button"
                            className="button"
                            onClick={() => {
                              const excess = blindLines.flatMap(
                                (line, index) =>
                                  line.counted_milli !== null &&
                                  line.expected_milli !== undefined &&
                                  line.counted_milli > line.expected_milli
                                    ? [
                                        {
                                          index,
                                          label:
                                            items.find(
                                              (item) =>
                                                item.id === line.item_id,
                                            )?.name ?? line.item_id,
                                        },
                                      ]
                                    : [],
                              );
                              setAction({
                                title: "Confirmar conteo",
                                path: path + "/confirm",
                                values: { version: row.version },
                                fields: [
                                  note,
                                  ...excess.map((line) =>
                                    number(
                                      String(line.index),
                                      "Valor del sobrante · " + line.label,
                                      "money",
                                      0,
                                    ),
                                  ),
                                ],
                                serialize: ({
                                  note,
                                  version,
                                  ...confirmed_values
                                }) => ({ note, version, confirmed_values }),
                              });
                            }}
                          >
                            Confirmar ajuste
                          </button>
                        )}
                    </div>
                  </article>
                );
              })}
            {documents.data?.filter(
              (row) => (route === "compras") === (row.kind === "PURCHASE"),
            ).length === 0 && (
              <p className="muted">Sin documentos registrados.</p>
            )}
          </section>
        )}
      {route === "proveedores" && (
        <section className="panel booking-form">
          <h2>Directorio de proveedores</h2>
          <button
            type="button"
            className="button"
            onClick={() =>
              setAction({
                title: "Registrar proveedor",
                path: "suppliers",
                fields: [
                  { name: "code", label: "Código" },
                  { name: "name", label: "Nombre" },
                  { name: "nit", label: "NIT", optional: true },
                  { name: "contact", label: "Contacto", optional: true },
                  {
                    name: "email",
                    label: "Correo",
                    type: "email",
                    optional: true,
                  },
                  {
                    name: "phone",
                    label: "Teléfono",
                    type: "tel",
                    optional: true,
                  },
                  number("terms_days", "Días de crédito", "number", 0, 0),
                ],
              })
            }
          >
            <Plus size={16} aria-hidden /> Proveedor
          </button>
          {suppliers.data?.map((row) => (
            <article className="notice booking-form" key={row.id}>
              <strong>
                {row.name} · {row.code}
              </strong>
              <span>
                {row.data.contact} · Crédito {row.data.terms_days} días
              </span>
              {allowed("view") && (
                <button
                  type="button"
                  className="button"
                  onClick={() =>
                    setAction({
                      title: "Catálogo de " + row.name,
                      path: "suppliers/" + row.id + "/catalog",
                      method: "PUT",
                      lines: [
                        select("item_id", "Producto o insumo", items),
                        select("unit_id", "Presentación", entries("UNIT")),
                        { name: "code", label: "Código del proveedor" },
                        {
                          ...number(
                            "quoted_minor",
                            "Costo cotizado",
                            "money",
                            0,
                          ),
                          optional: true,
                        },
                        {
                          name: "quoted_on",
                          label: "Fecha de cotización",
                          type: "date",
                          optional: true,
                        },
                        number(
                          "minimum_milli",
                          "Mínimo en unidad base",
                          "quantity",
                          0,
                          0,
                        ),
                        number("lead_days", "Días de entrega", "number", 0, 0),
                      ],
                      initialLines: row.data.catalog,
                      allowEmpty: true,
                      serialize: ({ lines }) => ({ items: lines }),
                    })
                  }
                >
                  Editar catálogo
                </button>
              )}
            </article>
          ))}
        </section>
      )}
      {route === "cuentas-por-pagar" && id && (
        <section className="booking-form">
          <InventoryReports
            scope={scope}
            me={me}
            warehouses={[]}
            items={[]}
            supplier
          />
          <section className="panel booking-form">
            <h2>Cuentas por pagar</h2>
            {payables.data?.length === 0 && (
              <p className="muted">Sin cuentas pendientes de proveedores.</p>
            )}
            {payables.data?.map((row) => (
              <article className="notice booking-form" key={row.id}>
                <strong>
                  Factura {row.invoice} · {labels[row.status]}
                </strong>
                <span>
                  Saldo {amount(row.balance_minor, row.currency)} · Vence{" "}
                  {row.due_on} ·{" "}
                  {row.aging === "CURRENT" ? "Al día" : row.aging + " días"}
                </span>
                <button
                  type="button"
                  className="button"
                  onClick={() => setHistory({ id: row.id, target: "payable" })}
                >
                  Historial de pagos
                </button>
                {row.balance_minor > 0 && (
                  <button
                    type="button"
                    className="button"
                    onClick={() =>
                      setAction({
                        title: "Registrar pago de proveedor",
                        attachmentLabel: "Comprobante de pago",
                        path: "payables/" + row.id + "/payments",
                        fields: [
                          number("amount_minor", "Importe", "money", 0.01),
                          select("method", "Método", [
                            option("TRANSFER", "Transferencia"),
                            option("CARD", "Tarjeta"),
                            option("CHECK", "Cheque"),
                            option("EXTERNAL_CASH", "Efectivo externo"),
                            ...(cash.data?.length
                              ? [option("CASH", "Efectivo de caja")]
                              : []),
                          ]),
                          ...(cash.data?.length
                            ? [
                                select(
                                  "cash_session_id",
                                  "Caja abierta",
                                  cash.data,
                                  true,
                                ),
                              ]
                            : []),
                          { name: "reference", label: "Referencia del pago" },
                        ],
                      })
                    }
                  >
                    Registrar pago
                  </button>
                )}
              </article>
            ))}
          </section>
        </section>
      )}
      {action && (
        <InventoryDialog
          scope={scope}
          action={action}
          close={() => setAction(undefined)}
          saved={save}
        />
      )}
      {history && (
        <InventoryHistory
          scope={scope}
          {...history}
          close={() => setHistory(undefined)}
          permissions={me.permissions}
          setAction={setAction}
        />
      )}
    </section>
  );
}
