"use client";

import { useRef, useState } from "react";
import { Copy, Plus } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import {
  ActionDialog,
  Badge,
  date,
  ListScreen,
  mutate,
  string,
  type Action,
  type Field,
  type RecordRow,
} from "./ui";

const roles = [
  { value: "PLATFORM_ADMIN", label: "Administrador de plataforma" },
  { value: "PLATFORM_SUPPORT", label: "Soporte de plataforma" },
];

export function PlatformUsers() {
  const [action, setAction] = useState<Action | null>(null);
  const [link, setLink] = useState("");
  const field = useRef<HTMLInputElement>(null);
  const [selected, setSelected] = useState<RecordRow | null>(null);
  const base = "/platform/users";
  const displayLink = (result: unknown) =>
    setLink((result as { activation_link: string }).activation_link);
  function invite() {
    setAction({
      title: "Invitar personal de plataforma",
      fields: [
        { key: "name", label: "Nombre", required: true },
        { key: "email", label: "Correo", type: "email", required: true },
        { key: "username", label: "Nombre de usuario", required: true },
        { key: "role", label: "Rol", options: roles, required: true },
      ],
      run: (data) => mutate("platform", base, "POST", data),
      result: displayLink,
    });
  }
  return (
    <>
      <ListScreen
        scope="platform"
        path={base}
        title="Usuarios"
        search
        create={
          <Button onClick={invite}>
            <Plus size={16} /> Invitar personal
          </Button>
        }
        columns={[
          {
            label: "Usuario",
            render: (row) => (
              <>
                <strong>{string(row.name)}</strong>
                <p className="muted">{string(row.email)}</p>
              </>
            ),
          },
          {
            label: "Roles de plataforma",
            render: (row) =>
              Array.isArray(row.roles)
                ? row.roles
                    .map(
                      (role) =>
                        roles.find((option) => option.value === role)?.label ??
                        role,
                    )
                    .join(", ") || "—"
                : "—",
          },
          {
            label: "Estado",
            render: (row) => (
              <Badge
                value={
                  !row.active ? "INACTIVE" : row.verified ? "ACTIVE" : "PENDING"
                }
              />
            ),
          },
          { label: "Último acceso", render: (row) => date(row.last_access) },
        ]}
        actions={(row) => {
          const endpoint = base + "/" + row.id;
          const staff =
            Array.isArray(row.roles) &&
            row.roles.length > 0 &&
            !row.roles.includes("SUPER_ADMIN");
          const editFields: Field[] = [
            { key: "name", label: "Nombre", initial: row.name, required: true },
            { key: "role", label: "Cambiar rol", options: roles },
          ];
          return (
            <>
              <Button
                size="small"
                variant="outline"
                onClick={() => setSelected(row)}
              >
                Sesiones
              </Button>
              {!row.protected && (
                <Button
                  size="small"
                  variant="outline"
                  onClick={() =>
                    setAction({
                      title: row.active
                        ? "Desactivar cuenta"
                        : "Activar cuenta",
                      run: () =>
                        mutate("platform", endpoint, "PATCH", {
                          active: !row.active,
                        }),
                    })
                  }
                >
                  {row.active ? "Desactivar" : "Activar"}
                </Button>
              )}
              {staff && (
                <Button
                  size="small"
                  variant="outline"
                  onClick={() =>
                    setAction({
                      title: "Editar personal",
                      fields: editFields,
                      run: (values) =>
                        mutate(
                          "platform",
                          endpoint + "/profile",
                          "PATCH",
                          values,
                        ),
                    })
                  }
                >
                  Editar
                </Button>
              )}
              {staff && Boolean(row.active) && (
                <Button
                  size="small"
                  variant="outline"
                  onClick={() =>
                    setAction({
                      title: "Generar enlace de acceso",
                      description:
                        "Los enlaces anteriores de este tipo quedarán invalidados.",
                      run: () =>
                        mutate("platform", endpoint + "/access-link", "POST"),
                      result: displayLink,
                    })
                  }
                >
                  Generar enlace
                </Button>
              )}
            </>
          );
        }}
      />
      {selected && (
        <Dialog
          title={"Sesiones · " + selected.name}
          description="Sesiones vigentes de la cuenta."
          open
          onOpenChange={(open) => !open && setSelected(null)}
        >
          <ListScreen
            scope="platform"
            path={"/platform/sessions?user_id=" + selected.id}
            title="Sesiones activas"
            columns={[
              { label: "Contexto", render: (row) => string(row.area) },
              {
                label: "Último acceso",
                render: (row) => date(row.last_seen_at),
              },
            ]}
            actions={(row) => (
              <Button
                size="small"
                variant="outline"
                onClick={() =>
                  setAction({
                    title: "Revocar sesión",
                    run: () =>
                      mutate(
                        "platform",
                        "/platform/sessions/" + row.id,
                        "DELETE",
                      ),
                  })
                }
              >
                Revocar
              </Button>
            )}
          />
        </Dialog>
      )}
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
      {link && (
        <Dialog
          title="Enlace de acceso generado"
          description="Copia el enlace de un solo uso para compartirlo con la cuenta autorizada."
          open
          onOpenChange={(open) => !open && setLink("")}
        >
          <div className="form-stack">
            <label>
              Enlace de acceso
              <input ref={field} value={link} readOnly autoComplete="off" />
            </label>
            <div className="invitation-actions">
              <Button
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(link);
                    toast.success("Enlace copiado.");
                  } catch {
                    field.current?.focus();
                    field.current?.select();
                    toast.info("Copia el enlace seleccionado.");
                  }
                }}
              >
                <Copy size={16} /> Copiar enlace
              </Button>
              <Button variant="outline" onClick={() => setLink("")}>
                Listo
              </Button>
            </div>
          </div>
        </Dialog>
      )}
    </>
  );
}
