"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useEffect, useState, useSyncExternalStore } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Brand, Spinner } from "@/components/common";
import { Button } from "@/components/ui/button";
import { api, message, write } from "@/lib/api";

const definitions = {
  recuperar: [
    "Recuperar contraseña",
    "Si el correo está registrado, recibirás un enlace.",
    "/auth/forgot-password",
  ],
  restablecer: [
    "Restablecer contraseña",
    "La contraseña debe tener entre 12 y 128 caracteres.",
    "/auth/reset-password",
  ],
  invitacion: [
    "Aceptar invitación",
    "Crea una contraseña de 12 a 128 caracteres para activar tu cuenta.",
    "/auth/accept-invitation",
  ],
  "activar-plataforma": [
    "Aceptar invitación de plataforma",
    "Crea una contraseña de 12 a 128 caracteres para activar tu cuenta.",
    "/auth/accept-platform-invitation",
  ],
  verificar: [
    "Verificar correo",
    "Confirma tu dirección de correo electrónico.",
    "/auth/verify-email",
  ],
  "solicitar-verificacion": [
    "Solicitar verificación",
    "Si procede, enviaremos un enlace de verificación.",
    "/auth/request-verification",
  ],
} as const;

export type LinkKind = keyof typeof definitions;
type InvitationInfo = { business: string; existing_account: boolean };
type InvitationPreview = {
  token: string;
  info?: InvitationInfo;
  error?: string;
};

function subscribeToLink(listener: () => void) {
  window.addEventListener("hashchange", listener);
  return () => window.removeEventListener("hashchange", listener);
}

export function AccountLink({ kind }: { kind: LinkKind }) {
  const token = useSyncExternalStore(
    subscribeToLink,
    () => new URLSearchParams(window.location.hash.slice(1)).get("token"),
    () => null,
  );
  const [title, instruction, endpoint] = definitions[kind];
  const isEmail = kind === "recuperar" || kind === "solicitar-verificacion";
  const isInvitation = kind === "invitacion" || kind === "activar-plataforma";
  const previewEndpoint =
    kind === "activar-plataforma"
      ? "/auth/platform-invitation-info"
      : "/auth/invitation-info";
  const password = kind === "restablecer" || isInvitation;
  const schema = z
    .object({
      value: isEmail
        ? z.email("Introduce un correo válido.")
        : password
          ? z.string().min(12, "Introduce al menos 12 caracteres.").max(128)
          : z.string(),
      confirmation: z.string(),
    })
    .refine(
      ({ value, confirmation }) => !isInvitation || value === confirmation,
      { message: "Las contraseñas deben coincidir.", path: ["confirmation"] },
    );
  const { register, handleSubmit, formState, reset } = useForm<
    z.infer<typeof schema>
  >({
    resolver: zodResolver(schema),
    defaultValues: { value: "", confirmation: "" },
  });
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<InvitationPreview>();
  const currentPreview = preview?.token === token ? preview : undefined;

  useEffect(() => {
    if (!isInvitation || !token || done) return;
    const controller = new AbortController();
    api<InvitationInfo>(
      previewEndpoint,
      {
        method: "POST",
        body: JSON.stringify({ token }),
        signal: controller.signal,
      },
      false,
    )
      .then((info) => {
        if (!controller.signal.aborted) setPreview({ token, info });
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted)
          setPreview({ token, error: message(err) });
      });
    return () => controller.abort();
  }, [isInvitation, token, done, previewEndpoint]);

  async function submit({ value, confirmation }: z.infer<typeof schema>) {
    setError("");
    try {
      await write(
        endpoint,
        "POST",
        isEmail
          ? { email: value }
          : isInvitation
            ? { token, password: value, password_confirmation: confirmation }
            : password
              ? { token, password: value }
              : { token },
        false,
      );
      if (token)
        window.history.replaceState(null, "", window.location.pathname);
      setPreview(undefined);
      reset();
      setDone(true);
    } catch (err) {
      setError(message(err));
    }
  }

  return (
    <main className="center-screen">
      <section className="panel account-link">
        <Brand />
        <h1>{title}</h1>
        {done ? (
          <p role="status">
            {isEmail
              ? instruction
              : "Operación completada. Ya puedes iniciar sesión."}
          </p>
        ) : isInvitation && token && !currentPreview?.info ? (
          currentPreview?.error ? (
            <p role="alert" className="alert">
              {currentPreview.error}
            </p>
          ) : (
            <p className="muted" role="status">
              Verificando invitación…
            </p>
          )
        ) : isEmail || token ? (
          <>
            {currentPreview?.info && (
              <p>
                Te invitaron a <strong>{currentPreview.info.business}</strong>.
              </p>
            )}
            <p className="muted">
              {currentPreview?.info?.existing_account
                ? "Usa la contraseña de tu cuenta para aceptar la invitación."
                : instruction}
            </p>
            <form
              className="form-stack"
              noValidate
              onSubmit={handleSubmit(submit)}
            >
              {(isEmail || password) && (
                <label>
                  {isEmail ? "Correo electrónico" : "Contraseña"}
                  <input
                    type={isEmail ? "email" : "password"}
                    aria-label={isEmail ? "Correo electrónico" : "Contraseña"}
                    aria-invalid={!!formState.errors.value}
                    aria-describedby={
                      formState.errors.value
                        ? "account-link-value-error"
                        : undefined
                    }
                    autoComplete={
                      isEmail
                        ? "email"
                        : currentPreview?.info?.existing_account
                          ? "current-password"
                          : "new-password"
                    }
                    {...register("value")}
                  />
                  {formState.errors.value && (
                    <small
                      className="field-error"
                      id="account-link-value-error"
                    >
                      {formState.errors.value.message}
                    </small>
                  )}
                </label>
              )}
              {isInvitation && (
                <label>
                  Confirmar contraseña
                  <input
                    type="password"
                    aria-label="Confirmar contraseña"
                    aria-describedby={
                      formState.errors.confirmation
                        ? "account-link-confirmation-error"
                        : undefined
                    }
                    autoComplete={
                      currentPreview?.info?.existing_account
                        ? "current-password"
                        : "new-password"
                    }
                    aria-invalid={!!formState.errors.confirmation}
                    {...register("confirmation")}
                  />
                  {formState.errors.confirmation && (
                    <small
                      className="field-error"
                      id="account-link-confirmation-error"
                    >
                      {formState.errors.confirmation.message}
                    </small>
                  )}
                </label>
              )}
              {error && (
                <p className="alert" role="alert">
                  {error}
                </p>
              )}
              <Button disabled={formState.isSubmitting}>
                {formState.isSubmitting && <Spinner />}
                {title}
              </Button>
            </form>
          </>
        ) : (
          <p role="alert" className="alert">
            {isInvitation
              ? "Abre el enlace completo que te compartieron."
              : "Abre el enlace completo que recibiste por correo."}
          </p>
        )}
        <Link href="/acceso" className="text-link">
          Volver al inicio de sesión
        </Link>
        {kind === "verificar" && (
          <Link href="/solicitar-verificacion" className="text-link">
            Solicitar otro enlace
          </Link>
        )}
      </section>
    </main>
  );
}
