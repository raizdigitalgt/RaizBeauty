"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { message, workspaceApi, type Me } from "@/lib/api";
import { addDays, amount, dateKey } from "@/features/appointments/shared";

const labels: Record<string, string> = {
  CART_CHANGE: "Recálculo de conceptos",
  FUND_CORRECTION: "Corrección de fondos",
  margin_bps: "Margen estimado (%)",
  sales_gross_minor: "Ventas brutas",
  discounts_minor: "Descuentos",
  sales_net_minor: "Ventas netas",
  refunds_minor: "Devoluciones",
  collected_minor: "Cobros efectivos",
  deposits_received_minor: "Anticipos recibidos",
  deposits_applied_minor: "Anticipos aplicados",
  deposits_available_minor: "Anticipos disponibles",
  credit_sales_minor: "Ventas al crédito",
  receivable_minor: "Cuentas por cobrar",
  overdue_minor: "Cuentas vencidas",
  expenses_minor: "Gastos operativos",
  other_income_minor: "Otros ingresos",
  tip_generated_minor: "Propinas recibidas",
  tip_pending_minor: "Propinas pendientes",
  tip_settled_minor: "Propinas liquidadas",
  commission_generated_minor: "Comisiones generadas",
  commission_pending_minor: "Comisiones pendientes",
  commission_settled_minor: "Comisiones liquidadas",
  open_sessions: "Cajas abiertas",
  cash_difference_minor: "Diferencias de caja",
  estimated_margin_minor: "Margen de contribución estimado",
  estimated_operating_minor: "Resultado operativo estimado",
  material_cost_minor: "Costo estimado de materiales",
  product_cost_minor: "Costo estimado de productos",
  cash_in_minor: "Entradas de efectivo",
  cash_out_minor: "Salidas de efectivo",
  electronic_minor: "Pagos electrónicos",
  installments_minor: "Abonos",
  opening_minor: "Saldo anterior",
  closing_minor: "Saldo final",
  balance_minor: "Saldo",
  current_minor: "Saldo vigente",
  payments_minor: "Abonos recibidos",
  customer_count: "Clientes con deuda",
  due_soon_count: "Próximas a vencer",
  CURRENT: "Por vencer",
  DAYS_1_30: "1–30 días",
  DAYS_31_60: "31–60 días",
  DAYS_61_90: "61–90 días",
  OVER_90: "Más de 90 días",
  UNDATED: "Sin vencimiento",
  SALE: "Venta",
  CREDIT_SALE: "Venta al crédito",
  PAYMENT: "Pago",
  INSTALLMENT: "Abono",
  DEPOSIT: "Anticipo aplicado",
  DEPOSIT_APPLIED: "Anticipo aplicado",
  DEPOSIT_RECEIVED: "Anticipo recibido",
  REFUND: "Devolución",
  VOID: "Anulación",
  DUE_CHANGE: "Cambio de vencimiento",
  ADJUSTMENT: "Ajuste de saldo",
  EXPENSE: "Gasto",
  INCOME: "Ingreso",
};
const groups: Record<string, string> = {
  methods: "Cobros por método de pago",
  products: "Ventas por producto",
  services: "Ventas por servicio",
  specialists: "Ventas por especialista",
  expenses: "Gastos por categoría",
};
const colors = ["var(--primary)", "#4CC9A0", "#F2B766", "#648BEE", "#F07178"];
type Totals = Record<string, number>;
type Series = { date: string } & Record<string, string | number>;
type Dashboard = {
  branch_id: string;
  branch: string;
  currency: string;
  totals: Totals;
  previous?: Totals;
  series: Series[];
  groups: Record<string, Totals>;
  operations?: {
    date: string;
    kind: string;
    reference: string;
    amount_minor: number;
  }[];
};

export function ExportLinks({
  path,
  permissions,
  print = false,
}: {
  path: string;
  permissions: string[];
  print?: boolean;
}) {
  if (!permissions.includes("tenant.sales.export")) return null;
  return (
    <div className="booking-actions">
      {(permissions.includes("tenant.financial_reports.export_advanced")
        ? ["csv", "xlsx", "pdf"]
        : ["csv"]
      ).map((format) => (
        <a key={format} href={`/api/v1${path}&format=${format}`}>
          Exportar {format.toUpperCase()}
        </a>
      ))}
      {print &&
        permissions.includes("tenant.financial_reports.export_advanced") && (
          <a
            href={`/api/v1${path}&format=pdf&inline=true`}
            target="_blank"
            rel="noreferrer"
          >
            Imprimir estado de cuenta
          </a>
        )}
    </div>
  );
}

