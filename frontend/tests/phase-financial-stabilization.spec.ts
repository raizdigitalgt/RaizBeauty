import { expect, test } from "@playwright/test";

test("muestra el saldo histórico y confirma una transferencia desde Finanzas", async ({
  page,
}) => {
  await page.goto("/acceso");
  await page
    .getByLabel("Correo o nombre de usuario")
    .fill("propietario.bella-studio");
  await page
    .getByLabel("Contraseña", { exact: true })
    .fill(process.env.RAIZ_E2E_PASSWORD!);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await page.getByRole("button", { name: "Bella Studio", exact: true }).click();
  await expect(page).toHaveURL(/\/app$/);
  const fixture = await page.evaluate(async () => {
    async function send(path: string, data?: object, method = "POST") {
      const response = await fetch(
        "/api/v1/tenant/" + path,
        data
          ? {
              method,
              headers: {
                "X-Raiz-Request": "1",
                "Content-Type": "application/json",
                "Idempotency-Key": crypto.randomUUID(),
              },
              body: JSON.stringify(data),
            }
          : undefined,
      );
      if (!response.ok) throw new Error(path + " " + (await response.text()));
      return response.json();
    }
    const branches = await send("branches");
    const branch = branches.items.find(
      (item: { name: string }) => item.name === "Bella Studio Centro",
    );
    const category = await send("service-categories", {
      name: "Finanzas de prueba",
    });
    const service = await send("services", {
      name: "Servicio financiado",
      code: "FIN-51",
      price_minor: 7500,
      category_id: category.id,
    });
    const customer = await send("customers", {
      name: "Cliente estado de cuenta",
      code: "FIN-51",
      branch_id: branch.id,
    });
    await send("pos/settings", { credit_enabled: true }, "PUT");
    await send("payment-methods", {
      code: "BANCO-E2E",
      name: "Banco de prueba",
      kind: "TRANSFER",
      requires_confirmation: true,
    });
    const sale = await send("sales", {
      branch_id: branch.id,
      customer_id: customer.id,
      lines: [{ service_id: service.id }],
    });
    const today = new Date();
    const date = (day: Date) =>
      new Intl.DateTimeFormat("sv-SE", {
        timeZone: "America/Guatemala",
      }).format(day);
    await send(`sales/${sale.id}/checkout`, {
      version: sale.version,
      credit_due: date(new Date(today.getTime() + 7 * 86400000)),
      payments: [
        { method: "BANCO-E2E", amount_minor: 2500, reference: "BANCO-51" },
      ],
    });
    return {
      branch: branch.id,
      customer: customer.id,
      code: sale.code,
      today: date(today),
    };
  });
  await page.goto("/app/cuentas-por-cobrar");
  await expect(
    page.getByRole("heading", { name: "Antigüedad de cuentas por cobrar" }),
  ).toBeVisible();
  await expect(page.getByText("Cliente estado de cuenta").last()).toBeVisible();
  const pdf = await page.request.get(
    `/api/v1/tenant/customers/${fixture.customer}/statement?branch_id=${fixture.branch}&start=${fixture.today}&end=${fixture.today}&format=pdf`,
  );
  expect(pdf.headers()["content-type"]).toContain("application/pdf");
  await page.goto("/app/finanzas");
  await expect(
    page.getByRole("heading", { name: "Dashboard financiero" }),
  ).toBeVisible();
  await expect(page.getByText("BANCO-51", { exact: false })).toBeVisible();
  await page
    .getByRole("button", { name: "Confirmar pago electrónico" })
    .click();
  await expect(
    page.getByText("Pago confirmado", { exact: true }),
  ).toBeVisible();
  await page.getByLabel("Estado del pago").selectOption("CONFIRMED");
  await expect(page.getByText("BANCO-51", { exact: false })).toBeVisible();
  await page.setViewportSize({ width: 820, height: 1180 });
  await page.goto("/app/pos");
  await expect(
    page.getByRole("heading", { name: "Punto de venta" }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(820);
});
