"use client";

import { Brand, Empty } from "@/components/common";
import { Button } from "@/components/ui/button";

export default function BookingError({ reset }: { reset: () => void }) {
  return (
    <main className="center-screen">
      <section className="panel account-link">
        <Brand />
        <Empty title="El portal no está disponible en este momento" />
        <Button onClick={reset}>Volver a intentar</Button>
      </section>
    </main>
  );
}
