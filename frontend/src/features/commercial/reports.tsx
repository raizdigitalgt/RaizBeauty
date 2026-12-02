"use client";

import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Empty, Skeleton } from "@/components/common";
import { Button } from "@/components/ui/button";
import { message } from "@/lib/api";
import {
  date,
  DownloadLink,
  label,
  money,
  string,
  useResource,
  type Data,
} from "./ui";
import type { Can } from "./subscriptions";

const reports = {
  revenue: "Ingresos",
  subscriptions: "Suscripciones",
  businesses: "Negocios",
  payments: "Pagos",
  support: "Soporte",
};
const asDate = (value: Date) => value.toISOString().slice(0, 10);

function range(preset: string) {
  const now = new Date();
  const start = new Date(now);
  if (preset === "7" || preset === "30")
    start.setDate(start.getDate() - Number(preset) + 1);
  if (preset === "month") start.setDate(1);
  if (preset === "previous") {
    const end = new Date(now.getFullYear(), now.getMonth(), 0);
    return {
      start: asDate(new Date(end.getFullYear(), end.getMonth(), 1)),
      end: asDate(end),
    };
  }
  if (preset === "year") start.setMonth(0, 1);
  return { start: asDate(start), end: asDate(now) };
}

function DateFilters({
  value,
  setValue,
}: {
  value: { start: string; end: string };
  setValue: (range: { start: string; end: string }) => void;
}) {
  const [preset, setPreset] = useState("month");
  return (
    <div className="toolbar commercial-filters">
      <label>
        Período
        <select
          value={preset}
          onChange={(event) => {
            setPreset(event.target.value);
            if (event.target.value !== "custom")
              setValue(range(event.target.value));
          }}
        >
          <option value="today">Hoy</option>
          <option value="7">Últimos 7 días</option>
          <option value="30">Últimos 30 días</option>
          <option value="month">Mes actual</option>
          <option value="previous">Mes anterior</option>
          <option value="year">Año actual</option>
          <option value="custom">Personalizado</option>
        </select>
      </label>
      {preset === "custom" && (
        <>
          <label>
            Desde
            <input
              type="date"
              value={value.start}
              onChange={(event) =>
                setValue({ ...value, start: event.target.value })
              }
            />
          </label>
          <label>
            Hasta
            <input
              type="date"
              value={value.end}
              onChange={(event) =>
                setValue({ ...value, end: event.target.value })
              }
            />
          </label>
        </>
      )}
    </div>
  );
}

