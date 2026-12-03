"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { Eye, EyeOff, LockKeyhole, Mail, ShieldCheck } from "lucide-react";
import Link from "next/link";
import Image from "next/image";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Brand, Spinner } from "@/components/common";
import { Button } from "@/components/ui/button";
import { message, write, type Me } from "@/lib/api";
import { appearanceTokens } from "@/lib/appearance";
import { useAppearance } from "@/providers/appearance";

const schema = z.object({
  identifier: z
    .string()
    .trim()
    .min(1, "Introduce tu correo o usuario.")
    .max(254),
  password: z.string().min(1, "Introduce tu contraseña.").max(128),
  code: z.string().trim().max(40).optional(),
});

export function destination(me: Me) {
  return me.mfa_enrollment_required
    ? "/cuenta"
    : me.area === "platform"
      ? "/superadmin"
      : me.area === "tenant" && me.tenant
        ? !me.permissions.includes("tenant.dashboard.view") &&
          me.permissions.includes("tenant.subscription.view")
          ? "/app/suscripcion"
          : "/app"
        : "/cuenta";
}

export function Login() {
  const { data: appearance } = useAppearance();
  const [visible, setVisible] = useState(false);
  const [needsCode, setNeedsCode] = useState(false);
  const [error, setError] = useState("");
  const router = useRouter();
  const client = useQueryClient();
  const { register, handleSubmit, formState, setFocus } = useForm<
    z.infer<typeof schema>
  >({ resolver: zodResolver(schema) });

  async function submit(fields: z.infer<typeof schema>) {
    setError("");
    try {
      const session = await write<Me | { mfa_required: boolean }>(
        "/auth/login",
        "POST",
        fields,
        false,
      );
      if ("mfa_required" in session) {
        setNeedsCode(true);
        requestAnimationFrame(() => setFocus("code"));
      } else {
        client.clear();
        client.setQueryData(["me"], session);
        router.replace(destination(session));
      }
    } catch (err) {
      setError(message(err));
    }
  }

  return (
    <main
      className="login-layout"
      style={appearanceTokens(appearance?.accent, appearance?.secondary)}
    >
      <section
        className="login-brand-panel"
        aria-label={appearance?.platform_name ?? "Raíz Beauty"}
      >
        <Brand
          name={appearance?.platform_name}
          company={appearance?.commercial_name}
          logo={appearance?.login_logo_url}
        />
        {appearance?.login_image_url ? (
          <Image
            src={appearance.login_image_url}
            alt=""
            width={480}
            height={300}
            className="login-custom-image"
            unoptimized
            referrerPolicy="no-referrer"
          />
        ) : (
          <div className="brand-orbit" aria-hidden="true">
            <div />
            <div />
            <div />
            <div />
          </div>
        )}
        <div className="login-statement">
          <span className="eyebrow">TU ESPACIO DE TRABAJO</span>
          <p>
            {appearance?.slogan &&
            appearance.slogan !== "La belleza de tener todo bajo control." ? (
              appearance.slogan
            ) : (
              <>
                La belleza de tener
                <br />
                todo bajo <em>control.</em>
              </>
            )}
          </p>
        </div>
        <span className="login-footer">
          {[
            appearance?.commercial_name ?? "Raíz Digital",
            appearance?.support_email ||
              appearance?.support_phone ||
              "Guatemala",
          ].join(" · ")}
        </span>
      </section>
      <section className="login-form-panel">
        <div className="login-card">
          <div className="mobile-brand">
            <Brand
              name={appearance?.platform_name}
              company={appearance?.commercial_name}
              logo={appearance?.login_logo_url}
            />
            {appearance?.login_image_url && (
              <Image
                src={appearance.login_image_url}
                alt=""
                width={320}
                height={120}
                className="login-custom-image"
                unoptimized
                referrerPolicy="no-referrer"
              />
            )}
          </div>
          <span className="empty-icon">
            <ShieldCheck size={23} />
          </span>
          <h1>Iniciar sesión</h1>
          <p className="muted">
            {appearance?.welcome || "Ingresa a tu espacio de Raíz Beauty."}
          </p>
          <form
            onSubmit={handleSubmit(submit)}
            noValidate
            className="form-stack"
          >
            <label>
              Correo o nombre de usuario
              <span className="input-icon">
                <Mail size={17} />
                <input
                  autoComplete="username"
                  placeholder="correo@ejemplo.com"
                  aria-invalid={!!formState.errors.identifier}
                  {...register("identifier")}
                />
              </span>
              {formState.errors.identifier && (
                <small className="field-error">
                  {formState.errors.identifier.message}
                </small>
              )}
            </label>
            <label>
              Contraseña
              <span className="input-icon">
                <LockKeyhole size={17} />
                <input
                  type={visible ? "text" : "password"}
                  autoComplete="current-password"
                  aria-label="Contraseña"
                  placeholder="Tu contraseña"
                  aria-invalid={!!formState.errors.password}
                  {...register("password")}
                />
                <button
                  type="button"
                  onClick={() => setVisible(!visible)}
                  aria-label={
                    visible ? "Ocultar contraseña" : "Mostrar contraseña"
                  }
                >
                  {visible ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </span>
              {formState.errors.password && (
                <small className="field-error">
                  {formState.errors.password.message}
                </small>
              )}
            </label>
            {needsCode && (
              <label>
                Código de autenticación o recuperación
                <input
                  autoComplete="one-time-code"
                  required
                  {...register("code")}
                />
              </label>
            )}
            <Link className="text-link recovery-link" href="/recuperar">
              ¿Olvidaste tu contraseña?
            </Link>
            {error && (
              <p role="alert" className="alert">
                {error}
              </p>
            )}
            <Button disabled={formState.isSubmitting} type="submit">
              {formState.isSubmitting && <Spinner />} Iniciar sesión
            </Button>
          </form>
        </div>
      </section>
    </main>
  );
}
