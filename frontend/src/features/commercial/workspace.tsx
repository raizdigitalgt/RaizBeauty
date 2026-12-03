"use client";

import {
  Backups,
  DeliveryHistory,
  NotificationsPanel,
  Sessions,
  SettingsPanel,
  SystemStatus,
  Templates,
} from "./administration";
import { PlatformBilling } from "./billing";
import { Plans } from "./plans";
import { Reports } from "./reports";
import {
  PlatformSubscriptions,
  Requests,
  TenantSubscription,
} from "./subscriptions";
import { SupportPanel } from "./support";
import { PlatformUsers } from "./staff";
import type { Me } from "@/lib/api";

export const managedPlatform = new Set([
  "planes",
  "usuarios",
  "suscripciones",
  "cobros",
  "pagos",
  "solicitudes",
  "notificaciones",
  "plantillas",
  "envios",
  "sesiones",
  "soporte",
  "reportes",
  "respaldos",
  "configuracion",
  "estado",
]);
export const managedTenant = new Set([
  "suscripcion",
  "soporte",
  "notificaciones",
]);

export function CommercialModule({
  route,
  scope,
  me,
  title,
}: {
  route: string;
  scope: string;
  me: Me;
  title: string;
}) {
  const platform = scope === "platform";
  const can = (permission: string) =>
    me.permissions.includes((platform ? "platform." : "tenant.") + permission);
  if (route === "planes") return <Plans can={can} />;
  if (platform && route === "usuarios") return <PlatformUsers />;
  if (route === "suscripcion")
    return <TenantSubscription can={can} scope={scope} />;

  const modules = {
    suscripciones: <PlatformSubscriptions can={can} />,
    cobros: <PlatformBilling can={can} kind="documents" />,
    pagos: <PlatformBilling can={can} kind="payments" />,
    solicitudes: <Requests can={can} />,
    notificaciones: <NotificationsPanel can={can} scope={scope} />,
    plantillas: <Templates can={can} />,
    envios: <DeliveryHistory can={can} />,
    sesiones: <Sessions />,
    soporte: <SupportPanel can={can} scope={scope} />,
    reportes: <Reports can={can} />,
    respaldos: <Backups can={can} />,
    configuracion: <SettingsPanel can={can} />,
    estado: <SystemStatus />,
  };
  return (
    <>
      <div className="page-heading">
        <h1>{title}</h1>
      </div>
      {modules[route as keyof typeof modules]}
    </>
  );
}