type ReportData = {
  columns: string[];
  rows: (string | number | null)[][];
  total: number;
  size: number;
};
function ReportTable({
  name,
  period,
  can,
  demo,
}: {
  name: string;
  period: { start: string; end: string };
  can: Can;
  demo: boolean;
}) {
  const [page, setPage] = useState(1);
  const base = "/platform/reports/" + name;
  const filters = new URLSearchParams({ ...period, demo: String(demo) });
  const query = useResource<ReportData>(
    "platform",
    base + "?" + filters + "&page=" + page,
  );
  if (query.isPending) return <Skeleton />;
  if (query.isError)
    return (
      <p className="alert" role="alert">
        {message(query.error)}
      </p>
    );
  const result = query.data;
  return (
    <section className="panel padded">
      {can("reports.export") && (
        <div className="invitation-actions">
          {["csv", "xlsx", "pdf"].map((type) => (
            <DownloadLink
              key={type}
              path={base + "/export?" + filters + "&format=" + type}
            >
              {type.toUpperCase()}
            </DownloadLink>
          ))}
        </div>
      )}
      {result.rows.length ? (
        <div
          className="commercial-table"
          role="region"
          aria-label="Resultados"
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                {result.columns.map((column) => (
                  <th key={column} scope="col">
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {result.rows.map((row, index) => (
                <tr key={index}>
                  {row.map((value, column) => (
                    <td key={column}>{string(value) || "—"}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Empty title="Sin registros para el período" />
      )}
      <div className="pagination">
        <span>{result.total} registros</span>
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
      </div>
    </section>
  );
}

export function Reports({ can }: { can: Can }) {
  const [kind, setKind] = useState("revenue");
  const [period, setPeriod] = useState(() => range("month"));
  const [demo, setDemo] = useState(false);
  return (
    <>
      <div className="commercial-tabs">
        {Object.entries(reports).map(([key, name]) => (
          <Button
            key={key}
            aria-pressed={kind === key}
            variant={kind === key ? "default" : "outline"}
            onClick={() => setKind(key)}
          >
            {name}
          </Button>
        ))}
      </div>
      <DateFilters value={period} setValue={setPeriod} />
      <label className="check-row">
        <input
          type="checkbox"
          checked={demo}
          onChange={(event) => setDemo(event.target.checked)}
        />{" "}
        Ver solo datos de demostración
      </label>
      <ReportTable
        key={kind + period.start + period.end + String(demo)}
        name={kind}
        period={period}
        can={can}
        demo={demo}
      />
    </>
  );
}

type Dashboard = {
  states: Record<string, number>;
  plans: Record<string, number>;
  money: Record<
    string,
    {
      mrr_minor: number;
      arr_minor: number;
      collected_minor: number;
      balance_minor: number;
    }
  >;
  collected: Data[];
  businesses: Data[];
  changes: Data[];
  upcoming: Data[];
  upcoming_count: number;
  recurring: Data[];
  open_tickets: number;
  recent_payments: Data[];
  recent_tickets: Data[];
};

function Chart({
  title,
  rows,
  category,
  fields,
}: {
  title: string;
  rows: Data[];
  category: string;
  fields: string[];
}) {
  return (
    <section className="panel padded">
      <h2>{title}</h2>
      {rows.length ? (
        <div
          className="real-chart"
          role="img"
          aria-label={
            title +
            ". " +
            rows
              .map((row) =>
                [row[category], ...fields.map((field) => row[field])].join(" "),
              )
              .join(", ")
          }
        >
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={rows}>
              <CartesianGrid vertical={false} stroke="var(--border)" />
              <XAxis
                dataKey={category}
                tick={{ fill: "var(--muted)", fontSize: 12 }}
              />
              <YAxis tick={{ fill: "var(--muted)", fontSize: 12 }} />
              <Tooltip
                contentStyle={{
                  background: "var(--surface)",
                  borderColor: "var(--border)",
                }}
                cursor={{ fill: "var(--surface-alt)" }}
              />
              {fields.map((field, index) => (
                <Bar
                  dataKey={field}
                  key={field}
                  fill={index === 0 ? "var(--primary)" : "var(--info)"}
                  radius={[4, 4, 0, 0]}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <Empty title="Sin movimientos para graficar" />
      )}
    </section>
  );
}

export function CommercialOverview() {
  const [period, setPeriod] = useState(() => range("month"));
  const [demo, setDemo] = useState(false);
  const data = useResource<Dashboard>(
    "platform",
    "/platform/commercial-dashboard?" +
      new URLSearchParams({ ...period, demo: String(demo) }),
  );
  return (
    <>
      <div className="page-heading">
        <div>
          <h2>Resumen comercial</h2>
          <p>Contratos, cobros y vencimientos de la plataforma.</p>
        </div>
      </div>
      <DateFilters value={period} setValue={setPeriod} />
      <label className="check-row">
        <input
          type="checkbox"
          checked={demo}
          onChange={(event) => setDemo(event.target.checked)}
        />{" "}
        Ver solo datos de demostración
      </label>
      {data.isPending ? (
        <Skeleton />
      ) : data.isError ? (
        <p className="alert" role="alert">
          {message(data.error)}
        </p>
      ) : (
        <>
          <div className="metrics-grid">
            {[
              ["TRIALING", "Negocios en prueba"],
              ["ACTIVE", "Suscripciones activas"],
              ["PAST_DUE", "Suscripciones vencidas"],
              ["CANCELLED", "Suscripciones canceladas"],
            ].map(([code, title]) => (
              <article className="panel metric" key={code}>
                <span className="metric-label">{title}</span>
                <strong>
                  {(data.data.states[code] ?? 0) +
                    (code === "PAST_DUE" ? (data.data.states.EXPIRED ?? 0) : 0)}
                </strong>
              </article>
            ))}
            <article className="panel metric">
              <span className="metric-label">Próximos vencimientos</span>
              <strong>{data.data.upcoming_count}</strong>
            </article>
            <article className="panel metric">
              <span className="metric-label">Tickets abiertos</span>
              <strong>{data.data.open_tickets}</strong>
            </article>
          </div>
          {Object.entries(data.data.money).map(([currency, value]) => (
            <div className="metrics-grid" key={currency}>
              {[
                ["MRR", value.mrr_minor],
                ["ARR", value.arr_minor],
                ["Cobrado en el período", value.collected_minor],
                ["Saldo por cobrar", value.balance_minor],
              ].map(([title, amount]) => (
                <article className="panel metric" key={title}>
                  <span className="metric-label">{title}</span>
                  <strong>{money(amount, currency)}</strong>
                </article>
              ))}
            </div>
          ))}
          <div className="dashboard-grid">
            <Chart
              title="Cobros netos por mes y moneda"
              category="month"
              fields={["Cobrado"]}
              rows={data.data.collected.map((row) => ({
                month: row.month + " " + row.currency,
                Cobrado: Number(row.amount_minor) / 100,
              }))}
            />
            <Chart
              title="Distribución por plan"
              category="plan"
              fields={["Negocios"]}
              rows={Object.entries(data.data.plans).map(([plan, count]) => ({
                plan,
                Negocios: count,
              }))}
            />
            <Chart
              title="Evolución del ingreso recurrente"
              category="month"
              fields={["MRR"]}
              rows={data.data.recurring.map((row) => ({
                month: row.month + " " + row.currency,
                MRR: Number(row.mrr_minor) / 100,
              }))}
            />
            <Chart
              title="Distribución por estado comercial"
              category="state"
              fields={["Suscripciones"]}
              rows={Object.entries(data.data.states).map(([state, value]) => ({
                state: label(state),
                Suscripciones: value,
              }))}
            />
            <Chart
              title="Altas de negocios"
              category="month"
              fields={["Altas"]}
              rows={data.data.businesses.map((item) => ({
                ...item,
                Altas: item.count,
              }))}
            />
            <Chart
              title="Renovaciones y cancelaciones"
              category="month"
              fields={["Renovaciones", "Cancelaciones"]}
              rows={data.data.changes.map((item) => ({
                ...item,
                Renovaciones: item.renewals,
                Cancelaciones: item.cancellations,
              }))}
            />
            <section className="panel padded">
              <h2>Próximos vencimientos</h2>
              <ul className="activity-list">
                {data.data.upcoming.map((row) => (
                  <li key={string(row.id)}>
                    <div>
                      <strong>{string(row.business)}</strong>
                      <small>
                        {string(row.plan)} · {date(row.ends_at)}
                      </small>
                    </div>
                  </li>
                ))}
              </ul>
              {data.data.upcoming.length === 0 && (
                <Empty title="Sin vencimientos próximos" />
              )}
            </section>
            <section className="panel padded">
              <h2>Últimos pagos</h2>
              <ul className="activity-list">
                {data.data.recent_payments.map((row) => (
                  <li key={string(row.id)}>
                    <div>
                      <strong>{string(row.reference)}</strong>
                      <small>{date(row.paid_at)}</small>
                    </div>
                    {money(row.amount_minor, string(row.currency))}
                  </li>
                ))}
              </ul>
              {data.data.recent_payments.length === 0 && (
                <Empty title="Sin pagos confirmados en el período" />
              )}
            </section>
            <section className="panel padded">
              <h2>Tickets recientes</h2>
              <ul className="activity-list">
                {data.data.recent_tickets.map((row) => (
                  <li key={string(row.id)}>
                    <strong>{string(row.subject)}</strong>
                    <span>{label(row.state)}</span>
                  </li>
                ))}
              </ul>
              {data.data.recent_tickets.length === 0 && (
                <Empty title="Sin tickets abiertos" />
              )}
            </section>
          </div>
        </>
      )}
    </>
  );
}