function display(key: string, value: number, currency: string) {
  if (key.endsWith("_bps"))
    return new Intl.NumberFormat("es-GT", {
      style: "percent",
      maximumFractionDigits: 2,
    }).format(value / 10000);
  return key.endsWith("_minor") || key in buckets
    ? amount(value, currency)
    : value;
}

function Metrics({
  totals,
  currency,
  previous,
}: {
  totals: Totals;
  currency: string;
  previous?: Totals;
}) {
  return (
    <dl className="finance-metrics">
      {Object.entries(totals).map(([key, value]) => (
        <div className="notice" key={key}>
          <dt>{labels[key] ?? key}</dt>
          <dd>{display(key, value, currency)}</dd>
          {previous?.[key] !== undefined && (
            <small>
              Período anterior {display(key, previous[key], currency)}
            </small>
          )}
        </div>
      ))}
    </dl>
  );
}

function dayRange(preset: string, today: string) {
  const month = today.slice(0, 7) + "-01";
  const lastMonth = addDays(month, -1);
  switch (preset) {
    case "today":
      return [today, today];
    case "yesterday":
      return [addDays(today, -1), addDays(today, -1)];
    case "seven":
      return [addDays(today, -6), today];
    case "thirty":
      return [addDays(today, -29), today];
    case "prior":
      return [lastMonth.slice(0, 7) + "-01", lastMonth];
    case "year":
      return [today.slice(0, 4) + "-01-01", today];
    default:
      return [month, today];
  }
}

