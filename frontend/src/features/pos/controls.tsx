"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { toast } from "sonner";
import { amount, dateKey, request } from "@/features/appointments/shared";
import { message, workspaceApi, type Me } from "@/lib/api";
import { ExportLinks } from "./insights";

export type Approval = {
  id: string;
  sale_id?: string;
  cash_session_id?: string;
  finance_entry_id?: string;
  branch_id: string;
  requester_id: string;
  reviewer_id?: string;
  operation: string;
  version: number;
  status: string;
  expires_at: string;
  description: {
    amount_minor: number;
    currency: string;
    reason?: string;
    reasons?: string[];
    due_on?: string;
    original_minor?: number;
    requested_minor?: number;
    difference_minor?: number;
    expected_minor?: number;
    counted_minor?: number;
    original_reference?: string;
    reference?: string;
  };
};
const operations: Record<string, string> = {
  DISCOUNT: "Descuento",
  CREDIT: "Crédito",
  DUE: "Vencimiento",
  VOID: "Anulación",
  REFUND: "Devolución",
  PRICE: "Cambio de precio",
  CASH_CLOSE: "Diferencia de caja",
  COMPENSATION: "Compensación financiera",
  FUND_CORRECTION: "Corrección de fondos",
};
const statuses: Record<string, string> = {
  PENDING: "Pendiente",
  APPROVED: "Aprobada",
  REJECTED: "Rechazada",
  CANCELLED: "Cancelada",
  EXPIRED: "Vencida",
  CONSUMED: "Aplicada",
};

export function approvalRequest(
  scope: string,
  sale: string,
  operation: string,
  payload: object,
) {
  return workspaceApi<Approval>(
    scope,
    "/tenant/financial-approvals/sales/" + sale,
    request(
      "POST",
      { operation, payload },
      { "Idempotency-Key": crypto.randomUUID() },
    ),
  );
}

