"use client";

import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { toast } from "sonner";
import { amount } from "@/features/appointments/shared";
import { message, workspaceApi, type Me } from "@/lib/api";
import { quantity, type Option } from "./forms";

type Position = {
  branch_id: string;
  warehouse_id: string;
  item_id: string;
  lot: string | null;
  branch: string;
  warehouse: string;
  product: string;
  unit: string;
  currency: string;
  initial_milli: number;
  entries_milli: number;
  exits_milli: number;
  quantity_milli: number;
  value_minor: number;
  average_cost_minor_per_unit: number | null;
};
type History = {
  positions: Position[];
  total_by_currency: Record<string, number>;
  by_branch: {
    branch_id: string;
    branch: string;
    currency: string;
    value_minor: number;
    purchase_minor: number;
    consumption_minor: number;
    product_cost_minor: number;
    adjustments_minor: number;
  }[];
};
type Margin = {
  key: string;
  currency: string;
  gross_minor: number;
  discount_minor: number;
  refund_minor: number;
  net_minor: number;
  product_cost_minor: number;
  material_cost_minor: number;
  commission_minor: number;
  contribution_minor: number | null;
  pending_cost_lines: number;
  expense_minor?: number;
  operating_minor?: number | null;
};
type Profitability = {
  groups: Margin[];
  total_by_currency: Record<string, Margin>;
};
type SupplierStatement = {
  rows: {
    id: string;
    supplier: string;
    branch: string;
    invoice: string;
    due_on: string;
    aging: string;
    balance_minor: number;
    currency: string;
  }[];
  total_by_currency: Record<string, { balance_minor: number }>;
};

