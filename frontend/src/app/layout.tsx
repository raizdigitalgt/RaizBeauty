import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Providers } from "@/providers/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Raíz Beauty", template: "%s · Raíz Beauty" },
  description: "La belleza de tener todo bajo control.",
  referrer: "no-referrer",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="es-GT">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
