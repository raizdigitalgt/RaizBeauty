import { CalendarDays } from "lucide-react";
import Image from "next/image";
import { notFound } from "next/navigation";
import { Brand, Empty } from "@/components/common";

export default async function Page({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const endpoint = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
  const result = await fetch(
    endpoint + "/api/v1/public/businesses/" + encodeURIComponent(slug),
    { cache: "no-store" },
  );
  if (result.status === 404) notFound();
  if (!result.ok) throw new Error("No se pudo consultar el negocio.");
  const business: { name: string; logo_url: string | null } =
    await result.json();
  return (
    <main className="center-screen">
      <section className="panel account-link">
        <Brand />
        {business.logo_url && (
          <Image
            src={business.logo_url}
            alt=""
            width={56}
            height={56}
            unoptimized
            referrerPolicy="no-referrer"
          />
        )}
        <h1>{business.name}</h1>
        <Empty
          title="Reservas en línea próximamente"
          icon={<CalendarDays size={20} />}
        />
      </section>
    </main>
  );
}