export function InventoryReports({
  scope,
  me,
  warehouses,
  items,
  finance = false,
  supplier = false,
}: {
  scope: string;
  me: Me;
  warehouses: Option[];
  items: Option[];
  finance?: boolean;
  supplier?: boolean;
}) {
  const [report, setReport] = useState(
    supplier ? "supplier-statement" : finance ? "profitability" : "historical",
  );
  const [params, setParams] = useState("");
  const consolidated = me.permissions.includes(
    "tenant.financial_reports.consolidated",
  );
  const allowedFinance = me.permissions.includes("tenant.finance.view");
  const path = "/tenant/inventory/reports/" + report;
  const query = useQuery({
    queryKey: ["inventory", scope, report, params],
    enabled: !!params,
    queryFn: () =>
      workspaceApi<History | Profitability | SupplierStatement>(
        scope,
        path + "?" + params,
      ),
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const next = new URLSearchParams();
    for (const key of ["start", "cutoff"] as const) {
      const field = String(form.get(key) || "");
      if (field) next.set(key, new Date(field).toISOString());
    }
    for (const key of ["warehouse_id", "item_id", "group_by"]) {
      const value = String(form.get(key) || "");
      if (value) next.set(key, value);
    }
    for (const value of form.getAll("branch_id"))
      next.append("branch_id", String(value));
    setParams(next.toString());
  }
  async function download(format: string) {
    try {
      const response = await fetch(
        "/api/v1" + path + "/" + format + "?" + params,
        {
          method: "POST",
          headers: { "X-Raiz-Workspace": scope, "X-Raiz-Request": "1" },
        },
      );
      if (!response.ok) throw new Error();
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = report + "." + format;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      toast.error("No se pudo descargar el reporte.");
    }
  }
  return (
    <section className="panel booking-form">
      <h2>
        {supplier
          ? "Estado de cuentas a fecha de corte"
          : finance
            ? "Rentabilidad con costos reales"
            : "Reportes de inventario"}
      </h2>
      {!finance && !supplier && allowedFinance && (
        <label>
          Reporte
          <select
            value={report}
            onChange={(event) => {
              setReport(event.target.value);
              setParams("");
            }}
          >
            <option value="historical">
              Existencias y valorización histórica
            </option>
            <option value="profitability">Rentabilidad</option>
          </select>
        </label>
      )}
      <form className="booking-form" onSubmit={submit}>
        <div className="booking-form-grid">
          <label>
            Desde, hora del dispositivo
            <input type="datetime-local" name="start" />
          </label>
          <label>
            Fecha de corte, hora del dispositivo
            <input type="datetime-local" name="cutoff" required />
          </label>
          <label>
            {consolidated ? "Sucursales · ninguna para todas" : "Sucursal"}
            <select
              name="branch_id"
              multiple={consolidated}
              required={!consolidated}
              defaultValue={
                consolidated
                  ? me.branch_id
                    ? [me.branch_id]
                    : []
                  : me.branch_id || ""
              }
            >
              {me.branches.map((branch) => (
                <option key={branch.id} value={branch.id}>
                  {branch.name}
                </option>
              ))}
            </select>
          </label>
          {report === "historical" ? (
            <>
              <label>
                Almacén
                <select name="warehouse_id">
                  <option value="">Todos</option>
                  {warehouses.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Producto
                <select name="item_id">
                  <option value="">Todos</option>
                  {items.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
            </>
          ) : (
            <label>
              Agrupar por
              <select name="group_by">
                <option value="branch">Sucursal</option>
                <option value="service">Servicio</option>
                <option value="product">Producto</option>
                <option value="specialist">Especialista</option>
                <option value="package">Paquete</option>
              </select>
            </label>
          )}
        </div>
        <button className="button primary" type="submit">
          Consultar reporte
        </button>
      </form>
      {query.isFetching && <p role="status">Consultando reporte…</p>}
      {query.isError && (
        <p role="alert" className="notice">
          {message(query.error)}
        </p>
      )}
      {query.data &&
        me.permissions.includes("tenant.financial_reports.export_advanced") && (
          <div className="pos-actions">
            {["csv", "xlsx", "pdf"].map((format) => (
              <button
                className="button"
                type="button"
                key={format}
                onClick={() => void download(format)}
              >
                <Download size={16} aria-hidden /> {format.toUpperCase()}
              </button>
            ))}
          </div>
        )}
      {query.data && "positions" in query.data && (
        <>
          {query.data.by_branch.length > 1 && (
            <ul className="booking-list">
              {query.data.by_branch.map((branch) => (
                <li key={branch.branch_id + branch.currency}>
                  <strong>
                    {branch.branch} · {branch.currency}
                  </strong>
                  <p>
                    Valor {amount(branch.value_minor, branch.currency)} ·
                    Compras {amount(branch.purchase_minor, branch.currency)}
                    {" · "}Consumo{" "}
                    {amount(branch.consumption_minor, branch.currency)} · Costo
                    de productos{" "}
                    {amount(branch.product_cost_minor, branch.currency)}
                    {" · "}Ajustes{" "}
                    {amount(branch.adjustments_minor, branch.currency)}
                  </p>
                </li>
              ))}
            </ul>
          )}
          {Object.entries(query.data.total_by_currency).map(
            ([currency, total]) => (
              <strong key={currency}>
                Valor de inventario · {amount(total, currency)}
              </strong>
            ),
          )}
          {query.data.positions.length === 0 && (
            <p>Sin movimientos en el corte seleccionado.</p>
          )}
          <ul className="booking-list">
            {query.data.positions.map((row) => (
              <li
                key={[
                  row.branch_id,
                  row.warehouse_id,
                  row.item_id,
                  row.lot,
                  row.currency,
                ].join(":")}
              >
                <strong>{row.product}</strong> · {row.branch} · {row.warehouse}
                {row.lot ? " · " + row.lot : ""}
                <p>
                  Inicial {quantity(row.initial_milli)} · Entradas{" "}
                  {quantity(row.entries_milli)} · Salidas{" "}
                  {quantity(row.exits_milli)} · Saldo{" "}
                  {quantity(row.quantity_milli)} {row.unit}
                </p>
                <p>
                  Valor {amount(row.value_minor, row.currency)}
                  {row.average_cost_minor_per_unit === null
                    ? ""
                    : " · Promedio histórico " +
                      amount(row.average_cost_minor_per_unit, row.currency)}
                </p>
              </li>
            ))}
          </ul>
        </>
      )}
      {query.data &&
        !("positions" in query.data) &&
        !("groups" in query.data) && (
          <ul className="booking-list">
            {query.data.rows.map((row) => (
              <li key={row.id}>
                {row.supplier} · {row.branch} · Factura {row.invoice} · Vence{" "}
                {row.due_on} · {row.aging} · Saldo{" "}
                {amount(row.balance_minor, row.currency)}
              </li>
            ))}
          </ul>
        )}
      {query.data && "groups" in query.data && (
        <>
          {Object.entries(query.data.total_by_currency).map(
            ([currency, row]) => (
              <article className="notice booking-form" key={currency}>
                <strong>Ventas netas {amount(row.net_minor, currency)}</strong>
                <p>
                  Bruto {amount(row.gross_minor, currency)} · Descuentos{" "}
                  {amount(row.discount_minor, currency)} · Devoluciones{" "}
                  {amount(row.refund_minor, currency)}
                </p>
                <p>
                  Productos {amount(row.product_cost_minor, currency)} ·
                  Materiales {amount(row.material_cost_minor, currency)} ·
                  Comisiones {amount(row.commission_minor, currency)}
                </p>
                <p>
                  Gastos {amount(row.expense_minor ?? 0, currency)} · Resultado{" "}
                  {row.operating_minor == null
                    ? "Pendiente de costos"
                    : amount(row.operating_minor, currency)}
                </p>
                <p>{row.pending_cost_lines} líneas con costos pendientes</p>
              </article>
            ),
          )}
          {query.data.groups.length === 0 && (
            <p>Sin cuentas emitidas en el período.</p>
          )}
          <ul className="booking-list">
            {query.data.groups.map((row) => (
              <li key={row.currency + row.key}>
                {row.key} · Neto {amount(row.net_minor, row.currency)} ·
                Contribución{" "}
                {row.contribution_minor === null
                  ? "Pendiente"
                  : amount(row.contribution_minor, row.currency)}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
