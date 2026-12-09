"use client";

import {
  Configurator,
  type CatalogConfig,
  type PackageConfig,
  type PackageSelection,
  type Selection,
  type ServiceConfig,
} from "./configurator";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { CreditCard, Plus, Search, ShoppingBag } from "lucide-react";
import Link from "next/link";
import { toast } from "sonner";
import { FinanceDashboard, ReceivableAging } from "@/features/pos/insights";
import { SaleInventory } from "@/features/inventory/sale";
import { InventoryReports } from "@/features/inventory/reports";
import {
  ApprovalQueue,
  CashHistory,
  Reconciliation,
  SpecialistStatement,
  approvalRequest,
  type Approval,
} from "@/features/pos/controls";
import { encodedFile } from "@/features/commercial/ui";
import { message, workspaceApi, type Me } from "@/lib/api";
import {
  addDays,
  amount,
  dateKey,
  request,
  SearchOptions,
  zoned,
  type Option,
} from "@/features/appointments/shared";

type Item = {
  id: string;
  name: string;
  kind: "PRODUCT" | "SERVICE";
  price_minor: number;
};
type CartLine = {
  item: Item;
  quantity: number;
  selection?: Selection;
  key?: string;
};
type Discount = { kind: string; amount: number; reason: string };
type Sale = {
  id: string;
  branch_id: string;
  code: string;
  customer: string;
  customer_id?: string;
  status: string;
  total_minor: number;
  balance_minor: number;
  paid_minor: number;
  deposit_minor: number;
  currency: string;
  version: number;
  due_on?: string;
  discount_minor: number;
  refunded_minor: number;
  refunds?: {
    id: string;
    amount_minor: number;
    method: string;
    has_attachment: boolean;
    funds?: { kind: string; id: string; amount_minor: number }[];
  }[];
  finalized_at?: string;
  notes: string;
  global_discount?: Discount;
  appointment_id?: string;
  tip_minor: number;
  lines: {
    id: string;
    name: string;
    quantity: number;
    total_minor: number;
    unit_minor: number;
    discount_minor: number;
    step_id?: string;
    service_id?: string;
    product_id?: string;
    specialist_id?: string;
    variant_code?: string;
    variant_name?: string;
    package_id?: string;
    package_name?: string;
    package_group?: string;
    notes?: string;
    price_approval_id?: string;
    addons?: { id: string; quantity: number; name?: string }[];
    base_discount?: Discount;
  }[];
  payments: {
    id: string;
    method: string;
    amount_minor: number;
    status: string;
    change_minor: number;
    reference?: string;
    has_attachment?: boolean;
  }[];
  available_deposits?: {
    id: string;
    amount_minor: number;
    recognized: boolean;
    recognition_id?: string;
    method?: string;
  }[];
  deposit_applications?: {
    id: string;
    deposit_id: string;
    amount_minor: number;
  }[];
};
type Method = {
  code: string;
  name: string;
  kind: string;
  requires_reference?: boolean;
  requires_attachment?: boolean;
};
type TenderDraft = {
  method: string;
  amount: string;
  delivered: string;
  reference: string;
  proof?: File;
};
type Cash = {
  id: string;
  name: string;
  expected_minor: number;
  register_id: string;
  currency: string;
};
const names: Record<string, string> = {
  OPEN: "Abierta",
  ON_HOLD: "Suspendida",
  PAID: "Pagada",
  PARTIALLY_PAID: "Pago parcial",
  CREDIT: "Crédito",
  VOIDED: "Anulada",
  REFUNDED: "Devuelta",
  PARTIALLY_REFUNDED: "Devolución parcial",
};

export function CustomerSales({ scope, id }: { scope: string; id: string }) {
  const [page, setPage] = useState(1);
  const rows = useQuery({
    queryKey: ["customer-sales", scope, id, page],
    queryFn: () =>
      workspaceApi<{ items: Sale[]; has_more: boolean }>(
        scope,
        "/tenant/customers/" + id + "/sales?page=" + page,
      ),
  });
  return (
    <section className="booking-form">
      {rows.isPending && <p role="status">Cargando compras…</p>}
      {rows.data?.items.length === 0 && <p>Sin ventas registradas.</p>}
      {rows.data?.items.map((row) => (
        <article className="notice" key={row.id}>
          <Link href={"/app/ventas?venta=" + row.id}>{row.code}</Link> ·{" "}
          {names[row.status]} · {amount(row.total_minor, row.currency)}
          <p>
            Anticipos {amount(row.deposit_minor, row.currency)} · Pagado{" "}
            {amount(row.paid_minor, row.currency)} · Saldo{" "}
            {amount(row.balance_minor, row.currency)}
          </p>
        </article>
      ))}
      {page > 1 && (
        <button type="button" onClick={() => setPage(page - 1)}>
          Anterior
        </button>
      )}
      {rows.data?.has_more && (
        <button type="button" onClick={() => setPage(page + 1)}>
          Siguiente
        </button>
      )}
      {rows.error && <p role="alert">{message(rows.error)}</p>}
    </section>
  );
}

export function AppointmentAccount({
  scope,
  id,
  canCreate,
}: {
  scope: string;
  id: string;
  canCreate: boolean;
}) {
  const row = useQuery({
    queryKey: ["appointment-account", scope, id],
    queryFn: () =>
      workspaceApi<Sale | null>(scope, "/tenant/pos/appointment-account/" + id),
  });
  return (
    <section className="notice">
      <h3>Cobro</h3>
      {row.data && (
        <p>
          {names[row.data.status]} · Servicios{" "}
          {amount(row.data.total_minor, row.data.currency)}
          {" · "}Saldo {amount(row.data.balance_minor, row.data.currency)}
        </p>
      )}
      {row.data ? (
        <Link href={"/app/pos?venta=" + row.data.id}>Abrir cuenta</Link>
      ) : (
        canCreate && <Link href={"/app/pos?cita=" + id}>Enviar a caja</Link>
      )}
    </section>
  );
}

function cents(value: string) {
  if (!/^\d{1,6}([.,]\d{1,2})?$/.test(value)) return undefined;
  const [whole, fraction = ""] = value.split(/[.,]/);
  return Number(whole + fraction.padEnd(2, "0"));
}

function write(method: string, body: unknown, key?: string) {
  return request(method, body, key ? { "Idempotency-Key": key } : undefined);
}

