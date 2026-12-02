import { notFound } from "next/navigation";
import { AccountLink, type LinkKind } from "@/features/auth/account-link";

const actions = [
  "recuperar",
  "restablecer",
  "invitacion",
  "verificar",
  "solicitar-verificacion",
];

export default async function Page({
  params,
}: {
  params: Promise<{ accion: string }>;
}) {
  const { accion } = await params;
  if (!actions.includes(accion)) notFound();
  return <AccountLink kind={accion as LinkKind} />;
}
