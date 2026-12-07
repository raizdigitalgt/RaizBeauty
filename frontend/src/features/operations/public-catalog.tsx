import Image from "next/image";

type Catalog = {
  currency: string;
  description: string;
  portal_text: string;
  items: {
    id: string;
    name: string;
    category: string;
    summary: string;
    price_type: string;
    price_minor: number | null;
    duration: number;
    images: string[];
    variants: {
      name: string;
      duration: number | null;
      price_minor: number | null;
    }[];
    offers: {
      branch_id: string;
      name: string;
      duration: number;
      price_minor: number | null;
    }[];
  }[];
};
type Specialist = {
  id: string;
  name: string;
  biography: string;
  specialties: string[];
  images: string[];
};
type Branch = {
  id: string;
  name: string;
  address: string;
  phone: string;
  hours: { weekday: number; start: string; end: string }[];
};
type Album = {
  name: string;
  items: { title: string; image: string; description: string }[];
};
const days = [
  "Lunes",
  "Martes",
  "Miércoles",
  "Jueves",
  "Viernes",
  "Sábado",
  "Domingo",
];

async function load<T>(endpoint: string, path: string) {
  const response = await fetch(endpoint + path, { cache: "no-store" }).catch(
    () => null,
  );
  return response?.ok ? (response.json() as Promise<T>) : undefined;
}

function Photo({ src, alt }: { src: string; alt: string }) {
  return (
    <Image
      src={src}
      alt={alt}
      width={240}
      height={150}
      className="public-operation-image"
      unoptimized
      referrerPolicy="no-referrer"
    />
  );
}

export async function PublicCatalog({
  endpoint,
  slug,
}: {
  endpoint: string;
  slug: string;
}) {
  const url =
    endpoint + "/api/v1/public/businesses/" + encodeURIComponent(slug);
  const [catalog, staff, branches, albums] = await Promise.all([
    load<Catalog>(url, "/services"),
    load<Specialist[]>(url, "/specialists"),
    load<Branch[]>(url, "/branches"),
    load<Album[]>(url, "/gallery"),
  ]);
  if (!catalog) return null;
  const price = (value: number) =>
    new Intl.NumberFormat("es-GT", {
      style: "currency",
      currency: catalog.currency,
    }).format(value / 100);
  const categories = Array.from(
    new Set(catalog.items.map((row) => row.category)),
  );
  return (
    <div className="public-operation">
      {(catalog.description || catalog.portal_text) && (
        <section className="panel padded">
          <p>{catalog.description}</p>
          <p>{catalog.portal_text}</p>
        </section>
      )}
      {categories.map((category) => (
        <section key={category} className="commercial-stack">
          <h2>{category}</h2>
          <div className="summary-grid">
            {catalog.items
              .filter((row) => row.category === category)
              .map((row) => (
                <article key={row.id} className="panel padded commercial-stack">
                  {row.images[0] && <Photo src={row.images[0]} alt="" />}
                  <h3>{row.name}</h3>
                  <p>{row.summary}</p>
                  <p>
                    {row.price_minor === null
                      ? row.price_type === "QUOTE"
                        ? "Cotización"
                        : "Precio variable"
                      : (row.price_type === "FROM" ? "Desde " : "") +
                        price(row.price_minor)}{" "}
                    · {row.duration} min
                  </p>
                  {!!row.variants.length && (
                    <ul>
                      {row.variants.map((variant) => (
                        <li key={variant.name}>
                          {variant.name}
                          {variant.price_minor !== null
                            ? " · " + price(variant.price_minor)
                            : ""}
                          {variant.duration
                            ? " · " + variant.duration + " min"
                            : ""}
                        </li>
                      ))}
                    </ul>
                  )}
                  <details>
                    <summary>Sucursales</summary>
                    <ul>
                      {row.offers.map((offer) => (
                        <li key={offer.branch_id}>
                          {offer.name} · {offer.duration} min{" "}
                          {offer.price_minor !== null
                            ? " · " +
                              (row.price_type === "FROM" ? "Desde " : "") +
                              price(offer.price_minor)
                            : ""}
                        </li>
                      ))}
                    </ul>
                  </details>
                </article>
              ))}
          </div>
        </section>
      ))}
      {staff && staff.length > 0 && (
        <section>
          <h2>Especialistas</h2>
          <div className="summary-grid">
            {staff.map((row) => (
              <article key={row.id} className="panel padded">
                {row.images[0] && <Photo src={row.images[0]} alt="" />}
                <h3>{row.name}</h3>
                <p>{row.biography}</p>
                <p>{row.specialties.join(" · ")}</p>
              </article>
            ))}
          </div>
        </section>
      )}
      {branches && branches.length > 0 && (
        <section>
          <h2>Sucursales y horarios</h2>
          <div className="summary-grid">
            {branches.map((row) => (
              <article key={row.id} className="panel padded">
                <h3>{row.name}</h3>
                <address>
                  {row.address} · {row.phone}
                </address>
                <ul>
                  {row.hours.map((item, index) => (
                    <li key={index}>
                      {days[item.weekday]} · {item.start.slice(0, 5)}–
                      {item.end.slice(0, 5)}
                    </li>
                  ))}
                </ul>
              </article>
            ))}
          </div>
        </section>
      )}
      {albums
        ?.filter((album) => album.items.length)
        .map((album) => (
          <section key={album.name}>
            <h2>{album.name}</h2>
            <div className="summary-grid">
              {album.items.map((item) => (
                <figure key={item.image} className="panel padded">
                  <Photo src={item.image} alt={item.title} />
                  <figcaption>
                    {item.title} {item.description}
                  </figcaption>
                </figure>
              ))}
            </div>
          </section>
        ))}
    </div>
  );
}