export function ApprovalQueue({
  scope,
  branch,
  me,
}: {
  scope: string;
  branch: string;
  me: Me;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const query = useQuery({
    queryKey: ["financial-approvals", scope],
    queryFn: () =>
      workspaceApi<Approval[]>(scope, "/tenant/financial-approvals"),
  });
  const items = query.data?.filter((item) => item.branch_id === branch);
  async function decide(row: Approval, decision: string) {
    setBusy(true);
    try {
      await workspaceApi(
        scope,
        `/tenant/financial-approvals/${row.id}/decision`,
        request(
          "POST",
          { decision, reason },
          { "Idempotency-Key": crypto.randomUUID() },
        ),
      );
      await query.refetch();
      setReason("");
      toast.success("Decisión registrada");
    } catch (failure) {
      toast.error(message(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel booking-form">
      <h2>Autorizaciones financieras</h2>
      {items?.length === 0 && <p>Sin solicitudes en esta sucursal.</p>}
      {query.error && <p role="alert">{message(query.error)}</p>}
      {items?.some((row) => row.status === "PENDING") && (
        <label>
          Motivo de la decisión
          <input
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
        </label>
      )}
      {items?.map((row) => (
        <article className="notice booking-form" key={row.id}>
          <strong>
            {operations[row.operation]} · {statuses[row.status]} ·{" "}
            {amount(row.description.amount_minor, row.description.currency)}
          </strong>
          <p>
            {row.description.reason ?? row.description.reasons?.join(", ")}{" "}
            {row.description.due_on}
          </p>
          {row.description.reference && (
            <p>
              Referencia solicitada {row.description.reference}
              {row.description.original_reference &&
                ` · Original ${row.description.original_reference}`}
            </p>
          )}
          {row.description.original_minor !== undefined && (
            <p>
              Importe original{" "}
              {amount(row.description.original_minor, row.description.currency)}
              {row.description.requested_minor !== undefined &&
                ` · Solicitado ${amount(row.description.requested_minor, row.description.currency)}`}
            </p>
          )}
          {row.description.expected_minor !== undefined && (
            <p>
              Esperado{" "}
              {amount(row.description.expected_minor, row.description.currency)}{" "}
              · Contado{" "}
              {amount(row.description.counted_minor, row.description.currency)}
            </p>
          )}
          {row.description.difference_minor !== undefined && (
            <p>
              Diferencia{" "}
              {amount(
                row.description.difference_minor,
                row.description.currency,
              )}
            </p>
          )}
          {row.sale_id && (
            <Link href={`/app/ventas?venta=${row.sale_id}`}>
              Consultar cuenta
            </Link>
          )}
          {row.cash_session_id && (
            <Link href={`/app/caja?sesion=${row.cash_session_id}`}>
              Consultar caja
            </Link>
          )}
          {row.status === "PENDING" && (
            <div className="booking-actions">
              {row.requester_id === me.user.id ? (
                <button
                  type="button"
                  disabled={busy || reason.trim().length < 3}
                  onClick={() => void decide(row, "CANCELLED")}
                >
                  Cancelar solicitud
                </button>
              ) : (
                me.permissions.includes("tenant.sales.approvals.review") && (
                  <>
                    <button
                      type="button"
                      disabled={busy || reason.trim().length < 3}
                      onClick={() => void decide(row, "APPROVED")}
                    >
                      Aprobar
                    </button>
                    <button
                      type="button"
                      disabled={busy || reason.trim().length < 3}
                      onClick={() => void decide(row, "REJECTED")}
                    >
                      Rechazar
                    </button>
                  </>
                )
              )}
            </div>
          )}
        </article>
      ))}
    </section>
  );
}

export function Reconciliation({
  scope,
  branch,
  me,
}: {
  scope: string;
  branch: string;
  me: Me;
}) {
  const [status, setStatus] = useState("PENDING");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const canPay = me.permissions.includes("tenant.sales.payments.confirm");
  const canDeposit = me.permissions.includes("tenant.sales.deposits.reconcile");
  const payments = useQuery({
    queryKey: ["payment-reconciliation", scope, branch, status],
    enabled: canPay,
    queryFn: () =>
      workspaceApi<{
        items: {
          id: string;
          sale_id: string;
          code: string;
          currency: string;
          method: string;
          amount_minor: number;
          version: number;
          reference: string;
          has_attachment: boolean;
          date: string;
        }[];
      }>(
        scope,
        `/tenant/finance/reconciliation/payments?branch_id=${branch}&status=${status}`,
      ),
  });
  const deposits = useQuery({
    queryKey: ["deposit-reconciliation", scope, branch],
    enabled: canDeposit,
    queryFn: () =>
      workspaceApi<{
        items: {
          id: string;
          sale_id: string;
          code: string;
          status: string;
          currency: string;
          amount_minor: number;
          method: string;
          deposit_status: string;
          available_minor: number;
        }[];
      }>(scope, `/tenant/finance/reconciliation/deposits?branch_id=${branch}`),
  });
  async function reconcile(
    sale: string,
    payment: string,
    version: number,
    action: string,
  ) {
    setBusy(true);
    try {
      await workspaceApi(
        scope,
        `/tenant/sales/${sale}/payments/${payment}/${action}`,
        request(
          "POST",
          { version, ...(action === "reject" ? { reason } : {}) },
          { "Idempotency-Key": crypto.randomUUID() },
        ),
      );
      await payments.refetch();
      setReason("");
      toast.success(
        action === "confirm" ? "Pago confirmado" : "Pago rechazado",
      );
    } catch (failure) {
      toast.error(message(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel booking-form">
      <h2>Conciliación manual</h2>
      {canPay && (
        <>
          <h3>Pagos electrónicos</h3>
          <label>
            Estado del pago
            <select
              value={status}
              onChange={(event) => setStatus(event.target.value)}
            >
              <option value="PENDING">Pendiente</option>
              <option value="CONFIRMED">Confirmado</option>
              <option value="REJECTED">Rechazado</option>
              <option value="VOIDED">Anulado</option>
            </select>
          </label>
          {payments.data?.items.length === 0 && (
            <p>Sin pagos con este estado.</p>
          )}
          {status === "PENDING" && Boolean(payments.data?.items.length) && (
            <label>
              Motivo de rechazo
              <input
                value={reason}
                onChange={(event) => setReason(event.target.value)}
              />
            </label>
          )}
          {payments.data?.items.map((item) => (
            <article className="notice booking-form" key={item.id}>
              <Link href={`/app/ventas?venta=${item.sale_id}`}>
                {item.code}
              </Link>
              <p>
                {item.date} · {item.method} · {item.reference} ·{" "}
                {amount(item.amount_minor, item.currency)}
              </p>
              {item.has_attachment && (
                <a
                  href={`/api/v1/tenant/sales/${item.sale_id}/payments/${item.id}/attachment`}
                >
                  Descargar comprobante
                </a>
              )}
              {status === "PENDING" && (
                <div className="booking-actions">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      void reconcile(
                        item.sale_id,
                        item.id,
                        item.version,
                        "confirm",
                      )
                    }
                  >
                    Confirmar pago electrónico
                  </button>
                  <button
                    type="button"
                    disabled={busy || reason.trim().length < 3}
                    onClick={() =>
                      void reconcile(
                        item.sale_id,
                        item.id,
                        item.version,
                        "reject",
                      )
                    }
                  >
                    Rechazar pago
                  </button>
                </div>
              )}
            </article>
          ))}
        </>
      )}
      {canDeposit && (
        <>
          <h3>Anticipos de citas</h3>
          {deposits.data?.items.length === 0 && (
            <p>Sin anticipos históricos.</p>
          )}
          {deposits.data?.items.map((item) => (
            <article key={item.id} className="notice">
              <Link href={`/app/ventas?venta=${item.sale_id}`}>
                {item.code}
              </Link>
              <p>
                {amount(item.amount_minor, item.currency)} · {item.method} ·{" "}
                {
                  {
                    APPLIED: "Aplicado",
                    RECOGNIZED: "Conciliado",
                    PARTIALLY_APPLIED: "Aplicado parcialmente",
                    UNRECONCILED: "Pendiente de conciliación",
                  }[item.status]
                }{" "}
                {item.deposit_status === "REFUNDED" && "· Devuelto"}
              </p>
              <p>Disponible {amount(item.available_minor, item.currency)}</p>
            </article>
          ))}
        </>
      )}
      {(payments.error || deposits.error) && (
        <p role="alert">{message(payments.error || deposits.error)}</p>
      )}
    </section>
  );
}

export function CashHistory({
  scope,
  branch,
  permissions,
}: {
  scope: string;
  branch: string;
  permissions: string[];
}) {
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [selected, setSelected] = useState("");
  const params = new URLSearchParams({ branch_id: branch });
  if (start) params.set("start", start);
  if (end) params.set("end", end);
  const path = "/tenant/cash-sessions/history?" + params;
  const query = useQuery({
    queryKey: ["cash-history", scope, path],
    queryFn: () =>
      workspaceApi<{
        items: {
          id: string;
          register: string;
          currency: string;
          expected_minor: number;
          counted_minor: number | null;
          difference_minor: number | null;
          status: string;
          opened_at: string;
          closed_at?: string;
        }[];
      }>(scope, path),
  });
  const detail = useQuery({
    queryKey: ["historical-cash-session", scope, selected],
    enabled: Boolean(selected),
    queryFn: () =>
      workspaceApi<{
        movements: { id: string; kind: string; amount_minor: number }[];
        counts: { id: string; counted_minor: number }[];
      }>(scope, "/tenant/cash-sessions/" + selected),
  });
  return (
    <section className="panel booking-form">
      <h2>Historial de caja</h2>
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
            onChange={(event) => setEnd(event.target.value)}
          />
        </label>
      </div>
      <ExportLinks permissions={permissions} path={path} />
      {query.data?.items.length === 0 && (
        <p>Sin sesiones en el período seleccionado.</p>
      )}
      {query.error && <p role="alert">{message(query.error)}</p>}
      {query.data?.items.map((item) => (
        <article className="notice" key={item.id}>
          <button
            type="button"
            aria-expanded={selected === item.id}
            onClick={() => setSelected(selected === item.id ? "" : item.id)}
          >
            {item.register} · {item.status === "CLOSED" ? "Cerrada" : "Abierta"}
          </button>
          <p>
            {item.opened_at.slice(0, 10)} · Esperado{" "}
            {amount(item.expected_minor, item.currency)}
            {item.difference_minor !== null &&
              ` · Diferencia ${amount(item.difference_minor, item.currency)}`}
          </p>
          {selected === item.id && detail.data && (
            <>
              <h3>Movimientos</h3>
              {detail.data.movements.map((movement) => (
                <p key={movement.id}>
                  {movement.kind} ·{" "}
                  {amount(movement.amount_minor, item.currency)}
                </p>
              ))}
              <h3>Arqueos</h3>
              {detail.data.counts.map((count) => (
                <p key={count.id}>
                  Contado {amount(count.counted_minor, item.currency)}
                </p>
              ))}
            </>
          )}
        </article>
      ))}
    </section>
  );
}

export function SpecialistStatement({
  scope,
  branch,
  zone,
  own,
  employee,
}: {
  scope: string;
  branch: string;
  zone: string;
  own: boolean;
  employee?: string;
}) {
  const [end, setEnd] = useState(() => dateKey(zone));
  const [start, setStart] = useState(() => end.slice(0, 7) + "-01");
  const params = new URLSearchParams({ branch_id: branch, start, end });
  if (employee) params.set("employee_id", employee);
  const path = `/tenant/commissions/${own ? "my/" : ""}statement?` + params;
  const query = useQuery({
    queryKey: ["specialist-statement", scope, path],
    enabled: Boolean(start && end && start <= end && (own || employee)),
    queryFn: () =>
      workspaceApi<{
        employee: string;
        currency: string;
        opening: Record<string, number>;
        closing: Record<string, number>;
        items: {
          date: string;
          amount_minor: number;
          operation: string;
          kind: string;
          reference: string;
        }[];
      }>(scope, path),
  });
  return (
    <section className="notice booking-form">
      <h3>Estado interno de comisiones y propinas</h3>
      {!own && !employee && (
        <p>Selecciona conceptos de un especialista para ver su estado.</p>
      )}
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
            onChange={(event) => setEnd(event.target.value)}
          />
        </label>
      </div>
      {query.error && <p role="alert">{message(query.error)}</p>}
      {query.data && (
        <>
          <a href={`/api/v1${path}&format=pdf`}>
            Descargar estado de especialista en PDF
          </a>
          <p>{query.data.employee}</p>
          {["COMMISSION", "TIP"].map((kind) => (
            <p key={kind}>
              {kind === "TIP" ? "Propinas" : "Comisiones"} · Saldo anterior{" "}
              {amount(query.data.opening[kind], query.data.currency)} ·
              Pendiente {amount(query.data.closing[kind], query.data.currency)}
            </p>
          ))}
          {query.data.items.map((item, index) => (
            <p key={index}>
              {item.date} · {item.kind === "TIP" ? "Propinas" : "Comisiones"} ·{" "}
              {item.operation} · {item.reference} ·{" "}
              {amount(item.amount_minor, query.data.currency)}
            </p>
          ))}
        </>
      )}
    </section>
  );
}
