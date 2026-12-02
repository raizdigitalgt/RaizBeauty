"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Building2,
  Fingerprint,
  KeyRound,
  LogOut,
  Monitor,
  ShieldCheck,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";
import { Brand, Empty, Skeleton, Spinner } from "@/components/common";
import { Button } from "@/components/ui/button";
import { api, ApiError, message, write, type Me } from "@/lib/api";
import { formatDate } from "@/lib/utils";
import { destination } from "./login";

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: () => api<Me>("/auth/me"),
    staleTime: 0,
  });
}

export function useSessionActions() {
  const router = useRouter();
  const client = useQueryClient();

  async function select(path: string, body?: object) {
    const next = await write<Me>("/auth/" + path, "POST", body);
    await client.cancelQueries();
    client.removeQueries({ predicate: (query) => query.queryKey[0] !== "me" });
    client.setQueryData(["me"], next);
    return next;
  }

  async function logout() {
    await write("/auth/logout", "POST", undefined, false);
    client.clear();
    router.replace("/acceso");
  }

  return { select, logout };
}

type Session = {
  id: string;
  current: boolean;
  created_at: string;
  last_seen_at: string;
  user_agent: string;
};

function Security({ me }: { me: Me }) {
  const client = useQueryClient();
  const router = useRouter();
  const [setup, setSetup] = useState("");
  const [codes, setCodes] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const sessions = useQuery({
    queryKey: ["sessions", me.user.id],
    queryFn: () => api<Session[]>("/auth/sessions"),
  });

  async function submit(event: FormEvent<HTMLFormElement>, action: string) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = Object.fromEntries(new FormData(form));
    setError("");
    setBusy(true);
    try {
      if (action === "mfa/setup") {
        const result = await write<{ secret: string }>(
          "/auth/" + action,
          "POST",
          fields,
        );
        setSetup(result.secret);
        return;
      }
      if (action === "mfa/verify") {
        const result = await write<{ recovery_codes: string[] }>(
          "/auth/" + action,
          "POST",
          fields,
        );
        setCodes(result.recovery_codes);
        setSetup("");
      } else {
        await write("/auth/" + action, "POST", fields);
      }
      form.reset();
      toast.success("Configuración actualizada.");
      if (action === "mfa/disable") {
        client.clear();
        router.replace("/acceso");
      } else {
        await client.invalidateQueries({ queryKey: ["me"] });
        await client.invalidateQueries({ queryKey: ["sessions"] });
      }
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function revoke(session: Session) {
    setError("");
    setBusy(true);
    try {
      await write("/auth/sessions/" + session.id, "DELETE");
      if (session.current) {
        client.clear();
        router.replace("/acceso");
      } else await client.invalidateQueries({ queryKey: ["sessions"] });
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {error && (
        <p role="alert" className="alert">
          {error}
        </p>
      )}
      <div className="account-grid">
        <section className="panel padded">
          <h2>
            <Fingerprint size={19} /> Doble factor
          </h2>
          <p className="muted">
            {me.mfa_enabled
              ? "La verificación en dos pasos está activa."
              : "Agrega una clave a tu aplicación autenticadora."}
          </p>
          {setup && (
            <p className="secret">
              <code>{setup}</code>
            </p>
          )}
          {codes.length > 0 && (
            <div className="secret">
              <strong>Guarda estos códigos de recuperación</strong>
              <ul>
                {codes.map((code) => (
                  <li key={code}>
                    <code>{code}</code>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {(!me.mfa_enabled || !me.mfa_mandatory) && (
            <form
              className="form-stack"
              onSubmit={(event) =>
                submit(
                  event,
                  me.mfa_enabled
                    ? "mfa/disable"
                    : setup
                      ? "mfa/verify"
                      : "mfa/setup",
                )
              }
            >
              <label>
                Contraseña actual
                <input
                  type="password"
                  name="password"
                  autoComplete="current-password"
                  required
                />
              </label>
              {(setup || me.mfa_enabled) && (
                <label>
                  Código de autenticación
                  <input name="code" autoComplete="one-time-code" required />
                </label>
              )}
              <Button disabled={busy}>
                {me.mfa_enabled
                  ? "Desactivar doble factor"
                  : setup
                    ? "Confirmar activación"
                    : "Configurar doble factor"}
              </Button>
            </form>
          )}
        </section>
        <section className="panel padded">
          <h2>
            <KeyRound size={19} /> Cambiar contraseña
          </h2>
          <form
            className="form-stack"
            onSubmit={(event) => submit(event, "change-password")}
          >
            <label>
              Contraseña actual
              <input
                type="password"
                name="current_password"
                autoComplete="current-password"
                required
              />
            </label>
            <label>
              Contraseña nueva
              <input
                type="password"
                name="password"
                autoComplete="new-password"
                minLength={12}
                maxLength={128}
                required
              />
            </label>
            <Button disabled={busy}>Actualizar contraseña</Button>
          </form>
        </section>
      </div>
      <section className="panel padded">
        <h2>
          <Monitor size={19} /> Sesiones activas
        </h2>
        {sessions.isPending ? (
          <Skeleton />
        ) : sessions.isError ? (
          <p className="alert">{message(sessions.error)}</p>
        ) : (
          <ul className="activity-list">
            {sessions.data.map((session) => (
              <li key={session.id}>
                <div>
                  <strong>
                    {session.current ? "Esta sesión" : "Otro dispositivo"}
                  </strong>
                  <small>
                    {formatDate(session.last_seen_at)} ·{" "}
                    {session.user_agent || "Navegador"}
                  </small>
                </div>
                <Button
                  variant="outline"
                  size="small"
                  disabled={busy}
                  onClick={() => revoke(session)}
                >
                  Revocar
                </Button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

export function AccountPage() {
  const query = useMe();
  const auth = useSessionActions();
  const router = useRouter();
  const [busy, setBusy] = useState(false);

  async function choose(path: string, body?: object) {
    setBusy(true);
    try {
      if (path === "logout") await auth.logout();
      else router.push(destination(await auth.select(path, body)));
    } catch (error) {
      toast.error(message(error));
    } finally {
      setBusy(false);
    }
  }

  if (query.isPending)
    return (
      <main className="center-screen">
        <Skeleton />
      </main>
    );
  if (query.isError)
    return (
      <main className="center-screen">
        <section className="panel padded">
          <Empty
            title={
              query.error instanceof ApiError && query.error.status === 401
                ? "Inicia sesión para continuar"
                : message(query.error)
            }
          />
          <Button asChild>
            <Link href="/acceso">Ir al acceso</Link>
          </Button>
        </section>
      </main>
    );
  const me = query.data;
  return (
    <main className="account-page">
      <header>
        <Brand />
        <Button
          variant="outline"
          disabled={busy}
          onClick={() => choose("logout")}
        >
          <LogOut size={16} /> Cerrar sesión
        </Button>
      </header>
      <div>
        <span className="eyebrow">MI CUENTA</span>
        <h1>{me.user.name}</h1>
        <p className="muted">{me.user.email}</p>
      </div>
      {me.mfa_enrollment_required && (
        <p className="notice">
          <ShieldCheck size={18} /> Activa el doble factor para entrar a la
          plataforma.
        </p>
      )}
      <section className="panel padded">
        <h2>
          <Building2 size={19} /> Espacios de trabajo
        </h2>
        <div className="choice-grid">
          {me.platform_available && !me.mfa_enrollment_required && (
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => choose("select-platform")}
            >
              Raíz Digital · Plataforma
            </Button>
          )}
          {me.tenants.map((tenant) => (
            <Button
              key={tenant.id}
              variant="outline"
              disabled={busy || me.mfa_enrollment_required}
              onClick={() => choose("select-tenant", { tenant_id: tenant.id })}
            >
              {tenant.name}
              {busy && <Spinner />}
            </Button>
          ))}
        </div>
        {!me.tenants.length && !me.platform_available && (
          <Empty
            title="Todavía no tienes un negocio activo"
            detail="Consulta con el administrador de tu negocio."
          />
        )}
      </section>
      <Security me={me} />
    </main>
  );
}