export function FinancialWorkspace({
  scope,
  me,
  route,
}: {
  scope: string;
  me: Me;
  route: string;
}) {
  const [branch, setBranch] = useState(
    me.branch_id ?? me.branches[0]?.id ?? "",
  );
  const params = useSearchParams();
  const branchData = me.branches.find((item) => item.id === branch);
  return (
    <section className="booking-form">
      <header className="booking-actions booking-heading">
        <h1>
          {
            {
              pos: "Punto de venta",
              "cuentas-pendientes": "Cuentas pendientes",
              ventas: "Historial de ventas",
              caja: "Caja",
              productos: "Productos comerciales",
              finanzas: "Finanzas",
              "cuentas-por-cobrar": "Cuentas por cobrar",
              "comisiones-pos": "Comisiones",
              "mis-comisiones": "Mis comisiones",
              propinas: "Propinas",
              "configuracion-pos": "Configuración financiera",
              autorizaciones: "Autorizaciones",
            }[route]
          }
        </h1>
        <label>
          Sucursal
          <select
            value={branch}
            onChange={(event) => setBranch(event.target.value)}
          >
            {me.branches.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
      </header>
      {branch && (
        <div key={branch + route}>
          {[
            "pos",
            "ventas",
            "cuentas-pendientes",
            "cuentas-por-cobrar",
          ].includes(route) && (
            <Sales
              scope={scope}
              branch={branch}
              me={me}
              route={route}
              initial={params.get("venta") ?? ""}
              appointment={params.get("cita") ?? ""}
            />
          )}
          {route === "caja" && (
            <div className="booking-form">
              <CashDesk scope={scope} branch={branch} me={me} />
              {me.permissions.includes("tenant.cash_register.audit") && (
                <CashHistory
                  scope={scope}
                  branch={branch}
                  permissions={me.permissions}
                />
              )}
            </div>
          )}
          {route === "productos" && <Products scope={scope} branch={branch} />}
          {["comisiones-pos", "mis-comisiones", "propinas"].includes(route) && (
            <Earnings
              scope={scope}
              branch={branch}
              route={route}
              zone={branchData?.timezone ?? "America/Guatemala"}
            />
          )}
          {route === "finanzas" && (
            <div className="booking-form">
              {me.permissions.includes("tenant.inventory.reports") &&
                me.permissions.includes("tenant.finance.view") && (
                  <InventoryReports
                    scope={scope}
                    me={me}
                    warehouses={[]}
                    items={[]}
                    finance
                  />
                )}
              {me.permissions.includes("tenant.financial_reports.view") && (
                <FinanceDashboard
                  scope={scope}
                  branch={branch}
                  zone={branchData?.timezone ?? "America/Guatemala"}
                  me={me}
                />
              )}
              {me.permissions.includes("tenant.finance.view") && (
                <Finance
                  scope={scope}
                  branch={branch}
                  zone={branchData?.timezone ?? "America/Guatemala"}
                  me={me}
                />
              )}
              {me.permissions.some((permission) =>
                [
                  "tenant.sales.payments.confirm",
                  "tenant.sales.deposits.reconcile",
                ].includes(permission),
              ) && <Reconciliation scope={scope} branch={branch} me={me} />}
            </div>
          )}
          {route === "cuentas-por-cobrar" && (
            <ReceivableAging
              scope={scope}
              branch={branch}
              zone={branchData?.timezone ?? "America/Guatemala"}
              permissions={me.permissions}
            />
          )}
          {route === "configuracion-pos" && (
            <Settings scope={scope} branch={branch} />
          )}
          {route === "autorizaciones" && (
            <ApprovalQueue scope={scope} branch={branch} me={me} />
          )}
        </div>
      )}
    </section>
  );
}

function Sales({
  scope,
  branch,
  me,
  route,
  initial,
  appointment,
}: {
  scope: string;
  branch: string;
  me: Me;
  route: string;
  initial: string;
  appointment: string;
}) {
  const cache = useQueryClient();
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [items, setItems] = useState<CartLine[]>([]);
  const [packages, setPackages] = useState<
    { title: string; unit: number; value: PackageSelection }[]
  >([]);
  const [configure, setConfigure] = useState<{
    service?: ServiceConfig;
    pack?: PackageConfig;
    line?: CartLine;
  }>();
  const [customer, setCustomer] = useState<Option | null>(null);
  const [selected, setSelected] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saveKey, setSaveKey] = useState(() => crypto.randomUUID());
  const active = route === "pos";
  const configuration = useQuery({
    queryKey: ["pos-configuration", scope, branch],
    enabled: active,
    queryFn: () =>
      workspaceApi<CatalogConfig>(
        scope,
        "/tenant/pos/configuration?branch_id=" + branch,
      ),
  });
  const path =
    route === "cuentas-pendientes"
      ? "/tenant/pos/pending-accounts"
      : route === "cuentas-por-cobrar"
        ? "/tenant/receivables"
        : "/tenant/sales";
  const catalog = useQuery({
    queryKey: ["pos-catalog", scope, branch, page, query],
    enabled: active,
    queryFn: () =>
      workspaceApi<{ items: Item[]; currency: string; has_more: boolean }>(
        scope,
        "/tenant/pos/catalog?" +
          new URLSearchParams({
            branch_id: branch,
            q: query,
            page: String(page),
          }),
      ),
  });
  const history = useQuery({
    queryKey: ["sales", scope, branch, path, query, page],
    queryFn: () =>
      workspaceApi<{ items: Sale[]; has_more: boolean }>(
        scope,
        path +
          "?" +
          new URLSearchParams({
            branch_id: branch,
            q: active ? "" : query,
            page: String(active ? 1 : page),
          }),
      ),
  });
  async function save() {
    setBusy(true);
    setError("");
    try {
      const row = await workspaceApi<Sale>(
        scope,
        "/tenant/sales",
        write(
          "POST",
          {
            branch_id: branch,
            customer_id: customer?.id,
            lines: items.map(({ item, quantity, selection }) => ({
              ...selection,
              [item.kind === "PRODUCT" ? "product_id" : "service_id"]: item.id,
              quantity,
            })),
            packages: packages.map((item) => item.value),
          },
          saveKey,
        ),
      );
      setSelected(row.id);
      setItems([]);
      setPackages([]);
      setSaveKey(crypto.randomUUID());
      void cache.invalidateQueries({ queryKey: ["sales", scope] });
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className={active ? "pos-grid" : "booking-form"}>
      <section className="panel booking-form">
        <label className="booking-actions">
          <Search size={18} /> Buscar{" "}
          {active ? "servicios y productos" : "cuentas"}
          <input
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setPage(1);
            }}
          />
        </label>
        {(catalog.error || history.error) && (
          <p role="alert">{message(catalog.error || history.error)}</p>
        )}
        {active && (
          <div className="pos-tile-grid">
            {catalog.data?.items.map((item) => (
              <button
                className="booking-event"
                type="button"
                key={item.id}
                onClick={() => {
                  const service = configuration.data?.services.find(
                    (entry) => entry.id === item.id,
                  );
                  if (
                    service &&
                    (service.variants.length > 1 || service.addons.length)
                  ) {
                    setConfigure({ service });
                    return;
                  }
                  const exists = items.find(
                    (line) => line.item.id === item.id && !line.selection,
                  );
                  setItems(
                    exists
                      ? items.map((line) =>
                          line === exists
                            ? {
                                ...line,
                                quantity: Math.min(100, line.quantity + 1),
                              }
                            : line,
                        )
                      : [...items, { item, quantity: 1 }],
                  );
                  setSaveKey(crypto.randomUUID());
                }}
              >
                <small>
                  {item.kind === "SERVICE" ? "Servicio" : "Producto"}
                </small>
                <strong>{item.name}</strong>
                <span>{amount(item.price_minor, catalog.data?.currency)}</span>
              </button>
            ))}
            {configuration.data?.packages
              .filter((item) =>
                item.name.toLowerCase().includes(query.toLowerCase()),
              )
              .map((pack) => (
                <button
                  className="booking-event"
                  type="button"
                  key={pack.id}
                  onClick={() => setConfigure({ pack })}
                >
                  <small>Paquete</small>
                  <strong>{pack.name}</strong>
                  <span>
                    {amount(pack.price_minor, configuration.data?.currency)}
                  </span>
                </button>
              ))}
          </div>
        )}
        {!active && (
          <ul className="booking-list">
            {history.data?.items.map((row) => (
              <li key={row.id}>
                <button
                  type="button"
                  className="booking-event"
                  onClick={() => setSelected(row.id)}
                >
                  <strong>
                    {row.code} · {row.customer}
                  </strong>
                  <span>
                    {names[row.status]} ·{" "}
                    {amount(row.balance_minor, row.currency)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
        <div className="booking-actions">
          {page > 1 && (
            <button type="button" onClick={() => setPage(page - 1)}>
              Anterior
            </button>
          )}
          {(active ? catalog.data : history.data)?.has_more && (
            <button type="button" onClick={() => setPage(page + 1)}>
              Siguiente
            </button>
          )}
        </div>
      </section>
      <div className="booking-form">
        {active && appointment && !selected && (
          <button
            type="button"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              setError("");
              try {
                const row = await workspaceApi<Sale>(
                  scope,
                  "/tenant/sales/from-appointment/" + appointment,
                  write("POST", undefined),
                );
                setSelected(row.id);
              } catch (failure) {
                setError(message(failure));
              } finally {
                setBusy(false);
              }
            }}
          >
            Abrir cuenta de la cita
          </button>
        )}
        {active && (
          <section className="panel booking-form">
            <h2 className="booking-actions">
              <ShoppingBag size={20} /> Carrito
            </h2>
            {me.permissions.includes("tenant.calendar.view_all") && (
              <SearchOptions
                scope={scope}
                branch={branch}
                kind="customers"
                label="Cliente"
                value={customer}
                onChange={(value) => {
                  setCustomer(value);
                  setSaveKey(crypto.randomUUID());
                }}
              />
            )}
            {!items.length && !packages.length && (
              <p className="muted">Selecciona un servicio o producto.</p>
            )}
            {items.map((line) => (
              <div className="booking-actions" key={line.key ?? line.item.id}>
                <strong>{line.item.name}</strong>
                {line.selection?.variant_code && (
                  <span>{line.selection.variant_code}</span>
                )}
                {configuration.data?.services.some(
                  (item) => item.id === line.item.id,
                ) && (
                  <button
                    type="button"
                    onClick={() =>
                      setConfigure({
                        service: configuration.data?.services.find(
                          (item) => item.id === line.item.id,
                        ),
                        line,
                      })
                    }
                  >
                    Editar concepto
                  </button>
                )}
                <label>
                  Cantidad
                  <input
                    type="number"
                    min={1}
                    max={100}
                    value={line.quantity}
                    onChange={(event) => {
                      const quantity = Math.max(
                        1,
                        Math.min(100, Number(event.target.value)),
                      );
                      setItems(
                        items.map((item) =>
                          item === line ? { ...item, quantity } : item,
                        ),
                      );
                      setSaveKey(crypto.randomUUID());
                    }}
                  />
                </label>
                <button
                  type="button"
                  onClick={() => {
                    setItems(items.filter((item) => item !== line));
                    setSaveKey(crypto.randomUUID());
                  }}
                >
                  Quitar
                </button>
              </div>
            ))}
            {packages.map((item, index) => (
              <div className="booking-actions" key={index}>
                <strong>{item.title}</strong>
                <span>{amount(item.unit, configuration.data?.currency)}</span>
                <button
                  type="button"
                  onClick={() => {
                    setPackages(
                      packages.filter((_, position) => position !== index),
                    );
                    setSaveKey(crypto.randomUUID());
                  }}
                >
                  Quitar paquete
                </button>
              </div>
            ))}
            <p>
              Estimado{" "}
              {amount(
                items.reduce(
                  (total, line) =>
                    total + line.quantity * line.item.price_minor,
                  packages.reduce((total, item) => total + item.unit, 0),
                ),
                catalog.data?.currency,
              )}
            </p>
            <button
              type="button"
              className="button primary"
              disabled={busy || (!items.length && !packages.length)}
              onClick={save}
            >
              <Plus size={18} /> Crear cuenta
            </button>
            {error && <p role="alert">{error}</p>}
            <Link href="/app/cuentas-pendientes">Cuentas pendientes</Link>
          </section>
        )}
        {configure && configuration.data && (
          <Configurator
            scope={scope}
            branch={branch}
            catalog={configuration.data}
            service={configure.service}
            pack={configure.pack}
            initial={configure.line?.selection}
            close={() => setConfigure(undefined)}
            save={(selections, unit) => {
              if (configure.pack)
                setPackages([
                  ...packages,
                  {
                    title: configure.pack.name,
                    unit,
                    value: { package_id: configure.pack.id, selections },
                  },
                ]);
              if (configure.service) {
                const line: CartLine = {
                  item: {
                    id: configure.service.id,
                    name: configure.service.name,
                    kind: "SERVICE",
                    price_minor: unit,
                  },
                  quantity: configure.line?.quantity ?? 1,
                  selection: selections[0],
                  key: configure.line?.key ?? crypto.randomUUID(),
                };
                setItems(
                  configure.line
                    ? items.map((item) =>
                        item === configure.line ? line : item,
                      )
                    : [...items, line],
                );
              }
              setSaveKey(crypto.randomUUID());
              setConfigure(undefined);
            }}
          />
        )}
        {selected && (
          <SaleDetail
            key={selected}
            scope={scope}
            branch={branch}
            id={selected}
            me={me}
            changed={() =>
              void cache.invalidateQueries({ queryKey: ["sales", scope] })
            }
          />
        )}
      </div>
    </div>
  );
}

type EditLine = Omit<Selection, "service_id"> & {
  line_id?: string;
  service_id?: string;
  product_id?: string;
  quantity: number;
  discount?: Discount;
};

function editableSelection(line: Sale["lines"][number]): EditLine {
  return {
    service_id: line.service_id ?? undefined,
    product_id: line.product_id ?? undefined,
    variant_code: line.variant_code ?? undefined,
    specialist_id: line.specialist_id ?? undefined,
    addons: line.addons?.map(({ id, quantity }) => ({ id, quantity })) ?? [],
    notes: line.notes ?? "",
    quantity: line.quantity,
    discount: line.base_discount ?? undefined,
  };
}

function EditSale({
  row,
  scope,
  branch,
  changed,
}: {
  row: Sale;
  scope: string;
  branch: string;
  changed: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<
    { key: string; name: string; value: EditLine }[]
  >(() =>
    row.lines
      .filter((line) => !line.step_id && !line.package_id)
      .map((line) => ({
        key: line.id,
        name: line.name,
        value: { ...editableSelection(line), line_id: line.id },
      })),
  );
  const [packages, setPackages] = useState(() => {
    const groups = new Map<string, PackageSelection>();
    for (const line of row.lines)
      if (
        !line.step_id &&
        line.package_id &&
        line.package_group &&
        line.service_id
      ) {
        const group = groups.get(line.package_group) ?? {
          package_id: line.package_id,
          selections: [],
        };
        group.selections.push({
          ...editableSelection(line),
          service_id: line.service_id,
        });
        groups.set(line.package_group, group);
      }
    return Array.from(groups.values());
  });
  const [packageIndex, setPackageIndex] = useState<number>();
  const [notes, setNotes] = useState(row.notes);
  const [choice, setChoice] = useState("");
  const [target, setTarget] = useState<string>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [editApproval, setEditApproval] = useState<string>();
  const catalog = useQuery({
    queryKey: ["pos-configuration", scope, branch],
    enabled: open,
    queryFn: () =>
      workspaceApi<CatalogConfig>(
        scope,
        "/tenant/pos/configuration?branch_id=" + branch,
      ),
  });
  const products = useQuery({
    queryKey: ["edit-sale-products", scope, branch],
    enabled: open,
    queryFn: () =>
      workspaceApi<{ items: Item[] }>(
        scope,
        "/tenant/pos/catalog?branch_id=" + branch,
      ),
  });
  const approvals = useQuery({
    queryKey: ["edit-sale-approval", scope, row.id, editApproval],
    enabled: Boolean(editApproval),
    refetchInterval: 3000,
    queryFn: () =>
      workspaceApi<Approval[]>(
        scope,
        "/tenant/financial-approvals?sale_id=" + row.id,
      ),
  });
  const approved = approvals.data?.some(
    (item) => item.id === editApproval && item.status === "APPROVED",
  );
  const current = draft.find((line) => line.key === target);
  const configured = catalog.data?.services.find(
    (service) => service.id === (current?.value.service_id ?? target),
  );
  const pack =
    packageIndex === undefined
      ? undefined
      : catalog.data?.packages.find(
          (item) => item.id === packages[packageIndex]?.package_id,
        );
  const allowed =
    ["OPEN", "PARTIALLY_PAID", "CREDIT"].includes(row.status) &&
    !row.lines.some((line) => line.price_approval_id);
  if (!allowed)
    return (
      <p className="muted">
        La composición está bloqueada por el estado financiero o un precio
        extraordinario aplicado.
      </p>
    );
  const payload = {
    version: row.version,
    customer_id: row.customer_id,
    notes,
    discount: row.global_discount,
    lines: draft.map((line) => line.value),
    packages,
  };
  async function save(review: boolean) {
    setBusy(true);
    setError("");
    try {
      if (review) {
        const approval = await approvalRequest(
          scope,
          row.id,
          "DISCOUNT",
          payload,
        );
        setEditApproval(approval.id);
        toast.success("Cotización enviada a revisión");
      } else {
        await workspaceApi(
          scope,
          "/tenant/sales/" + row.id,
          write("PATCH", {
            ...payload,
            approval_id: approved ? editApproval : undefined,
          }),
        );
        await changed();
        toast.success("Conceptos actualizados");
      }
    } catch (failure) {
      const errorText = message(failure);
      if (errorText.includes("La operación cambió")) {
        await changed();
        toast.error(
          "Otra sesión modificó la cuenta. Se cargaron los datos actuales.",
        );
      } else setError(errorText);
    } finally {
      setBusy(false);
    }
  }
  return (
    <details
      className="notice booking-form"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>Editar conceptos de la cuenta</summary>
      {row.lines.some((line) => line.step_id) && (
        <p>Los servicios históricos de la cita se conservan.</p>
      )}
      {draft.map((line) => (
        <div className="booking-actions" key={line.key}>
          <strong>
            {line.name} {line.value.variant_code}
          </strong>
          <label>
            Cantidad de {line.name}
            <input
              type="number"
              min={1}
              max={100}
              value={line.value.quantity}
              onChange={(event) =>
                setDraft(
                  draft.map((item) =>
                    item.key === line.key
                      ? {
                          ...item,
                          value: {
                            ...item.value,
                            quantity: Math.max(
                              1,
                              Math.min(100, Number(event.target.value)),
                            ),
                          },
                        }
                      : item,
                  ),
                )
              }
            />
          </label>
          {line.value.service_id && (
            <button type="button" onClick={() => setTarget(line.key)}>
              Editar variante y complementos
            </button>
          )}
          <button
            type="button"
            onClick={() =>
              setDraft(draft.filter((item) => item.key !== line.key))
            }
          >
            Quitar {line.name}
          </button>
        </div>
      ))}
      {packages.map((item, index) => (
        <div className="booking-actions" key={index}>
          <strong>
            {catalog.data?.packages.find(
              (entry) => entry.id === item.package_id,
            )?.name ?? "Paquete"}
          </strong>
          <button type="button" onClick={() => setPackageIndex(index)}>
            Editar paquete
          </button>
          <button
            type="button"
            onClick={() =>
              setPackages(packages.filter((_, position) => position !== index))
            }
          >
            Quitar paquete
          </button>
        </div>
      ))}
      <label>
        Añadir concepto
        <select
          value={choice}
          onChange={(event) => setChoice(event.target.value)}
        >
          <option value="">Seleccionar</option>
          {catalog.data?.services.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
          {catalog.data?.packages.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name} (paquete)
            </option>
          ))}
          {products.data?.items
            .filter((item) => item.kind === "PRODUCT")
            .map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
        </select>
      </label>
      <button
        type="button"
        disabled={!choice}
        onClick={() => {
          const product = products.data?.items.find(
            (item) => item.id === choice && item.kind === "PRODUCT",
          );
          const pack = catalog.data?.packages.find(
            (item) => item.id === choice,
          );
          if (product)
            setDraft([
              ...draft,
              {
                key: crypto.randomUUID(),
                name: product.name,
                value: { product_id: product.id, quantity: 1 },
              },
            ]);
          else if (pack) {
            setPackageIndex(packages.length);
            setPackages([...packages, { package_id: pack.id, selections: [] }]);
          } else setTarget(choice);
          setChoice("");
        }}
      >
        Añadir a la cuenta
      </button>
      <label>
        Observaciones de la cuenta
        <textarea
          value={notes}
          maxLength={1000}
          onChange={(event) => setNotes(event.target.value)}
        />
      </label>
      <div className="booking-actions">
        <button type="button" disabled={busy} onClick={() => void save(false)}>
          Guardar edición de la cuenta
        </button>
        {row.discount_minor > 0 && (
          <button type="button" disabled={busy} onClick={() => void save(true)}>
            Solicitar autorización de recálculo
          </button>
        )}
        {editApproval && (
          <span role="status">
            {approved ? "Recálculo aprobado" : "Recálculo en revisión"}
          </span>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {catalog.data && (configured || pack) && (
        <Configurator
          scope={scope}
          branch={branch}
          catalog={catalog.data}
          service={configured}
          pack={pack}
          initial={
            current?.value.service_id
              ? { ...current.value, service_id: current.value.service_id }
              : undefined
          }
          initialSelections={
            packageIndex === undefined
              ? undefined
              : packages[packageIndex].selections
          }
          close={() => {
            setTarget(undefined);
            setPackageIndex(undefined);
          }}
          save={(selections) => {
            if (pack)
              setPackages(
                packages.map((item, index) =>
                  index === packageIndex ? { ...item, selections } : item,
                ),
              );
            else if (configured && current)
              setDraft(
                draft.map((item) =>
                  item.key === current.key
                    ? { ...item, value: { ...item.value, ...selections[0] } }
                    : item,
                ),
              );
            else if (configured)
              setDraft([
                ...draft,
                {
                  key: crypto.randomUUID(),
                  name: configured.name,
                  value: { ...selections[0], quantity: 1 },
                },
              ]);
            setTarget(undefined);
            setPackageIndex(undefined);
          }}
        />
      )}
    </details>
  );
}

function CorrectFunds({
  row,
  scope,
  changed,
}: {
  row: Sale;
  scope: string;
  changed: () => Promise<void>;
}) {
  const path = "/tenant/sales/" + row.id + "/fund-corrections";
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState("PAYMENT_DOCUMENT");
  const [source, setSource] = useState("");
  const [target, setTarget] = useState("");
  const [drawer, setDrawer] = useState("");
  const [value, setValue] = useState("");
  const [reference, setReference] = useState("");
  const [reason, setReason] = useState("");
  const [proof, setProof] = useState<File>();
  const [approval, setApproval] = useState<Approval>();
  const { busy, error, run } = useOperation(scope);
  const history = useQuery({
    queryKey: ["fund-correction", scope, row.id],
    enabled: open,
    queryFn: () =>
      workspaceApi<
        {
          id: string;
          kind: string;
          reference?: string;
          amount_minor: number;
          has_attachment: boolean;
        }[]
      >(scope, path),
  });
  const approvals = useQuery({
    queryKey: ["fund-approval", scope, approval?.id],
    enabled: Boolean(approval),
    refetchInterval: 3000,
    queryFn: () =>
      workspaceApi<Approval[]>(
        scope,
        "/tenant/financial-approvals?sale_id=" + row.id,
      ),
  });
  const destination = useQuery({
    queryKey: ["fund-destination", scope, target],
    enabled: /^[0-9a-f-]{36}$/i.test(target) && kind === "PAYMENT_REASSIGN",
    queryFn: () => workspaceApi<Sale>(scope, "/tenant/sales/" + target),
  });
  const depositReturn = kind === "DEPOSIT_RETURN";
  const cashReturn =
    depositReturn &&
    row.available_deposits?.find((item) => item.recognition_id === source)
      ?.method === "CASH";
  const cashOptions = useQuery({
    queryKey: ["fund-correction-cash", scope],
    enabled: Boolean(cashReturn),
    queryFn: () =>
      workspaceApi<Cash[]>(
        scope,
        "/tenant/cash-sessions/current?branch_id=" + row.branch_id,
      ),
  });
  const options =
    kind === "DEPOSIT_RELEASE"
      ? row.deposit_applications?.map((item) => ({
          id: item.id,
          label: "Aplicación " + amount(item.amount_minor, row.currency),
        }))
      : kind === "DEPOSIT_RECONCILIATION" || depositReturn
        ? row.available_deposits?.flatMap((item) =>
            item.recognition_id
              ? [
                  {
                    id: item.recognition_id,
                    label:
                      "Anticipo " + amount(item.amount_minor, row.currency),
                  },
                ]
              : [],
          )
        : row.payments
            .filter((item) => item.status === "CONFIRMED")
            .map((item) => ({
              id: item.id,
              label:
                item.method + " · " + amount(item.amount_minor, row.currency),
            }));
  const allowed =
    source &&
    reason.trim().length >= 3 &&
    (kind === "PAYMENT_DOCUMENT"
      ? Boolean(reference || proof)
      : Boolean(cents(value))) &&
    (kind !== "PAYMENT_REASSIGN" || Boolean(destination.data)) &&
    (!depositReturn || (cashReturn ? Boolean(drawer) : Boolean(reference)));
  async function submit(apply: boolean) {
    await withProof(
      proof,
      async (attachment) => {
        const body = {
          kind,
          version: row.version,
          source_id: source,
          reason,
          amount_minor: kind === "PAYMENT_DOCUMENT" ? 0 : cents(value),
          reference:
            kind === "PAYMENT_DOCUMENT" || depositReturn
              ? reference || undefined
              : undefined,
          cash_session_id: cashReturn ? drawer : undefined,
          attachment,
          target_sale_id: kind === "PAYMENT_REASSIGN" ? target : undefined,
          target_version:
            kind === "PAYMENT_REASSIGN" ? destination.data?.version : undefined,
        };
        if (apply) {
          if (await run(path, { ...body, approval_id: approval?.id })) {
            await history.refetch();
            await changed();
          }
        } else {
          try {
            setApproval(
              await approvalRequest(scope, row.id, "FUND_CORRECTION", body),
            );
            toast.success("Corrección enviada a autorización");
          } catch (failure) {
            toast.error(message(failure));
          }
        }
      },
      toast.error,
    );
  }
  const decision = approvals.data?.find(
    (item) => item.id === approval?.id,
  )?.status;
  return (
    <details
      className="notice booking-form"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>Correcciones de asignación y conciliación</summary>
      <label>
        Tipo de corrección
        <select
          value={kind}
          onChange={(event) => {
            setKind(event.target.value);
            setSource("");
            setProof(undefined);
          }}
        >
          <option value="PAYMENT_DOCUMENT">
            Referencia o comprobante de pago
          </option>
          <option value="PAYMENT_REVERSE">Revertir conciliación de pago</option>
          <option value="PAYMENT_REASSIGN">Reasignar pago</option>
          <option value="DEPOSIT_RELEASE">
            Liberar aplicación de anticipo
          </option>
          <option value="DEPOSIT_RECONCILIATION">
            Reducir importe conciliado de anticipo
          </option>
          <option value="DEPOSIT_RETURN">
            Registrar devolución de anticipo disponible
          </option>
        </select>
      </label>
      {depositReturn &&
        (cashReturn ? (
          <label>
            Caja para devolución
            <select
              value={drawer}
              onChange={(event) => setDrawer(event.target.value)}
            >
              <option value="">Seleccionar</option>
              {cashOptions.data?.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <label>
            Referencia de devolución externa
            <input
              value={reference}
              onChange={(event) => setReference(event.target.value)}
            />
          </label>
        ))}
      <label>
        Registro de origen
        <select
          value={source}
          onChange={(event) => setSource(event.target.value)}
        >
          <option value="">Seleccionar</option>
          {options?.map((item) => (
            <option value={item.id} key={item.id}>
              {item.label}
            </option>
          ))}
        </select>
      </label>
      {kind === "PAYMENT_DOCUMENT" ? (
        <>
          <label>
            Nueva referencia
            <input
              maxLength={64}
              value={reference}
              onChange={(event) => setReference(event.target.value)}
            />
          </label>
          <label>
            Nuevo comprobante
            <input
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp"
              onChange={(event) => setProof(event.target.files?.[0])}
            />
          </label>
        </>
      ) : (
        <label>
          Importe de la corrección
          <input
            inputMode="decimal"
            value={value}
            onChange={(event) => setValue(event.target.value)}
          />
        </label>
      )}
      {kind === "PAYMENT_REASSIGN" && (
        <label>
          ID de la cuenta de destino
          <input
            value={target}
            onChange={(event) => setTarget(event.target.value)}
          />
        </label>
      )}
      <label>
        Motivo de la corrección
        <input
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
      </label>
      <div className="booking-actions">
        <button
          type="button"
          disabled={busy || !allowed}
          onClick={() => void submit(false)}
        >
          Solicitar corrección
        </button>
        <button
          type="button"
          disabled={busy || !allowed || decision !== "APPROVED"}
          onClick={() => void submit(true)}
        >
          Aplicar corrección aprobada
        </button>
        {approval && (
          <Link href="/app/autorizaciones">
            Consultar autorización de corrección
          </Link>
        )}
      </div>
      {history.data?.map((item) => (
        <p key={item.id}>
          {item.kind} · {amount(item.amount_minor, row.currency)}{" "}
          {item.reference}
          {item.has_attachment && (
            <a href={`/api/v1${path}/${item.id}/attachment`}>
              {" "}
              Descargar comprobante corregido
            </a>
          )}
        </p>
      ))}
      {error && <p role="alert">{error}</p>}
    </details>
  );
}

function SaleDetail({
  scope,
  branch,
  id,
  me,
  changed,
}: {
  scope: string;
  branch: string;
  id: string;
  me: Me;
  changed: () => void;
}) {
  const endpoint = "/tenant/sales/" + id;
  const [legs, setLegs] = useState<TenderDraft[]>([
    { method: "CASH", amount: "", delivered: "", reference: "" },
  ]);
  const [cash, setCash] = useState("");
  const [partial, setPartial] = useState(false);
  const [due, setDue] = useState("");
  const [reason, setReason] = useState("");
  const [tip, setTip] = useState("");
  const [checks, setChecks] = useState<string[]>([]);
  const [depositAmounts, setDepositAmounts] = useState<Record<string, string>>(
    {},
  );
  const [returns, setReturns] = useState<Record<string, number>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [key, setKey] = useState(() => crypto.randomUUID());
  const [printing, setPrinting] = useState(false);
  const [approval, setApproval] = useState<Approval>();
  const [financialDue, setFinancialDue] = useState("");
  const [adjustmentValue, setAdjustmentValue] = useState("");
  const [adjustmentSign, setAdjustmentSign] = useState(-1);
  const [adjustmentProof, setAdjustmentProof] = useState<File>();
  const [discount, setDiscount] = useState("");
  const [discountType, setDiscountType] = useState("PERCENT");
  const [discountLine, setDiscountLine] = useState("");
  const [priceLine, setPriceLine] = useState("");
  const [newPrice, setNewPrice] = useState("");
  const [priceKind, setPriceKind] = useState("CORRECTION");
  const [priceReason, setPriceReason] = useState("");
  const [refundProof, setRefundProof] = useState<File>();
  const approvalStatus = useQuery({
    queryKey: ["sale-approval", scope, id],
    enabled: Boolean(approval),
    refetchInterval: 5000,
    queryFn: () =>
      workspaceApi<Approval[]>(
        scope,
        "/tenant/financial-approvals?sale_id=" + id,
      ),
  });
  const sale = useQuery({
    queryKey: ["sale-detail", scope, id],
    queryFn: () => workspaceApi<Sale>(scope, endpoint),
  });
  const methods = useQuery({
    queryKey: ["pos-methods", scope, branch],
    queryFn: () =>
      workspaceApi<Method[]>(
        scope,
        "/tenant/payment-methods?branch_id=" + branch,
      ),
  });
  const sessions = useQuery({
    queryKey: ["pos-cash", scope, branch],
    enabled: me.permissions.includes("tenant.cash_register.view"),
    queryFn: () =>
      workspaceApi<Cash[]>(
        scope,
        "/tenant/cash-sessions/current?branch_id=" + branch,
      ),
  });
  const receipt = useQuery({
    queryKey: ["sale-receipt", scope, id],
    enabled: printing,
    queryFn: () =>
      workspaceApi<{
        code: string;
        snapshot: Sale & {
          business: string;
          branch: string;
          thanks: string;
          issued_at: string;
          address?: string;
          phone?: string;
          nit?: string;
          policy?: string;
          logo_url?: string;
        };
      }>(scope, endpoint + "/receipt"),
  });
  const row = sale.data;
  async function requestReview(operation: string, payload: object) {
    setBusy(true);
    setError("");
    try {
      setApproval(await approvalRequest(scope, id, operation, payload));
      void approvalStatus.refetch();
      toast.success("Solicitud registrada para revisión");
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
    }
  }
  async function run(path: string, body?: object, fixed = false) {
    setBusy(true);
    setError("");
    try {
      await workspaceApi(
        scope,
        path,
        write("POST", body, fixed ? key : crypto.randomUUID()),
      );
      setKey(crypto.randomUUID());
      await Promise.all([
        sale.refetch(),
        ...(sessions.isEnabled ? [sessions.refetch()] : []),
        ...(approval ? [approvalStatus.refetch()] : []),
      ]);
      changed();
      toast.success("Operación registrada");
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
    }
  }
  if (!row)
    return (
      <p role={sale.error ? "alert" : "status"}>
        {sale.error ? message(sale.error) : "Cargando cuenta…"}
      </p>
    );
  const open = ["OPEN", "PARTIALLY_PAID", "CREDIT"].includes(row.status);
  const has = (name: string) => me.permissions.includes("tenant." + name);
  const reviewed =
    approvalStatus.data?.find((item) => item.id === approval?.id) ?? approval;
  const approved = (operation: string) =>
    reviewed?.operation === operation && reviewed.status === "APPROVED"
      ? reviewed.id
      : undefined;
  const dueBody = { version: row.version, due_on: financialDue, reason };
  const priceBody = {
    version: row.version,
    line_id: priceLine,
    unit_minor: cents(newPrice),
    kind: priceKind,
    reason: priceReason,
  };
  const adjustmentBody = {
    version: row.version,
    amount_minor: adjustmentSign * (cents(adjustmentValue) ?? 0),
    reason,
  };
  const voidBody = { version: row.version, reason };
  const refundBody = {
    version: row.version,
    reason,
    method: legs[0].method,
    cash_session_id: cash || sessions.data?.[0]?.id,
    lines: Object.entries(returns)
      .filter(([, value]) => value > 0)
      .map(([line_id, quantity]) => ({ line_id, quantity })),
  };
  const discountBody = {
    version: row.version,
    customer_id: row.customer_id,
    notes: row.notes,
    lines: row.lines
      .filter((line) => !line.step_id)
      .map((line) => ({
        service_id: line.service_id,
        product_id: line.product_id,
        specialist_id: line.specialist_id,
        quantity: line.quantity,
        variant_code: line.variant_code,
        addons: line.addons ?? [],
        discount:
          discountLine === line.id
            ? { kind: discountType, amount: cents(discount), reason }
            : line.base_discount,
      })),
    discount: discountLine
      ? row.global_discount
      : { kind: discountType, amount: cents(discount), reason },
  };
  async function submitCheckout(review: boolean) {
    if (!row) return;
    try {
      const payments = await Promise.all(
        legs
          .filter((leg) => cents(leg.amount))
          .map(async (leg) => ({
            method: leg.method,
            amount_minor: cents(leg.amount),
            tendered_minor: leg.delivered ? cents(leg.delivered) : undefined,
            reference: leg.reference,
            attachment: leg.proof ? await encodedFile(leg.proof) : undefined,
          })),
      );
      const body = {
        version: row.version,
        cash_session_id: cash || sessions.data?.[0]?.id,
        payments,
        deposit_ids: checks,
        partial,
        credit_due: row.due_on ? null : due || null,
        tips: cents(tip) ? [{ amount_minor: cents(tip) }] : [],
      };
      if (review) await requestReview("CREDIT", body);
      else
        await run(
          endpoint + "/checkout",
          { ...body, approval_id: approved("CREDIT") },
          true,
        );
    } catch (failure) {
      setError(
        failure instanceof Error
          ? failure.message
          : "No se pudo leer el comprobante.",
      );
    }
  }
  return (
    <section className="panel booking-form">
      <h2>
        {row.code} · {row.customer}
      </h2>
      <p>
        {names[row.status]} · Saldo {amount(row.balance_minor, row.currency)}
        {row.due_on && ` · Vence ${row.due_on}`}
      </p>
      {row.appointment_id && (
        <Link href={"/app/citas?cita=" + row.appointment_id}>
          Consultar cita original
        </Link>
      )}
      <ul className="booking-list">
        {row.lines.map((line) => (
          <li key={line.id}>
            {line.quantity} × {line.name} ·{" "}
            {amount(line.total_minor, row.currency)}
            {line.variant_name && <> · {line.variant_name}</>}
            {line.package_name && <> · {line.package_name}</>}
            {line.addons?.map((item) => (
              <span key={item.id}>
                {" "}
                · {item.quantity} × {item.name ?? "Complemento"}
              </span>
            ))}
            {line.notes && <p>{line.notes}</p>}
            {line.discount_minor > 0 && (
              <>
                {" "}
                · Original{" "}
                {amount(line.quantity * line.unit_minor, row.currency)} ·
                Descuento {amount(line.discount_minor, row.currency)}
              </>
            )}
          </li>
        ))}
      </ul>
      <p>
        Total {amount(row.total_minor, row.currency)} · Anticipos{" "}
        {amount(row.deposit_minor, row.currency)} · Pagos{" "}
        {amount(row.paid_minor, row.currency)}
      </p>
      {row.refunded_minor > 0 && (
        <p>Devuelto {amount(row.refunded_minor, row.currency)}</p>
      )}
      {me.permissions.includes("tenant.inventory.fulfill") && (
        <SaleInventory
          scope={scope}
          sale={row.id}
          lines={row.lines}
          status={row.status}
          currency={row.currency}
          changed={changed}
        />
      )}
      {row.available_deposits?.map((item) => (
        <p className="notice" key={item.id}>
          Saldo disponible del anticipo{" "}
          {amount(item.amount_minor, row.currency)}
        </p>
      ))}
      {row.refunds?.map((item) => (
        <article className="notice" key={item.id}>
          <strong>
            Origen de devolución {amount(item.amount_minor, row.currency)}
          </strong>
          {item.funds ? (
            item.funds.map((fund) => (
              <p key={fund.id}>
                {fund.kind === "DEPOSIT" ? "Anticipo" : "Pago"} ·{" "}
                {amount(fund.amount_minor, row.currency)}
              </p>
            ))
          ) : (
            <p>Origen histórico pendiente de conciliación.</p>
          )}
        </article>
      ))}
      {has("sales.create") && (
        <EditSale
          key={`edit-${row.version}`}
          row={row}
          scope={scope}
          branch={branch}
          changed={async () => {
            await sale.refetch();
            changed();
          }}
        />
      )}
      {has("sales.payments.confirm") && (
        <CorrectFunds
          key={`funds-${row.version}`}
          row={row}
          scope={scope}
          changed={async () => {
            await sale.refetch();
            changed();
          }}
        />
      )}
      {row.refunds
        ?.filter((item) => item.has_attachment)
        .map((item) => (
          <a
            key={item.id}
            href={`/api/v1${endpoint}/refunds/${item.id}/attachment`}
          >
            Adjunto de devolución · {amount(item.amount_minor, row.currency)}
          </a>
        ))}
      {reviewed && (
        <p role="status">
          Solicitud {reviewed.operation} ·{" "}
          {
            {
              PENDING: "Pendiente",
              APPROVED: "Aprobada",
              REJECTED: "Rechazada",
              CONSUMED: "Aplicada",
              EXPIRED: "Vencida",
              CANCELLED: "Cancelada",
            }[reviewed.status]
          }
        </p>
      )}
      {has("sales.price.request") &&
        row.status === "OPEN" &&
        !row.finalized_at &&
        !row.deposit_minor &&
        row.lines.some((line) => !line.step_id && !line.package_id) && (
          <details className="notice booking-form">
            <summary>Cambio extraordinario de precio</summary>
            <label>
              Concepto
              <select
                value={priceLine}
                onChange={(event) => setPriceLine(event.target.value)}
              >
                <option value="">Selecciona un concepto</option>
                {row.lines
                  .filter((line) => !line.step_id && !line.package_id)
                  .map((line) => (
                    <option key={line.id} value={line.id}>
                      {line.name} · {amount(line.unit_minor, row.currency)}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Nuevo precio unitario
              <input
                inputMode="decimal"
                value={newPrice}
                onChange={(event) => setNewPrice(event.target.value)}
              />
            </label>
            <label>
              Tipo de cambio
              <select
                value={priceKind}
                onChange={(event) => setPriceKind(event.target.value)}
              >
                <option value="CORRECTION">Corrección de precio</option>
                <option value="CUSTOM">Precio personalizado</option>
              </select>
            </label>
            <label>
              Motivo del cambio de precio
              <input
                value={priceReason}
                onChange={(event) => setPriceReason(event.target.value)}
              />
            </label>
            <div className="booking-actions">
              <button
                type="button"
                disabled={
                  busy ||
                  !priceLine ||
                  cents(newPrice) === undefined ||
                  priceReason.trim().length < 3
                }
                onClick={() => void requestReview("PRICE", priceBody)}
              >
                Solicitar cambio de precio
              </button>
              <button
                type="button"
                disabled={busy || !approved("PRICE")}
                onClick={() =>
                  void run(endpoint + "/price", {
                    ...priceBody,
                    approval_id: approved("PRICE"),
                  })
                }
              >
                Aplicar precio autorizado
              </button>
            </div>
          </details>
        )}
      {has("sales.discount") &&
        !row.lines.some((line) => line.package_id || line.price_approval_id) &&
        row.status === "OPEN" &&
        !row.finalized_at &&
        !row.deposit_minor && (
          <details className="notice booking-form">
            <summary>Aplicar descuento</summary>
            <label>
              Alcance del descuento
              <select
                value={discountLine}
                onChange={(event) => setDiscountLine(event.target.value)}
              >
                <option value="">Toda la cuenta</option>
                {row.lines
                  .filter((line) => !line.step_id)
                  .map((line) => (
                    <option key={line.id} value={line.id}>
                      {line.name}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Tipo de descuento
              <select
                value={discountType}
                onChange={(event) => setDiscountType(event.target.value)}
              >
                <option value="PERCENT">Porcentaje</option>
                <option value="FIXED">Importe fijo</option>
              </select>
            </label>
            <label>
              Valor del descuento
              <input
                inputMode="decimal"
                value={discount}
                onChange={(event) => setDiscount(event.target.value)}
              />
            </label>
            <label>
              Motivo del descuento
              <input
                value={reason}
                onChange={(event) => setReason(event.target.value)}
              />
            </label>
            <div className="booking-actions">
              <button
                type="button"
                disabled={busy || !cents(discount) || reason.trim().length < 3}
                onClick={() => void requestReview("DISCOUNT", discountBody)}
              >
                Solicitar autorización de descuento
              </button>
              <button
                type="button"
                disabled={busy || !cents(discount) || reason.trim().length < 3}
                onClick={async () => {
                  setBusy(true);
                  setError("");
                  try {
                    await workspaceApi(
                      scope,
                      endpoint,
                      write("PATCH", {
                        ...discountBody,
                        approval_id: approved("DISCOUNT"),
                      }),
                    );
                    await sale.refetch();
                    void approvalStatus.refetch();
                    changed();
                    toast.success("Descuento aplicado");
                  } catch (failure) {
                    setError(message(failure));
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                Aplicar descuento
              </button>
            </div>
          </details>
        )}
      {has("receivables.manage") && row.due_on && open && (
        <details className="notice booking-form">
          <summary>Cambiar vencimiento</summary>
          <label>
            Nuevo vencimiento
            <input
              type="date"
              value={financialDue}
              onChange={(event) => setFinancialDue(event.target.value)}
            />
          </label>
          <label>
            Motivo del cambio
            <input
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </label>
          <div className="booking-actions">
            <button
              type="button"
              disabled={busy || !financialDue || reason.trim().length < 3}
              onClick={() => void requestReview("DUE", dueBody)}
            >
              Solicitar cambio de vencimiento
            </button>
            <button
              type="button"
              disabled={busy || !approved("DUE")}
              onClick={() =>
                void run("/tenant/receivables/" + id + "/due-date", {
                  ...dueBody,
                  approval_id: approved("DUE"),
                })
              }
            >
              Aplicar nuevo vencimiento
            </button>
          </div>
        </details>
      )}
      {has("receivables.manage") && row.status === "CREDIT" && (
        <details className="notice booking-form">
          <summary>Ajustar saldo de crédito</summary>
          <label>
            Tipo de ajuste
            <select
              value={adjustmentSign}
              onChange={(event) =>
                setAdjustmentSign(Number(event.target.value))
              }
            >
              <option value={-1}>Reducir saldo</option>
              <option value={1}>Aumentar saldo</option>
            </select>
          </label>
          <label>
            Importe del ajuste
            <input
              inputMode="decimal"
              value={adjustmentValue}
              onChange={(event) => setAdjustmentValue(event.target.value)}
            />
          </label>
          <label>
            Motivo del ajuste
            <input
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </label>
          <label>
            Comprobante del ajuste
            <input
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp"
              onChange={(event) => setAdjustmentProof(event.target.files?.[0])}
            />
          </label>
          <div className="booking-actions">
            <button
              type="button"
              disabled={
                busy || !adjustmentBody.amount_minor || reason.trim().length < 3
              }
              onClick={() =>
                void withProof(
                  adjustmentProof,
                  (attachment) =>
                    requestReview("RECEIVABLE_ADJUSTMENT", {
                      ...adjustmentBody,
                      attachment,
                    }),
                  setError,
                )
              }
            >
              Solicitar ajuste
            </button>
            <button
              type="button"
              disabled={busy || !approved("RECEIVABLE_ADJUSTMENT")}
              onClick={() =>
                void withProof(
                  adjustmentProof,
                  (attachment) =>
                    run(`/tenant/receivables/${id}/adjustments`, {
                      ...adjustmentBody,
                      attachment,
                      approval_id: approved("RECEIVABLE_ADJUSTMENT"),
                    }),
                  setError,
                )
              }
            >
              Aplicar ajuste aprobado
            </button>
          </div>
        </details>
      )}
      {row.payments.map((payment) => (
        <div key={payment.id} className="booking-actions">
          <span>
            {payment.method} · {amount(payment.amount_minor, row.currency)} ·{" "}
            {payment.status === "PENDING"
              ? "Pendiente de confirmar"
              : payment.status === "CONFIRMED"
                ? "Confirmado"
                : payment.status}
          </span>
          {payment.change_minor > 0 && (
            <span>Vuelto {amount(payment.change_minor, row.currency)}</span>
          )}
          {payment.reference && <span>Referencia {payment.reference}</span>}
          {payment.has_attachment && (
            <a href={`/api/v1${endpoint}/payments/${payment.id}/attachment`}>
              Descargar adjunto
            </a>
          )}
          {payment.status === "PENDING" && has("sales.payments.confirm") && (
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                run(endpoint + "/payments/" + payment.id + "/confirm", {
                  version: row.version,
                })
              }
            >
              Confirmar pago
            </button>
          )}
        </div>
      ))}
      {open && has("sales.checkout") && (
        <fieldset className="booking-form">
          <legend>Registrar cobro</legend>
          <label>
            Caja de efectivo
            <select
              value={cash}
              onChange={(event) => setCash(event.target.value)}
            >
              <option value="">Elegir caja</option>
              {sessions.data?.map((item) => (
                <option value={item.id} key={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          {legs.map((leg, index) => (
            <div className="booking-form-grid" key={index}>
              <label>
                Método
                <select
                  value={leg.method}
                  onChange={(event) =>
                    setLegs(
                      legs.map((item, position) =>
                        index === position
                          ? { ...item, method: event.target.value }
                          : item,
                      ),
                    )
                  }
                >
                  {methods.data?.map((item) => (
                    <option key={item.code} value={item.code}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Importe
                <input
                  inputMode="decimal"
                  value={leg.amount}
                  onChange={(event) =>
                    setLegs(
                      legs.map((item, position) =>
                        index === position
                          ? { ...item, amount: event.target.value }
                          : item,
                      ),
                    )
                  }
                />
              </label>
              {methods.data?.find((item) => item.code === leg.method)?.kind ===
              "CASH" ? (
                <label>
                  Efectivo entregado
                  <input
                    inputMode="decimal"
                    value={leg.delivered}
                    onChange={(event) =>
                      setLegs(
                        legs.map((item, position) =>
                          index === position
                            ? { ...item, delivered: event.target.value }
                            : item,
                        ),
                      )
                    }
                  />
                </label>
              ) : (
                <>
                  <label>
                    Referencia
                    <input
                      maxLength={64}
                      value={leg.reference}
                      onChange={(event) =>
                        setLegs(
                          legs.map((item, position) =>
                            index === position
                              ? { ...item, reference: event.target.value }
                              : item,
                          ),
                        )
                      }
                    />
                  </label>
                  <label>
                    Comprobante{" "}
                    {methods.data?.find((item) => item.code === leg.method)
                      ?.requires_attachment
                      ? "obligatorio"
                      : "opcional"}
                    <input
                      type="file"
                      accept=".pdf,.png,.jpg,.jpeg,.webp"
                      onChange={(event) => {
                        const proof = event.target.files?.[0];
                        setLegs(
                          legs.map((item, position) =>
                            index === position ? { ...item, proof } : item,
                          ),
                        );
                      }}
                    />
                  </label>
                </>
              )}
              {index > 0 && (
                <button
                  type="button"
                  onClick={() =>
                    setLegs(legs.filter((_, position) => index !== position))
                  }
                >
                  Quitar pago
                </button>
              )}
            </div>
          ))}
          {legs.length < 8 && (
            <button
              type="button"
              onClick={() =>
                setLegs([
                  ...legs,
                  { method: "CARD", amount: "", delivered: "", reference: "" },
                ])
              }
            >
              Añadir método de pago
            </button>
          )}
          {has("tips.manage") && !row.paid_minor && (
            <label>
              Propina del equipo
              <input
                inputMode="decimal"
                value={tip}
                onChange={(event) => setTip(event.target.value)}
              />
            </label>
          )}
          {row.available_deposits?.map((item) => (
            <div className="booking-actions" key={item.id}>
              {item.recognized ? (
                <>
                  <label>
                    <input
                      type="checkbox"
                      checked={checks.includes(item.id)}
                      onChange={(event) =>
                        setChecks(
                          event.target.checked
                            ? [...checks, item.id]
                            : checks.filter((id) => id !== item.id),
                        )
                      }
                    />{" "}
                    Aplicar {amount(item.amount_minor, row.currency)}
                  </label>
                  <label>
                    Importe parcial del anticipo
                    <input
                      inputMode="decimal"
                      value={depositAmounts[item.id] ?? ""}
                      onChange={(event) =>
                        setDepositAmounts({
                          ...depositAmounts,
                          [item.id]: event.target.value,
                        })
                      }
                    />
                  </label>
                  <button
                    type="button"
                    disabled={busy || !cents(depositAmounts[item.id] ?? "")}
                    onClick={() =>
                      void run(endpoint + "/apply-deposit", {
                        version: row.version,
                        deposit_id: item.id,
                        amount_minor: cents(depositAmounts[item.id] ?? ""),
                      })
                    }
                  >
                    Aplicar importe parcial
                  </button>
                </>
              ) : (
                <>
                  {amount(item.amount_minor, row.currency)} pendiente de
                  conciliación{" "}
                  {has("sales.deposits.reconcile") && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        const note = window.prompt("Motivo de conciliación");
                        if (note)
                          void run(
                            endpoint +
                              "/reconcile-deposit?reason=" +
                              encodeURIComponent(note),
                            { version: row.version, deposit_id: item.id },
                          );
                      }}
                    >
                      Conciliar anticipo
                    </button>
                  )}
                </>
              )}
            </div>
          ))}
          <label>
            <input
              type="checkbox"
              checked={partial}
              onChange={(event) => setPartial(event.target.checked)}
            />{" "}
            Permitir saldo parcial
          </label>
          {has("receivables.manage") && !row.due_on && (
            <label>
              Vencimiento de crédito
              <input
                type="date"
                value={due}
                onChange={(event) => setDue(event.target.value)}
              />
            </label>
          )}
          {due && !row.due_on && has("receivables.manage") && (
            <button
              type="button"
              disabled={
                busy || legs.some((leg) => leg.amount && !cents(leg.amount))
              }
              onClick={() => void submitCheckout(true)}
            >
              Solicitar excepción de crédito
            </button>
          )}
          <button
            type="button"
            className="button primary"
            disabled={
              busy || legs.some((leg) => leg.amount && !cents(leg.amount))
            }
            onClick={() => {
              if (!window.confirm("¿Confirmas el registro de estos importes?"))
                return;
              void submitCheckout(false);
            }}
          >
            <CreditCard size={17} /> Confirmar cobro
          </button>
        </fieldset>
      )}
      {has("sales.create") && ["OPEN", "ON_HOLD"].includes(row.status) && (
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            run(endpoint + (row.status === "OPEN" ? "/hold" : "/resume"), {
              version: row.version,
            })
          }
        >
          {row.status === "OPEN" ? "Suspender" : "Reanudar"}
        </button>
      )}
      {has("sales.void") && open && !row.paid_minor && !row.deposit_minor && (
        <div className="booking-actions">
          <label>
            Motivo de anulación
            <input
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </label>
          <button
            type="button"
            disabled={busy || reason.trim().length < 3}
            onClick={() => void requestReview("VOID", voidBody)}
          >
            Solicitar autorización de anulación
          </button>
          <button
            type="button"
            disabled={busy || reason.trim().length < 3}
            onClick={() =>
              run(endpoint + "/void", {
                ...voidBody,
                approval_id: approved("VOID"),
              })
            }
          >
            Anular cuenta
          </button>
        </div>
      )}
      {has("sales.refund") &&
        ["PAID", "PARTIALLY_REFUNDED"].includes(row.status) && (
          <details>
            <summary>Registrar devolución</summary>
            <div className="booking-form">
              {row.lines.map((item) => (
                <label key={item.id}>
                  {item.name}
                  <input
                    type="number"
                    min={0}
                    max={item.quantity}
                    value={returns[item.id] ?? 0}
                    onChange={(event) =>
                      setReturns({
                        ...returns,
                        [item.id]: Number(event.target.value),
                      })
                    }
                  />
                </label>
              ))}
              <label>
                Motivo de devolución
                <input
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                />
              </label>
              <label>
                Método de devolución
                <select
                  value={legs[0].method}
                  onChange={(event) =>
                    setLegs([
                      { ...legs[0], method: event.target.value },
                      ...legs.slice(1),
                    ])
                  }
                >
                  {methods.data?.map((item) => (
                    <option key={item.code} value={item.code}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Adjunto de devolución
                <input
                  type="file"
                  accept=".pdf,.png,.jpg,.jpeg,.webp"
                  onChange={(event) => setRefundProof(event.target.files?.[0])}
                />
              </label>
              <button
                type="button"
                disabled={
                  busy || !refundBody.lines.length || reason.trim().length < 3
                }
                onClick={() =>
                  void withProof(
                    refundProof,
                    (attachment) =>
                      requestReview("REFUND", { ...refundBody, attachment }),
                    setError,
                  )
                }
              >
                Solicitar autorización de devolución
              </button>
              <button
                type="button"
                disabled={busy || reason.trim().length < 3}
                onClick={() =>
                  void withProof(
                    refundProof,
                    (attachment) =>
                      run(endpoint + "/refund", {
                        ...refundBody,
                        attachment,
                        approval_id: approved("REFUND"),
                      }),
                    setError,
                  )
                }
              >
                Confirmar devolución manual
              </button>
            </div>
          </details>
        )}
      {has("receipts.view") &&
        ["PAID", "REFUNDED", "PARTIALLY_REFUNDED"].includes(row.status) && (
          <div className="booking-actions">
            <button type="button" onClick={() => setPrinting(!printing)}>
              Vista previa 80 mm
            </button>
            {has("receipts.print") && (
              <a href={"/api/v1" + endpoint + "/receipt/pdf"}>Descargar PDF</a>
            )}
          </div>
        )}
      {printing && receipt.data && (
        <article className="pos-receipt">
          {receipt.data.snapshot.logo_url?.startsWith(
            "/api/v1/public/logos/",
          ) && (
            // The authenticated workspace already exposes tenant-owned logos through this local route.
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={receipt.data.snapshot.logo_url}
              alt=""
              width={96}
              height={54}
            />
          )}
          <strong>{receipt.data.snapshot.business}</strong>
          <p>{receipt.data.snapshot.branch}</p>
          {receipt.data.snapshot.address && (
            <p>{receipt.data.snapshot.address}</p>
          )}
          {receipt.data.snapshot.phone && <p>{receipt.data.snapshot.phone}</p>}
          {receipt.data.snapshot.nit && <p>NIT {receipt.data.snapshot.nit}</p>}
          <p>Comprobante interno no fiscal · {receipt.data.code}</p>
          {receipt.data.snapshot.lines.map((line) => (
            <p key={line.id}>
              {line.quantity} × {line.name} ·{" "}
              {amount(line.total_minor, row.currency)}
            </p>
          ))}
          <p>Total {amount(receipt.data.snapshot.total_minor, row.currency)}</p>
          <p>
            Anticipos{" "}
            {amount(receipt.data.snapshot.deposit_minor, row.currency)} ·
            Propinas {amount(receipt.data.snapshot.tip_minor, row.currency)}
          </p>
          <p>{receipt.data.snapshot.thanks}</p>
          {receipt.data.snapshot.policy && (
            <p>{receipt.data.snapshot.policy}</p>
          )}
          {has("receipts.print") && (
            <button
              type="button"
              className="pos-print-control"
              onClick={() => window.print()}
            >
              Imprimir
            </button>
          )}
        </article>
      )}
      {(error || receipt.error) && (
        <p role="alert">{error || message(receipt.error)}</p>
      )}
    </section>
  );
}

async function withProof(
  file: File | undefined,
  save: (attachment?: { name: string; content: string }) => Promise<unknown>,
  report: (error: string) => void,
) {
  try {
    await save(file ? await encodedFile(file) : undefined);
  } catch (failure) {
    report(
      failure instanceof Error
        ? failure.message
        : "No se pudo leer el comprobante.",
    );
  }
}

function useOperation(scope: string) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function run<T>(path: string, body?: object, method = "POST") {
    setBusy(true);
    setError("");
    try {
      return await workspaceApi<T>(
        scope,
        path,
        write(method, body, crypto.randomUUID()),
      );
    } catch (failure) {
      setError(message(failure));
      return undefined;
    } finally {
      setBusy(false);
    }
  }
  return { error, busy, run };
}

function CashDesk({
  scope,
  branch,
  me,
}: {
  scope: string;
  branch: string;
  me: Me;
}) {
  const params = useSearchParams();
  const registers = useQuery({
    queryKey: ["registers", scope, branch],
    queryFn: () =>
      workspaceApi<{ id: string; name: string }[]>(
        scope,
        "/tenant/cash-registers?branch_id=" + branch,
      ),
  });
  const cash = useQuery({
    queryKey: ["pos-cash-review", scope, branch],
    queryFn: () =>
      workspaceApi<Cash[]>(
        scope,
        "/tenant/cash-sessions/current?include_review=true&branch_id=" + branch,
      ),
  });
  const [register, setRegister] = useState("");
  const [name, setName] = useState("");
  const [value, setValue] = useState("");
  const [note, setNote] = useState("");
  const [current, setCurrent] = useState(params.get("sesion") ?? "");
  const [result, setResult] = useState<{
    expected_minor: number;
    difference_minor: number;
    counted_minor: number;
    receipt_code?: string;
  }>();
  const [destination, setDestination] = useState("");
  const [movement, setMovement] = useState("WITHDRAWAL");
  const { error, busy, run } = useOperation(scope);
  const selected = current || cash.data?.[0]?.id || "";
  const detail = useQuery({
    queryKey: ["cash-detail", scope, selected],
    enabled: !!selected,
    queryFn: () =>
      workspaceApi<{
        movements: { id: string; kind: string; amount_minor: number }[];
        session: {
          currency: string;
          closing_review?: {
            approval_id: string;
            version: number;
            expected_minor: number;
            counted_minor: number;
            difference_minor: number;
            note: string;
            denominations: Record<string, number>;
            actor_id: string;
          };
        };
      }>(scope, "/tenant/cash-sessions/" + selected),
  });
  const review = detail.data?.session.closing_review;
  const approvals = useQuery({
    queryKey: ["cash-approvals", scope, review?.approval_id],
    enabled: Boolean(review),
    refetchInterval: 3000,
    queryFn: () =>
      workspaceApi<Approval[]>(scope, "/tenant/financial-approvals"),
  });
  const decision = approvals.data?.find(
    (item) => item.id === review?.approval_id,
  );
  const can = (action: string) =>
    me.permissions.includes("tenant.cash_register." + action);
  async function refresh() {
    await Promise.all([
      registers.refetch(),
      cash.refetch(),
      ...(selected ? [detail.refetch()] : []),
    ]);
  }
  return (
    <div className="pos-grid">
      <section className="panel booking-form">
        <h2>Cajas de la sucursal</h2>
        {can("manage") && (
          <div className="booking-actions">
            <label>
              Nombre de la caja
              <input
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            </label>
            <button
              type="button"
              disabled={busy || name.length < 2}
              onClick={async () => {
                if (
                  await run("/tenant/cash-registers", {
                    name,
                    code:
                      "CAJA-" + crypto.randomUUID().slice(0, 8).toUpperCase(),
                    branch_id: branch,
                  })
                ) {
                  setName("");
                  await refresh();
                }
              }}
            >
              Crear caja
            </button>
          </div>
        )}
        {can("open") && (
          <div className="booking-form">
            <label>
              Caja
              <select
                aria-label="Caja"
                value={register}
                onChange={(event) => setRegister(event.target.value)}
              >
                <option value="">Seleccionar</option>
                {registers.data?.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              disabled={busy || !register || cents(value) === undefined}
              onClick={async () => {
                if (
                  await run("/tenant/cash-registers/" + register + "/open", {
                    amount_minor: cents(value),
                    note,
                  })
                )
                  await refresh();
              }}
            >
              Abrir caja
            </button>
          </div>
        )}
        {!!cash.data?.length && (
          <label>
            Sesión de caja
            <select
              value={selected}
              onChange={(event) => setCurrent(event.target.value)}
            >
              {cash.data.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name} · {amount(item.expected_minor, item.currency)}
                </option>
              ))}
            </select>
          </label>
        )}
      </section>
      <section className="panel booking-form">
        <h2>Movimientos y arqueo</h2>
        <label>
          Importe de efectivo
          <input
            inputMode="decimal"
            value={value}
            onChange={(event) => setValue(event.target.value)}
          />
        </label>
        <label>
          Observaciones
          <input
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
        </label>
        {can("count") && (
          <div className="booking-actions">
            {["count", "close"]
              .filter((action) => action === "count" || can("close"))
              .map((action) => (
                <button
                  type="button"
                  key={action}
                  disabled={
                    busy ||
                    !selected ||
                    cents(value) === undefined ||
                    (Boolean(review) && action === "count")
                  }
                  onClick={async () => {
                    if (
                      action === "close" &&
                      !window.confirm("¿Confirmas el cierre de caja?")
                    )
                      return;
                    const data = await run<NonNullable<typeof result>>(
                      "/tenant/cash-sessions/" + selected + "/" + action,
                      {
                        amount_minor: cents(value),
                        note,
                        review_version: review?.version,
                      },
                    );
                    if (data) {
                      setResult(data);
                      setCurrent(selected);
                      await refresh();
                    }
                  }}
                >
                  {action === "close"
                    ? review
                      ? "Corregir arqueo pendiente"
                      : "Cerrar caja"
                    : "Registrar arqueo"}
                </button>
              ))}
          </div>
        )}
        {review && (
          <div className="notice booking-form">
            <strong>Caja pendiente de aprobación</strong>
            <p>
              Esperado{" "}
              {amount(review.expected_minor, detail.data?.session.currency)} ·
              Contado{" "}
              {amount(review.counted_minor, detail.data?.session.currency)} ·
              Diferencia{" "}
              {amount(review.difference_minor, detail.data?.session.currency)}
            </p>
            <p>
              {review.note} ·{" "}
              {decision?.status === "APPROVED"
                ? "Aprobada"
                : decision?.status === "REJECTED"
                  ? "Rechazada"
                  : "En revisión"}
            </p>
            <Link href="/app/autorizaciones">Consultar autorización</Link>
            {review.actor_id === me.user.id && (
              <button
                type="button"
                disabled={busy || decision?.status !== "APPROVED"}
                onClick={async () => {
                  const data = await run<NonNullable<typeof result>>(
                    `/tenant/cash-sessions/${selected}/close`,
                    {
                      amount_minor: review.counted_minor,
                      note: review.note,
                      denominations: review.denominations,
                      review_version: review.version,
                      approval_id: review.approval_id,
                    },
                  );
                  if (data) {
                    setResult(data);
                    await refresh();
                  }
                }}
              >
                Finalizar cierre autorizado
              </button>
            )}
          </div>
        )}
        {can("movements.create") && (
          <div className="booking-actions">
            <label>
              Tipo de movimiento
              <select
                value={movement}
                onChange={(event) => setMovement(event.target.value)}
              >
                <option value="WITHDRAWAL">Retiro</option>
                <option value="FUND_IN">Entrada de fondo</option>
                <option value="ADJUSTMENT_IN">Ajuste de entrada</option>
                <option value="ADJUSTMENT_OUT">Ajuste de salida</option>
              </select>
            </label>
            <button
              type="button"
              disabled={busy || !selected || !cents(value) || note.length < 3}
              onClick={async () => {
                if (
                  await run(
                    "/tenant/cash-sessions/" + selected + "/movements",
                    { amount_minor: cents(value), kind: movement, note },
                  )
                )
                  await refresh();
              }}
            >
              Registrar movimiento
            </button>
          </div>
        )}
        {can("transfer") && (
          <div className="booking-actions">
            <label>
              Caja destino
              <select
                value={destination}
                onChange={(event) => setDestination(event.target.value)}
              >
                <option value="">Seleccionar</option>
                {cash.data
                  ?.filter((item) => item.id !== selected)
                  .map((item) => (
                    <option value={item.id} key={item.id}>
                      {item.name}
                    </option>
                  ))}
              </select>
            </label>
            <button
              type="button"
              disabled={
                busy ||
                !destination ||
                !selected ||
                !cents(value) ||
                note.length < 3
              }
              onClick={async () => {
                if (
                  await run("/tenant/cash-transfers", {
                    source: selected,
                    destination,
                    amount_minor: cents(value),
                    note,
                  })
                )
                  await refresh();
              }}
            >
              Transferir efectivo
            </button>
          </div>
        )}
        {result && (
          <p role="status">
            Esperado {amount(result.expected_minor)} · Contado{" "}
            {amount(result.counted_minor)} · Diferencia{" "}
            {amount(result.difference_minor)} {result.receipt_code}
          </p>
        )}
        <ul>
          {detail.data?.movements.map((item) => (
            <li key={item.id}>
              {item.kind} · {amount(item.amount_minor)}
            </li>
          ))}
        </ul>
        {(error || cash.error || registers.error) && (
          <p role="alert">{error || message(cash.error || registers.error)}</p>
        )}
      </section>
    </div>
  );
}

type Product = {
  id: string;
  code: string;
  sku: string;
  name: string;
  price_minor: number;
  cost_minor: number;
  sellable: boolean;
  state: string;
};
function Products({ scope, branch }: { scope: string; branch: string }) {
  const list = useQuery({
    queryKey: ["products", scope, branch],
    queryFn: () =>
      workspaceApi<Product[]>(
        scope,
        "/tenant/pos/products?branch_id=" + branch,
      ),
  });
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [price, setPrice] = useState("");
  const [cost, setCost] = useState("");
  const [editing, setEditing] = useState<Product>();
  const [state, setState] = useState("ACTIVE");
  const { error, busy, run } = useOperation(scope);
  return (
    <section className="panel booking-form">
      <form
        className="booking-form"
        onSubmit={async (event) => {
          event.preventDefault();
          const endpoint =
            "/tenant/pos/products" + (editing ? "/" + editing.id : "");
          if (
            await run(
              endpoint,
              {
                ...editing,
                id: undefined,
                code,
                sku: editing?.sku ?? code,
                name,
                price_minor: cents(price),
                cost_minor: cents(cost) ?? 0,
                branches: [branch],
                sellable: state === "ACTIVE",
                state,
              },
              editing ? "PUT" : "POST",
            )
          ) {
            setName("");
            setCode("");
            setPrice("");
            setCost("");
            setEditing(undefined);
            setState("ACTIVE");
            await list.refetch();
          }
        }}
      >
        <div className="booking-form-grid">
          <label>
            Nombre
            <input
              required
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
          </label>
          <label>
            Código
            <input
              required
              pattern="[A-Z0-9_-]{1,40}"
              value={code}
              onChange={(event) => setCode(event.target.value.toUpperCase())}
            />
          </label>
          <label>
            Precio
            <input
              inputMode="decimal"
              required
              value={price}
              onChange={(event) => setPrice(event.target.value)}
            />
          </label>
          <label>
            Costo estimado
            <input
              inputMode="decimal"
              value={cost}
              onChange={(event) => setCost(event.target.value)}
            />
          </label>
          <label>
            Estado
            <select
              value={state}
              onChange={(event) => setState(event.target.value)}
            >
              <option value="ACTIVE">Activo</option>
              <option value="INACTIVE">Inactivo</option>
              <option value="ARCHIVED">Archivado</option>
            </select>
          </label>
        </div>
        <button
          type="submit"
          className="button primary"
          disabled={busy || cents(price) === undefined}
        >
          Guardar producto
        </button>
      </form>
      <p>Existencias sin control de inventario.</p>
      <ul>
        {list.data?.map((item) => (
          <li className="booking-actions" key={item.id}>
            {item.name} · {amount(item.price_minor)} · {item.state}
            <button
              type="button"
              onClick={() => {
                setEditing(item);
                setName(item.name);
                setCode(item.code);
                setState(item.state);
                setPrice((item.price_minor / 100).toFixed(2));
                setCost((item.cost_minor / 100).toFixed(2));
              }}
            >
              Editar
            </button>
          </li>
        ))}
      </ul>
      {(error || list.error) && (
        <p role="alert">{error || message(list.error)}</p>
      )}
    </section>
  );
}

function Earnings({
  scope,
  branch,
  route,
  zone,
}: {
  scope: string;
  branch: string;
  route: string;
  zone: string;
}) {
  const mine = route === "mis-comisiones";
  const tips = route === "propinas";
  const path = tips ? "tips" : mine ? "commissions/my" : "commissions";
  const rows = useQuery({
    queryKey: ["earnings", scope, branch, path],
    queryFn: () =>
      workspaceApi<
        {
          id: string;
          employee_id?: string;
          specialist: string;
          amount_minor: number;
          currency: string;
          kind: string;
          settlement_id?: string;
        }[]
      >(scope, "/tenant/" + path + "?branch_id=" + branch),
  });
  const [selected, setSelected] = useState<string[]>([]);
  const [settlement, setSettlement] = useState("");
  const [proof, setProof] = useState<File>();
  const { error, busy, run } = useOperation(scope);
  const entries = rows.data?.filter((item) => selected.includes(item.id)) ?? [];
  const person = entries[0]?.employee_id;
  return (
    <section className="panel booking-form">
      {!tips && (
        <SpecialistStatement
          scope={scope}
          branch={branch}
          zone={zone}
          own={mine}
          employee={person}
        />
      )}
      <ul className="booking-list">
        {rows.data?.map((item) => (
          <li key={item.id} className="booking-actions">
            {!mine && item.employee_id && !item.settlement_id && (
              <input
                type="checkbox"
                aria-label={"Seleccionar " + item.specialist}
                checked={selected.includes(item.id)}
                disabled={!!person && person !== item.employee_id}
                onChange={(event) =>
                  setSelected(
                    event.target.checked
                      ? [...selected, item.id]
                      : selected.filter((id) => id !== item.id),
                  )
                }
              />
            )}
            {item.specialist} · {item.kind} ·{" "}
            {amount(item.amount_minor, item.currency)} ·{" "}
            {item.settlement_id ? "Liquidado" : "Pendiente"}
          </li>
        ))}
      </ul>
      {!mine && (
        <div className="booking-actions">
          <label>
            Adjunto de liquidación
            <input
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp"
              onChange={(event) => setProof(event.target.files?.[0])}
            />
          </label>
          <button
            disabled={busy || !person || !selected.length}
            type="button"
            onClick={() =>
              void withProof(
                proof,
                async (attachment) => {
                  const result = await run<{ id: string }>(
                    "/tenant/" +
                      (tips ? "tip-settlements" : "commission-settlements"),
                    {
                      branch_id: branch,
                      employee_id: person,
                      earning_ids: selected,
                      method: "TRANSFER",
                      attachment,
                    },
                  );
                  if (result) setSettlement(result.id);
                },
                toast.error,
              )
            }
          >
            Preparar liquidación por transferencia
          </button>
          {settlement && (
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                if (
                  await run(
                    "/tenant/commission-settlements/" + settlement + "/confirm",
                  )
                ) {
                  setSelected([]);
                  setSettlement("");
                  await rows.refetch();
                }
              }}
            >
              Confirmar liquidación manual
            </button>
          )}
          {settlement && proof && (
            <a
              href={`/api/v1/tenant/commission-settlements/${settlement}/attachment`}
            >
              Descargar adjunto de liquidación
            </a>
          )}
        </div>
      )}
      {(error || rows.error) && (
        <p role="alert">{error || message(rows.error)}</p>
      )}
    </section>
  );
}

function Finance({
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
  const [day, setDay] = useState(() => dateKey(zone));
  const [kind, setKind] = useState("expenses");
  const [concept, setConcept] = useState("");
  const [category, setCategory] = useState("");
  const [value, setValue] = useState("");
  const [proof, setProof] = useState<File>();
  const [compensation, setCompensation] = useState("");
  const [compensationReason, setCompensationReason] = useState("");
  const [compensationAmount, setCompensationAmount] = useState("");
  const [compensationCash, setCompensationCash] = useState("");
  const [approvalId, setApprovalId] = useState("");
  const financeApprovals = useQuery({
    queryKey: ["ledger-approvals", scope, approvalId],
    enabled: Boolean(approvalId),
    refetchInterval: 3000,
    queryFn: () =>
      workspaceApi<Approval[]>(scope, "/tenant/financial-approvals"),
  });
  const cashSessions = useQuery({
    queryKey: ["ledger-cash", scope, branch],
    enabled: me.permissions.includes("tenant.cash_register.view"),
    queryFn: () =>
      workspaceApi<Cash[]>(
        scope,
        "/tenant/cash-sessions/current?branch_id=" + branch,
      ),
  });
  const [report, setReport] = useState("sales");
  const params = new URLSearchParams({
    branch_id: branch,
    start: zoned(day, "00:00", zone),
    end: zoned(addDays(day, 1), "00:00", zone),
  });
  const path = "/tenant/reports/" + report + "?" + params;
  const summary = useQuery({
    queryKey: ["pos-report", scope, path],
    queryFn: () =>
      workspaceApi<{ items: Record<string, string | number>[] }>(scope, path),
  });
  const entries = useQuery({
    queryKey: ["finance", scope, branch, kind],
    queryFn: () =>
      workspaceApi<
        {
          id: string;
          amount_minor: number;
          currency: string;
          original_id?: string;
          session_id?: string;
          data: { concept: string };
        }[]
      >(scope, "/tenant/" + kind + "?branch_id=" + branch),
  });
  const { error, busy, run } = useOperation(scope);
  return (
    <div className="pos-grid">
      <section className="panel booking-form">
        <h2>Ingresos y gastos</h2>
        <label>
          Libro
          <select
            value={kind}
            onChange={(event) => setKind(event.target.value)}
          >
            <option value="expenses">Gastos</option>
            <option value="other-income">Otros ingresos</option>
          </select>
        </label>
        {me.permissions.includes("tenant.expenses.manage") && (
          <form
            className="booking-form"
            onSubmit={async (event) => {
              event.preventDefault();
              const form = event.currentTarget;
              await withProof(
                proof,
                async (attachment) => {
                  if (
                    await run("/tenant/" + kind, {
                      branch_id: branch,
                      concept,
                      category,
                      amount_minor: cents(value),
                      method: "TRANSFER",
                      attachment,
                    })
                  ) {
                    setConcept("");
                    setCategory("");
                    setValue("");
                    setProof(undefined);
                    form.reset();
                    await entries.refetch();
                    await summary.refetch();
                  }
                },
                toast.error,
              );
            }}
          >
            <label>
              Concepto
              <input
                required
                value={concept}
                onChange={(event) => setConcept(event.target.value)}
              />
            </label>
            <label>
              Categoría
              <input
                required
                value={category}
                onChange={(event) => setCategory(event.target.value)}
              />
            </label>
            <label>
              Importe
              <input
                required
                inputMode="decimal"
                value={value}
                onChange={(event) => setValue(event.target.value)}
              />
            </label>
            <button type="submit" disabled={busy || !cents(value)}>
              Registrar transferencia manual
            </button>
            <label>
              Comprobante de ingreso o gasto
              <input
                type="file"
                accept=".pdf,.png,.jpg,.jpeg,.webp"
                onChange={(event) => setProof(event.target.files?.[0])}
              />
            </label>
          </form>
        )}
        <ul>
          {entries.data?.map((row) => (
            <li key={row.id}>
              {row.data.concept} · {amount(row.amount_minor, row.currency)}
              {!row.original_id &&
                me.permissions.includes("tenant.expenses.manage") && (
                  <button
                    type="button"
                    onClick={() => {
                      setCompensation(row.id);
                      setApprovalId("");
                    }}
                  >
                    Compensar movimiento
                  </button>
                )}
            </li>
          ))}
        </ul>
        {compensation && (
          <div className="notice booking-form">
            <label>
              Motivo de compensación
              <input
                value={compensationReason}
                onChange={(event) => setCompensationReason(event.target.value)}
              />
            </label>
            <label>
              Importe a compensar (opcional)
              <input
                inputMode="decimal"
                value={compensationAmount}
                onChange={(event) => setCompensationAmount(event.target.value)}
              />
            </label>
            {entries.data?.find((item) => item.id === compensation)
              ?.session_id && (
              <label>
                Caja de compensación
                <select
                  value={compensationCash}
                  onChange={(event) => setCompensationCash(event.target.value)}
                >
                  <option value="">Seleccionar caja activa</option>
                  {cashSessions.data?.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <button
              type="button"
              disabled={busy || compensationReason.trim().length < 3}
              onClick={async () => {
                const data = await run<Approval>(
                  `/tenant/finance/entries/${compensation}/compensation-request`,
                  {
                    reason: compensationReason,
                    amount_minor: cents(compensationAmount),
                    cash_session_id: compensationCash || undefined,
                  },
                );
                if (data) setApprovalId(data.id);
              }}
            >
              Solicitar compensación
            </button>
            {approvalId && (
              <Link href="/app/autorizaciones">Consultar autorización</Link>
            )}
            <button
              type="button"
              disabled={
                busy ||
                financeApprovals.data?.find((item) => item.id === approvalId)
                  ?.status !== "APPROVED"
              }
              onClick={async () => {
                if (
                  await run(`/tenant/finance/entries/${compensation}/reverse`, {
                    reason: compensationReason,
                    amount_minor: cents(compensationAmount),
                    cash_session_id: compensationCash || undefined,
                    approval_id: approvalId,
                  })
                ) {
                  setCompensation("");
                  setApprovalId("");
                  await entries.refetch();
                }
              }}
            >
              Aplicar compensación autorizada
            </button>
          </div>
        )}
      </section>
      <section className="panel booking-form">
        <h2>Reportes</h2>
        <label>
          Fecha
          <input
            type="date"
            value={day}
            onChange={(event) =>
              event.target.value && setDay(event.target.value)
            }
          />
        </label>
        <label>
          Reporte
          <select
            value={report}
            onChange={(event) => setReport(event.target.value)}
          >
            {Object.entries({
              sales: "Ventas y cobros",
              cash: "Caja",
              expenses: "Ingresos y gastos",
              receivables: "Cuentas por cobrar",
              commissions: "Comisiones",
              profitability: "Rentabilidad estimada",
            }).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <div className="booking-actions">
          {(me.permissions.includes("tenant.financial_reports.export_advanced")
            ? ["csv", "xlsx", "pdf"]
            : ["csv"]
          ).map((format) => (
            <a key={format} href={"/api/v1" + path + "&format=" + format}>
              Exportar {format.toUpperCase()}
            </a>
          ))}
        </div>
        {summary.data?.items.map((row, index) => (
          <article key={index} className="notice">
            {Object.entries(row)
              .filter(([name]) => !["branch", "currency"].includes(name))
              .map(([name, value]) => (
                <p key={name}>
                  {name.replace(/_minor$/, "").replaceAll("_", " ")} ·{" "}
                  {name.endsWith("_minor")
                    ? amount(Number(value), String(row.currency))
                    : value}
                </p>
              ))}
          </article>
        ))}
        {(error || summary.error || entries.error) && (
          <p role="alert">{error || message(summary.error || entries.error)}</p>
        )}
      </section>
    </div>
  );
}

function Settings({ scope, branch }: { scope: string; branch: string }) {
  const policy = useQuery({
    queryKey: ["pos-settings", scope],
    queryFn: () =>
      workspaceApi<{
        receipt_text: string;
        receipt_business_name: string;
        receipt_address: string;
        receipt_phone: string;
        receipt_nit: string;
        receipt_policy: string;
        receipt_show_logo: boolean;
        receipt_show_nit: boolean;
        receipt_paper: "THERMAL_80" | "LETTER";
        credit_enabled: boolean;
        discount_limit_bps: number;
        credit_days: number;
        credit_limit_minor: number;
        credit_max_open: number;
        discount_line_limit_bps: number;
        credit_overdue_allowed: boolean;
        credit_exceptions_allowed: boolean;
        require_refund_approval: boolean;
        require_void_approval: boolean;
        credit_approval_roles: string[];
        cash_review_required: boolean;
        cash_tolerance_minor: number;
        cash_difference_reason_required: boolean;
        cash_approval_roles: string[];
        ledger_approval_required: boolean;
      }>(scope, "/tenant/pos/settings"),
  });
  const [text, setText] = useState<string>();
  const [credit, setCredit] = useState<boolean>();
  const [limit, setLimit] = useState<number>();
  const [controls, setControls] = useState<
    Record<string, number | boolean | string[] | string>
  >({});
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [type, setType] = useState("OTHER");
  const [review, setReview] = useState(false);
  const [reference, setReference] = useState(false);
  const [attachment, setAttachment] = useState(false);
  const { error, busy, run } = useOperation(scope);
  return (
    <div className="pos-grid">
      <section className="panel booking-form">
        <h2>Política de cobro</h2>
        <label>
          Texto del comprobante
          <input
            value={text ?? policy.data?.receipt_text ?? ""}
            onChange={(event) => setText(event.target.value)}
          />
        </label>
        {policy.data && (
          <details className="booking-form">
            <summary>Identidad y papel del comprobante</summary>
            {(
              [
                ["receipt_business_name", "Nombre comercial"],
                ["receipt_address", "Dirección"],
                ["receipt_phone", "Teléfono"],
                ["receipt_nit", "NIT opcional"],
                ["receipt_policy", "Políticas"],
              ] as const
            ).map(([key, label]) => (
              <label key={key}>
                {label}
                <input
                  value={String(controls[key] ?? policy.data[key])}
                  onChange={(event) =>
                    setControls({ ...controls, [key]: event.target.value })
                  }
                />
              </label>
            ))}
            <label>
              Papel del PDF
              <select
                value={String(
                  controls.receipt_paper ?? policy.data.receipt_paper,
                )}
                onChange={(event) =>
                  setControls({
                    ...controls,
                    receipt_paper: event.target.value,
                  })
                }
              >
                <option value="THERMAL_80">Térmico 80 mm</option>
                <option value="LETTER">Carta</option>
              </select>
            </label>
            {(
              [
                ["receipt_show_logo", "Mostrar logotipo del negocio"],
                ["receipt_show_nit", "Mostrar NIT"],
              ] as const
            ).map(([key, label]) => (
              <label key={key}>
                <input
                  type="checkbox"
                  checked={Boolean(controls[key] ?? policy.data[key])}
                  onChange={(event) =>
                    setControls({ ...controls, [key]: event.target.checked })
                  }
                />{" "}
                {label}
              </label>
            ))}
            <div className="notice">
              <strong>Vista previa de la identidad del comprobante</strong>
              {(
                [
                  "receipt_business_name",
                  "receipt_address",
                  "receipt_phone",
                  "receipt_nit",
                  "receipt_policy",
                ] as const
              )
                .filter(
                  (key) =>
                    key !== "receipt_nit" ||
                    Boolean(
                      controls.receipt_show_nit ?? policy.data.receipt_show_nit,
                    ),
                )
                .map(
                  (key) =>
                    (controls[key] ?? policy.data[key]) && (
                      <p key={key}>
                        {String(controls[key] ?? policy.data[key])}
                      </p>
                    ),
                )}
              <p>{text ?? policy.data.receipt_text}</p>
            </div>
          </details>
        )}
        <label>
          <input
            type="checkbox"
            checked={credit ?? policy.data?.credit_enabled ?? false}
            onChange={(event) => setCredit(event.target.checked)}
          />{" "}
          Habilitar crédito
        </label>
        <label>
          Límite de descuentos en puntos básicos
          <input
            type="number"
            min={0}
            max={10000}
            value={limit ?? policy.data?.discount_limit_bps ?? 1000}
            onChange={(event) => setLimit(Number(event.target.value))}
          />
        </label>
        <button
          type="button"
          disabled={busy || !policy.data}
          onClick={async () => {
            if (
              await run(
                "/tenant/pos/settings",
                {
                  ...policy.data,
                  ...controls,
                  receipt_text: text ?? policy.data?.receipt_text,
                  credit_enabled: credit ?? policy.data?.credit_enabled,
                  discount_limit_bps: limit ?? policy.data?.discount_limit_bps,
                },
                "PUT",
              )
            ) {
              await policy.refetch();
              toast.success("Política guardada");
            }
          }}
        >
          Guardar política
        </button>
        {policy.data && (
          <details className="booking-form">
            <summary>Controles de crédito y autorizaciones</summary>
            {(
              [
                ["credit_days", "Plazo máximo ordinario (días)", 1, 365],
                [
                  "credit_limit_minor",
                  "Límite por cliente en centavos (0 sin tope)",
                  0,
                  100000000,
                ],
                ["credit_max_open", "Cuentas abiertas por cliente", 1, 100],
                [
                  "cash_tolerance_minor",
                  "Tolerancia de caja en centavos",
                  0,
                  100000000,
                ],
                [
                  "discount_line_limit_bps",
                  "Límite por línea en puntos básicos",
                  0,
                  10000,
                ],
              ] as const
            ).map(([key, label, min, max]) => (
              <label key={key}>
                {label}
                <input
                  type="number"
                  min={min}
                  max={max}
                  value={Number(controls[key] ?? policy.data[key])}
                  onChange={(event) =>
                    setControls({
                      ...controls,
                      [key]: Number(event.target.value),
                    })
                  }
                />
              </label>
            ))}
            {(
              [
                [
                  "credit_overdue_allowed",
                  "Permitir nuevas ventas si hay mora",
                ],
                [
                  "credit_exceptions_allowed",
                  "Permitir excepciones de crédito con autorización",
                ],
                [
                  "require_refund_approval",
                  "Exigir autorización de devoluciones",
                ],
                ["require_void_approval", "Exigir autorización de anulaciones"],
                [
                  "cash_review_required",
                  "Exigir revisión de diferencias de caja",
                ],
                [
                  "cash_difference_reason_required",
                  "Exigir motivo de diferencia de caja",
                ],
                [
                  "ledger_approval_required",
                  "Exigir autorización de compensaciones",
                ],
              ] as const
            ).map(([key, label]) => (
              <label key={key}>
                <input
                  type="checkbox"
                  checked={Boolean(controls[key] ?? policy.data[key])}
                  onChange={(event) =>
                    setControls({ ...controls, [key]: event.target.checked })
                  }
                />{" "}
                {label}
              </label>
            ))}
            <label>
              Roles para aprobar diferencias de caja
              <select
                multiple
                value={
                  (controls.cash_approval_roles as string[] | undefined) ??
                  policy.data.cash_approval_roles
                }
                onChange={(event) =>
                  setControls({
                    ...controls,
                    cash_approval_roles: Array.from(
                      event.target.selectedOptions,
                      (option) => option.value,
                    ),
                  })
                }
              >
                <option value="OWNER">Propietario</option>
                <option value="ADMIN">Administrador</option>
                <option value="BRANCH_MANAGER">Gerente de sucursal</option>
              </select>
            </label>
            <label>
              Roles autorizados para excepciones
              <select
                multiple
                value={
                  (controls.credit_approval_roles as string[] | undefined) ??
                  policy.data.credit_approval_roles
                }
                onChange={(event) =>
                  setControls({
                    ...controls,
                    credit_approval_roles: Array.from(
                      event.target.selectedOptions,
                      (option) => option.value,
                    ),
                  })
                }
              >
                <option value="OWNER">Propietario</option>
                <option value="ADMIN">Administrador</option>
                <option value="BRANCH_MANAGER">Gerente de sucursal</option>
              </select>
            </label>
          </details>
        )}
      </section>
      <section className="panel booking-form">
        <h2>Método de pago</h2>
        <label>
          Código
          <input
            value={code}
            onChange={(event) => setCode(event.target.value.toUpperCase())}
          />
        </label>
        <label>
          Nombre
          <input
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </label>
        <label>
          Tipo
          <select
            value={type}
            onChange={(event) => setType(event.target.value)}
          >
            {["CASH", "CARD", "TRANSFER", "BANK_DEPOSIT", "OTHER"].map(
              (item) => (
                <option key={item}>{item}</option>
              ),
            )}
          </select>
        </label>
        <label>
          <input
            type="checkbox"
            checked={review}
            onChange={(event) => setReview(event.target.checked)}
          />{" "}
          Requiere confirmación
        </label>
        <label>
          <input
            type="checkbox"
            checked={reference}
            onChange={(event) => setReference(event.target.checked)}
          />{" "}
          Requiere referencia
        </label>
        <label>
          <input
            type="checkbox"
            checked={attachment}
            onChange={(event) => setAttachment(event.target.checked)}
          />{" "}
          Requiere comprobante
        </label>
        <button
          type="button"
          disabled={busy || !code || !name}
          onClick={async () => {
            if (
              await run("/tenant/payment-methods", {
                code,
                name,
                kind: type,
                branches: [branch],
                requires_confirmation: review,
                requires_reference: reference,
                requires_attachment: attachment,
              })
            )
              toast.success("Método guardado");
          }}
        >
          Guardar método
        </button>
        {error && <p role="alert">{error}</p>}
      </section>
    </div>
  );
}
