import { expect, test } from "@playwright/test";

test("cobra una venta mixta, emite comprobante y conserva la diferencia de caja", async ({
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
  await page.evaluate(async () => {
    const branches = await fetch("/api/v1/tenant/branches").then((response) =>
      response.json(),
    );
    const branch = branches.items.find(
      (row: { name: string }) => row.name === "Bella Studio Centro",
    ).id;
    async function send(path: string, value: object) {
      const response = await fetch("/api/v1/tenant/" + path, {
        method: "POST",
        headers: { "X-Raiz-Request": "1", "Content-Type": "application/json" },
        body: JSON.stringify(value),
      });
      if (!response.ok) throw new Error(path + " " + response.status);
      return response.json();
    }
    const category = await send("service-categories", {
      name: "Servicios de caja",
    });
    await send("services", {
      name: "Servicio de caja",
      code: "P5-E2E",
      category_id: category.id,
      price_minor: 7500,
    });
    await send("pos/products", {
      code: "PROD5",
      sku: "PROD5",
      name: "Producto de caja",
      price_minor: 2500,
      branches: [branch],
    });
    await send("cash-registers", {
      code: "E2E5",
      name: "Caja de venta mixta",
      branch_id: branch,
    });
  });
  page.on("dialog", (dialog) => dialog.accept());
  await page.goto("/app/caja");
  await page
    .getByLabel("Caja", { exact: true })
    .selectOption({ label: "Caja de venta mixta" });
  await page.getByLabel("Importe de efectivo").fill("20");
  await page.getByRole("button", { name: "Abrir caja", exact: true }).click();
  await expect(page.getByLabel("Sesión de caja")).toBeVisible();
  await page.goto("/app/pos");
  await page.getByRole("button", { name: /Servicio de caja/ }).click();
  await page.getByRole("button", { name: /Producto de caja/ }).click();
  await page.getByRole("button", { name: "Crear cuenta" }).click();
  await page.getByLabel("Importe", { exact: true }).fill("40");
  await page.getByLabel("Efectivo entregado").fill("50");
  await page.getByRole("button", { name: "Añadir método de pago" }).click();
  await page.getByLabel("Importe", { exact: true }).nth(1).fill("60");
  await page.getByRole("button", { name: "Confirmar cobro" }).click();
  await expect(page.getByText(/Pagada · Saldo/)).toBeVisible();
  await expect(page.getByText(/Vuelto.*10/)).toBeVisible();
  await page.getByRole("button", { name: "Vista previa 80 mm" }).click();
  await expect(page.getByText(/Comprobante interno no fiscal/)).toBeVisible();
  const receipt = await page
    .getByRole("link", { name: "Descargar PDF" })
    .getAttribute("href");
  expect(
    (await page.request.get(receipt!)).headers()["content-type"],
  ).toContain("application/pdf");
  await page.goto("/app/caja");
  await page.getByLabel("Importe de efectivo").fill("59");
  await page.getByLabel("Observaciones").fill("Diferencia de prueba");
  await page.getByRole("button", { name: "Cerrar caja" }).click();
  await expect(page.getByText(/Diferencia.*1\.00/)).toBeVisible();
});
