import { expect, test, type Page } from "@playwright/test";

async function login(page: Page, username: string) {
  await page.goto("/acceso");
  await page.getByLabel("Correo o nombre de usuario").fill(username);
  await page
    .getByLabel("Contraseña", { exact: true })
    .fill(process.env.RAIZ_E2E_PASSWORD!);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  if (username === "propietario.bella-studio") {
    await page
      .getByRole("button", { name: "Bella Studio", exact: true })
      .click();
  }
  await expect(page).toHaveURL(/\/app$/);
}

test("abre inventario, vincula el producto POS y consulta existencias y Kardex", async ({
  page,
}) => {
  await login(page, "propietario.bella-studio");
  await page.evaluate(async () => {
    const result = await fetch("/api/v1/tenant/pos/products", {
      method: "POST",
      headers: { "X-Raiz-Request": "1", "Content-Type": "application/json" },
      body: JSON.stringify({
        code: "P6-E2E",
        sku: "P6-E2E",
        name: "Producto de inventario E2E",
        price_minor: 3000,
      }),
    });
    if (!result.ok) throw new Error(await result.text());
  });
  await page.goto("/app/inventario");
  await page
    .getByRole("button", { name: "Catálogo y almacenes", exact: true })
    .click();
  await page.getByRole("button", { name: "Almacén", exact: true }).click();
  const warehouse = page.getByRole("dialog", { name: "Registrar almacén" });
  await warehouse.getByLabel("Código").fill("P6-E2E");
  await warehouse.getByLabel("Nombre").fill("Almacén E2E");
  await warehouse.getByLabel("Tipo").selectOption("PRIMARY");
  await warehouse.getByRole("button", { name: "Confirmar" }).click();
  await expect(warehouse).toBeHidden();

  await page
    .getByRole("button", { name: "Entrada de catálogo", exact: true })
    .click();
  const unit = page.getByRole("dialog", {
    name: "Registrar unidad, categoría o marca",
  });
  await unit.getByLabel("Tipo").selectOption("UNIT");
  await unit.getByLabel("Código").fill("P6-E2E");
  await unit.getByLabel("Nombre").fill("Unidad E2E");
  await unit.getByRole("button", { name: "Confirmar" }).click();
  await expect(unit).toBeHidden();

  await page.getByRole("button", { name: "Producto", exact: true }).click();
  const item = page.getByRole("dialog", {
    name: "Vincular producto al inventario",
  });
  await item
    .getByLabel("Producto del POS")
    .selectOption({ label: "Producto de inventario E2E" });
  await item.getByLabel("Unidad base").selectOption({ label: "Unidad E2E" });
  await item.getByRole("button", { name: "Confirmar" }).click();
  await expect(item).toBeHidden();

  await page
    .getByRole("button", { name: "Registrar apertura", exact: true })
    .click();
  const draft = page.getByRole("dialog", { name: "Registrar apertura" });
  await draft
    .getByLabel("Motivo o referencia de verificación")
    .fill("Conteo E2E documentado");
  await draft.getByRole("button", { name: "Agregar línea" }).click();
  await draft
    .getByRole("combobox", { name: "Almacén", exact: true })
    .selectOption({ label: "Almacén E2E" });
  await draft
    .getByLabel("Producto o insumo")
    .selectOption({ label: "Producto de inventario E2E" });
  await draft.getByLabel("Cantidad", { exact: true }).fill("2");
  await draft.getByLabel("Costo total de la línea").fill("10.50");
  await draft.getByRole("button", { name: "Confirmar", exact: true }).click();
  await expect(draft).toBeHidden();
  await page
    .getByRole("button", { name: "Confirmar apertura", exact: true })
    .click();
  const approval = page.getByRole("dialog", { name: "Confirmar apertura" });
  await approval
    .getByLabel("Motivo o referencia de verificación")
    .fill("Stock verificado");
  await approval
    .getByRole("button", { name: "Confirmar", exact: true })
    .click();
  await expect(approval).toBeHidden();
  await expect(
    page.getByText("Apertura confirmada", { exact: false }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Existencias", exact: true }).click();
  await expect(
    page.getByText("Físico 2 · Disponible 2", { exact: false }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Kardex", exact: true }).click();
  await expect(
    page.getByText(/Apertura · Producto de inventario E2E/),
  ).toBeVisible();

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(
    page.getByRole("heading", { name: "Kardex", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Reportes", exact: true }).click();
  const cutoff = await page.evaluate(() => {
    const instant = new Date(Date.now() + 60_000);
    return new Date(instant.getTime() - instant.getTimezoneOffset() * 60_000)
      .toISOString()
      .slice(0, 16);
  });
  await page.getByLabel("Fecha de corte, hora del dispositivo").fill(cutoff);
  await page.getByRole("button", { name: "Consultar reporte" }).click();
  await expect(page.getByText(/Saldo 2 Unidad E2E/)).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "XLSX" }).click();
  expect((await download).suggestedFilename()).toBe("historical.xlsx");

  await page
    .getByRole("button", { name: "Transferencias y conteos", exact: true })
    .click();
  await page.getByRole("button", { name: "Conteo ciego", exact: true }).click();
  const plan = page.getByRole("dialog", { name: "Preparar conteo ciego" });
  await plan
    .getByRole("combobox", { name: "Almacén", exact: true })
    .selectOption({ label: "Almacén E2E" });
  await plan
    .getByRole("combobox", { name: "Producto o insumo" })
    .selectOption({ label: "Producto de inventario E2E" });
  await plan
    .getByLabel("Motivo o referencia de verificación")
    .fill("Conteo ciego de prueba");
  await expect(plan.getByLabel("Cantidad contada")).toHaveCount(0);
  await plan.getByRole("button", { name: "Confirmar", exact: true }).click();
  await expect(plan).toBeHidden();
  await page.getByRole("button", { name: "Guardar lecturas" }).click();
  const reading = page.getByRole("dialog", {
    name: "Guardar lectura de conteo",
  });
  await reading.getByLabel("Cantidad contada").fill("2");
  await reading
    .getByLabel("Motivo o referencia de verificación")
    .fill("Dos unidades observadas");
  await reading.getByRole("button", { name: "Confirmar", exact: true }).click();
  await expect(reading).toBeHidden();
  await expect(page.getByText("Diferencia", { exact: false })).toHaveCount(0);
});

test("recepción del salón carece de permisos de inventario", async ({
  page,
}) => {
  await login(page, "recepcion.bella-studio");
  const result = await page.request.get("/api/v1/tenant/inventory/catalog");
  expect(result.status()).toBe(403);
  await expect(
    page.getByRole("link", { name: "Inventario", exact: true }),
  ).toHaveCount(0);
});
