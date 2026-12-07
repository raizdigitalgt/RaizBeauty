import { CalendarDays } from "lucide-react";
import Image from "next/image";
import { notFound } from "next/navigation";
import { Brand, Empty } from "@/components/common";
import { appearanceTokens, type Appearance } from "@/lib/appearance";
import { PublicCatalog } from "@/features/operations/public-catalog";

export default async function Page({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const endpoint = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
  const [result, appearance] = await Promise.all([
    fetch(endpoint + "/api/v1/public/businesses/" + encodeURIComponent(slug), {
      cache: "no-store",
    }),
    fetch(endpoint + "/api/v1/public/appearance", { cache: "no-store" })
      .then((response) =>
        response.ok ? (response.json() as Promise<Appearance>) : undefined,
      )
      .catch(() => undefined),
  ]);
  if (result.status === 404) notFound();
  if (!result.ok) throw new Error("No se pudo consultar el negocio.");
  const business: {
    name: string;
    logo_url: string | null;
    primary_color: string;
    secondary_color: string;
    email: string;
    phone: string;
    address: string;
  } = await result.json();
  return (
    <main
      className="center-screen public-business-page"
      style={appearanceTokens(business.primary_color, business.secondary_color)}
    >
      <section className="panel account-link">
        <Brand
          name={appearance?.platform_name}
          company={appearance?.commercial_name}
          logo={appearance?.logo_url}
        />
        {business.logo_url && (
          <Image
            src={business.logo_url}
            alt=""
            width={56}
            height={56}
            className="branding-image"
            unoptimized
            referrerPolicy="no-referrer"
          />
        )}
        <h1>{business.name}</h1>
        <address className="muted">
          {[business.phone, business.email, business.address]
            .filter(Boolean)
            .join(" · ")}
        </address>
        <Empty
          title="Reservas en línea próximamente"
          icon={<CalendarDays size={20} />}
        />
      </section>
      <PublicCatalog endpoint={endpoint} slug={slug} />
    </main>
  );
}
