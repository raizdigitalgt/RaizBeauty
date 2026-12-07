"use client";

import Link from "next/link";
import { Button } from "@/components/ui/button";
import { date, useResource } from "@/features/commercial/ui";
import type { Me } from "@/lib/api";

type Dashboard = {
  customers: number;
  new_customers: number;
  specialists: number;
  active_specialists: number;
  scheduled: {
    id: string;
    name: string;
    branch: string;
    shifts: { start: string; end: string }[];
  }[];
  recent_customers: { id: string; name: string }[];
  services: number;
  categories: number;
  resources: number;
  branches: number;
  storage: number | null;
};

export function OperationalDashboard({ scope, me }: { scope: string; me: Me }) {
  const data = useResource<Dashboard>(scope, "/tenant/operations/dashboard");
  const row = data.data;
  if (!row) return null;
  const can = (permission: string) =>
    me.permissions.includes("tenant." + permission);
  const counts = [
    ["Clientes", row.customers, "customers.view"],
    ["Clientes del mes", row.new_customers, "customers.view"],
    ["Especialistas", row.specialists, "specialists.view"],
    ["Especialistas activos", row.active_specialists, "specialists.view"],
    [
      "Especialistas programados",
      new Set(row.scheduled.map((item) => item.id)).size,
      "specialists.view",
    ],
    ["Servicios disponibles", row.services, "services.view"],
    ["Categorías", row.categories, "services.view"],
    ["Estaciones", row.resources, "resources.view"],
    ["Sucursales activas", row.branches, "branches.view"],
    [
      "Almacenamiento usado (MB)",
      row.storage === null ? null : (row.storage / 1024 ** 2).toFixed(2),
      "subscription.view",
    ],
  ] as const;
  const quick = [
    ["Nuevo cliente", "clientes", "customers.create"],
    ["Nuevo servicio", "servicios", "services.create"],
    ["Nuevo especialista", "especialistas", "specialists.manage"],
    ["Horarios laborales", "horarios", "schedules.manage"],
    ["Nueva estación", "recursos", "resources.manage"],
    ["Configurar sucursal", "operativa", "branch_hours.manage"],
  ];
  return (
    <>
      <section className="panel padded commercial-stack">
        <h2>Operación del salón</h2>
        <div className="commercial-tabs">
          {quick
            .filter((entry) => can(entry[2]))
            .map(([label, route]) => (
              <Button variant="outline" asChild key={route}>
                <Link href={"/app/" + route}>{label}</Link>
              </Button>
            ))}
        </div>
        <dl className="details-grid">
          {counts
            .filter((item) => can(item[2]) && item[1] !== null)
            .map(([name, value]) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd>{value}</dd>
              </div>
            ))}
        </dl>
      </section>
      <div className="summary-grid">
        {can("customers.view") && (
          <section className="panel padded">
            <h2>Clientes recientes</h2>
            {row.recent_customers.length ? (
              <ul>
                {row.recent_customers.map((item) => (
                  <li key={item.id}>{item.name}</li>
                ))}
              </ul>
            ) : (
              <p className="muted">Sin clientes registrados.</p>
            )}
          </section>
        )}
        {can("specialists.view") && (
          <section className="panel padded">
            <h2>Horarios de hoy</h2>
            {row.scheduled.length ? (
              <ul>
                {row.scheduled.map((item) => (
                  <li key={item.id + item.branch}>
                    {item.name} · {item.branch}
                    {item.shifts.map((shift) => (
                      <small key={shift.start}>
                        {" "}
                        {date(shift.start)}–{date(shift.end)}
                      </small>
                    ))}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">Sin horarios para hoy.</p>
            )}
          </section>
        )}
      </div>
    </>
  );
}