function Charts({ row }: { row: Dashboard }) {
  return (
    <div className="finance-charts">
      {[
        ["Ventas y cobros", "sales_net_minor", "collected_minor"],
        ["Evolución de cuentas por cobrar", "receivable_minor"],
        [
          "Comisiones y devoluciones",
          "commission_generated_minor",
          "refunds_minor",
        ],
        [
          "Rentabilidad estimada",
          "estimated_margin_minor",
          "estimated_operating_minor",
        ],
      ].map(([title, ...keys]) => {
        const valid = keys.filter((key) =>
          row.series.some((point) => point[key] !== undefined),
        );
        return (
          valid.length > 0 && (
            <section className="notice" key={title} aria-label={title}>
              <h3>{title}</h3>
              <ResponsiveContainer width="100%" height={230}>
                <LineChart data={row.series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                  <XAxis dataKey="date" minTickGap={24} />
                  <YAxis tickFormatter={(value) => String(value / 100)} />
                  <Tooltip
                    formatter={(value) => amount(Number(value), row.currency)}
                  />
                  <Legend />
                  {valid.map((key, index) => (
                    <Line
                      key={key}
                      dataKey={key}
                      name={labels[key]}
                      stroke={colors[index]}
                      strokeWidth={2}
                      connectNulls
                    />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            </section>
          )
        );
      })}
      {Object.entries(row.groups).map(([key, entries]) => (
        <section className="notice" key={key} aria-label={groups[key]}>
          <h3>{groups[key]}</h3>
          <ResponsiveContainer width="100%" height={230}>
            <BarChart
              data={Object.entries(entries).map(([name, value]) => ({
                name,
                value,
              }))}
            >
              <XAxis dataKey="name" minTickGap={10} />
              <YAxis tickFormatter={(value) => String(value / 100)} />
              <Tooltip
                formatter={(value) => amount(Number(value), row.currency)}
              />
              <Bar dataKey="value" name="Importe" fill={colors[1]} />
            </BarChart>
          </ResponsiveContainer>
        </section>
      ))}
    </div>
  );
}

export function FinanceDashboard({
  scope,
  branch,
  zone,
  me,
}: {
  scope: string;
  branch: string;
  zone: string;
  me: Me;
}) {
  const today = dateKey(zone);
  const [preset, setPreset] = useState("month");
  const [customStart, setStart] = useState(today);
  const [customEnd, setEnd] = useState(today);
  const [daily, setDaily] = useState(false);
  const [consolidated, setConsolidated] = useState(false);
  const [specialist, setSpecialist] = useState("");
  const [method, setMethod] = useState("");
  const [start, end] =
    preset === "custom" ? [customStart, customEnd] : dayRange(preset, today);
  const params = new URLSearchParams({ start, end, daily: String(daily) });
  if (!consolidated) params.set("branch_id", branch);
  if (specialist) params.set("specialist_id", specialist);
  if (method) params.set("payment_method", method);
  const path = "/tenant/finance/dashboard?" + params;
  const query = useQuery({
    queryKey: ["financial-dashboard", scope, path],
    enabled: Boolean(start && end && start <= end),
    queryFn: () => workspaceApi<{ items: Dashboard[] }>(scope, path),
  });
  const methods = useQuery({
    queryKey: ["dashboard-methods", scope, branch],
    enabled: me.permissions.includes("tenant.pos.view"),
    queryFn: () =>
      workspaceApi<{ code: string; name: string }[]>(
        scope,
        "/tenant/payment-methods?branch_id=" + branch,
      ),
  });
  const people = useQuery({
    queryKey: ["dashboard-people", scope, branch],
    enabled: me.permissions.includes("tenant.specialists.view"),
    queryFn: () =>
      workspaceApi<{ items: { id: string; name: string }[] }>(
        scope,
        "/tenant/specialists?size=100",
      ),
  });
  return (
    <section className="panel booking-form">
      <h2>Dashboard financiero</h2>
      <div className="booking-actions">
        <label>
          Período
          <select
            value={preset}
            onChange={(event) => setPreset(event.target.value)}
          >
            {Object.entries({
              today: "Hoy",
              yesterday: "Ayer",
              seven: "Últimos 7 días",
              thirty: "Últimos 30 días",
              month: "Mes actual",
              prior: "Mes anterior",
              year: "Año actual",
              custom: "Personalizado",
            }).map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        </label>
        {preset === "custom" && (
          <>
            <label>
              Inicio
              <input
                type="date"
                value={customStart}
                onChange={(event) => setStart(event.target.value)}
              />
            </label>
            <label>
              Fin
              <input
                type="date"
                value={customEnd}
                min={customStart}
                onChange={(event) => setEnd(event.target.value)}
              />
            </label>
          </>
        )}
        {people.data && (
          <label>
            Especialista
            <select
              value={specialist}
              onChange={(event) => setSpecialist(event.target.value)}
            >
              <option value="">Todos</option>
              {people.data.items.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {methods.data && (
          <label>
            Método de pago
            <select
              value={method}
              onChange={(event) => setMethod(event.target.value)}
            >
              <option value="">Todos</option>
              {methods.data.map((item) => (
                <option key={item.code} value={item.code}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {me.branches.length > 1 &&
          me.permissions.includes("tenant.financial_reports.consolidated") && (
            <label>
              <input
                type="checkbox"
                checked={consolidated}
                onChange={(event) => setConsolidated(event.target.checked)}
              />{" "}
              Todas las sucursales autorizadas
            </label>
          )}
        <label>
          <input
            type="checkbox"
            checked={daily}
            onChange={(event) => setDaily(event.target.checked)}
          />{" "}
          Resumen de la jornada
        </label>
      </div>
      <ExportLinks path={path} permissions={me.permissions} />
      {query.isFetching && <p role="status">Cargando indicadores…</p>}
      {query.error && <p role="alert">{message(query.error)}</p>}
      {query.data?.items.map((row) => (
        <section key={row.branch_id + row.currency} className="booking-form">
          <h3>
            {row.branch} · {row.currency}
          </h3>
          {row.series.length === 0 && (
            <p>Sin movimientos en el período seleccionado.</p>
          )}
          <Metrics
            totals={row.totals}
            currency={row.currency}
            previous={row.previous}
          />
          <Charts row={row} />
          {row.operations?.map((item, index) => (
            <p className="notice" key={`${item.reference}-${index}`}>
              {labels[item.kind] ?? item.kind} · {item.reference} ·{" "}
              {amount(item.amount_minor, row.currency)}
            </p>
          ))}
        </section>
      ))}
    </section>
  );
}

const buckets = {
  CURRENT: 0,
  DAYS_1_30: 0,
  DAYS_31_60: 0,
  DAYS_61_90: 0,
  OVER_90: 0,
  UNDATED: 0,
};

export function ReceivableAging({
  scope,
  branch,
  zone,
  permissions,
}: {
  scope: string;
  branch: string;
  zone: string;
  permissions: string[];
}) {
  const [cut, setCut] = useState(() => dateKey(zone));
  const [bucket, setBucket] = useState("");
  const [issued, setIssued] = useState("");
  const [due, setDue] = useState("");
  const params = new URLSearchParams({ cut, branch_id: branch });
  if (bucket) params.set("bucket", bucket);
  if (issued) params.set("issued_from", issued);
  if (due) params.set("due_until", due);
  const path = "/tenant/reports/receivable-aging?" + params;
  const query = useQuery({
    queryKey: ["aging", scope, path],
    enabled: Boolean(cut),
    queryFn: () =>
      workspaceApi<{
        totals: ({ currency: string } & Record<string, string | number>)[];
        items: {
          id: string;
          code: string;
          customer?: string;
          due_on?: string;
          currency: string;
          bucket: string;
          balance_minor: number;
        }[];
      }>(scope, path),
  });
  return (
    <section className="panel booking-form">
      <h2>Antigüedad de cuentas por cobrar</h2>
      <div className="booking-actions">
        <label>
          Fecha de corte
          <input
            type="date"
            value={cut}
            onChange={(event) => setCut(event.target.value)}
          />
        </label>
        <label>
          Emisión desde
          <input
            type="date"
            value={issued}
            onChange={(event) => setIssued(event.target.value)}
          />
        </label>
        <label>
          Vencimiento hasta
          <input
            type="date"
            value={due}
            onChange={(event) => setDue(event.target.value)}
          />
        </label>
        <label>
          Antigüedad
          <select
            value={bucket}
            onChange={(event) => setBucket(event.target.value)}
          >
            <option value="">Todas</option>
            {Object.keys(buckets).map((id) => (
              <option key={id} value={id}>
                {labels[id]}
              </option>
            ))}
          </select>
        </label>
      </div>
      <ExportLinks path={path} permissions={permissions} />
      {query.error && <p role="alert">{message(query.error)}</p>}
      {query.data?.totals.map(({ currency, ...values }) => (
        <Metrics
          key={currency}
          currency={currency}
          totals={Object.fromEntries(
            Object.entries(values).map(([key, value]) => [key, Number(value)]),
          )}
        />
      ))}
      {query.data?.items.length === 0 && (
        <p>Sin cuentas pendientes al corte.</p>
      )}
      {query.data?.items.map((item) => (
        <article className="notice" key={item.id}>
          <Link href={`/app/ventas?venta=${item.id}`}>{item.code}</Link> ·{" "}
          {item.customer || "Cliente sin identificar"}
          <p>
            {labels[item.bucket]} · {item.due_on || "Sin vencimiento"} ·{" "}
            {amount(item.balance_minor, item.currency)}
          </p>
        </article>
      ))}
    </section>
  );
}

export function CustomerStatement({
  scope,
  id,
  branch,
  zone,
  permissions,
}: {
  scope: string;
  id: string;
  branch: string;
  zone: string;
  permissions: string[];
}) {
  const [open, setOpen] = useState(false);
  const [end, setEnd] = useState(() => dateKey(zone));
  const [start, setStart] = useState(() => end.slice(0, 7) + "-01");
  const path =
    `/tenant/customers/${id}/statement?` +
    new URLSearchParams({ start, end, branch_id: branch });
  const query = useQuery({
    queryKey: ["customer-statement", scope, path],
    enabled: Boolean(open && start && end && start <= end),
    queryFn: () =>
      workspaceApi<{
        customer: string;
        totals: {
          currency: string;
          opening_minor: number;
          closing_minor: number;
        }[];
        items: {
          document_id: string;
          receipt_id?: string;
          sale_id: string;
          date: string;
          code: string;
          kind: string;
          reference: string;
          currency: string;
          amount_minor: number;
          balance_minor: number;
          due_on?: string;
        }[];
      }>(scope, path),
  });
  return (
    <details
      className="notice"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>Estado de cuenta interno</summary>
      <div className="booking-form">
        <div className="booking-actions">
          <label>
            Desde
            <input
              type="date"
              value={start}
              onChange={(event) => setStart(event.target.value)}
            />
          </label>
          <label>
            Hasta
            <input
              type="date"
              value={end}
              min={start}
              onChange={(event) => setEnd(event.target.value)}
            />
          </label>
        </div>
        {start && end && start <= end && (
          <ExportLinks path={path} permissions={permissions} print />
        )}
        {query.error && <p role="alert">{message(query.error)}</p>}
        {query.data && <strong>{query.data.customer}</strong>}
        {query.data?.totals.map(({ currency, ...totals }) => (
          <Metrics key={currency} totals={totals} currency={currency} />
        ))}
        {query.data?.items.length === 0 && (
          <p>Sin movimientos en el período.</p>
        )}
        {query.data?.items.map((item) => (
          <article className="notice" key={item.document_id}>
            {item.date} · {labels[item.kind]} ·{" "}
            <Link href={`/app/ventas?venta=${item.sale_id}`}>{item.code}</Link>
            <p>
              {item.reference} · {amount(item.amount_minor, item.currency)} ·
              Saldo {amount(item.balance_minor, item.currency)}
              {item.due_on && ` · Vence ${item.due_on}`}
            </p>
            {item.receipt_id &&
              permissions.includes("tenant.receipts.print") && (
                <a
                  href={`/api/v1/tenant/financial-receipts/${item.receipt_id}/pdf`}
                >
                  Descargar comprobante de abono
                </a>
              )}
          </article>
        ))}
      </div>
    </details>
  );
}
