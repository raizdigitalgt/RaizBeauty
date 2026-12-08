import { expect, test, type Page } from "@playwright/test";

async function enter(page: Page, username: string) {
  await page.goto("/acceso");
  await page.getByLabel("Correo o nombre de usuario").fill(username);
  await page
    .getByLabel("Contraseña", { exact: true })
    .fill(process.env.RAIZ_E2E_PASSWORD!);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  const workspace = page.getByRole("button", {
    name: "Bella Studio",
    exact: true,
  });
  await expect(
    workspace.or(page.getByRole("link", { name: "Punto de venta" })).first(),
  ).toBeVisible();
  if (await workspace.isVisible()) await workspace.click();
  await expect(page).toHaveURL(/\/app$/);
}

test("cotiza variante, complemento y paquete y aplica un precio aprobado en otra sesión", async ({
  page,
  browser,
}) => {
  await enter(page, "propietario.bella-studio");
  await page.evaluate(async () => {
    async function send(path: string, body: object, method = "POST") {
      const response = await fetch("/api/v1/tenant/" + path, {
        method,
        headers: {
          "Content-Type": "application/json",
          "X-Raiz-Request": "1",
          "Idempotency-Key": crypto.randomUUID(),
        },
        body: JSON.stringify(body),
      });
      if (!response.ok) throw new Error(path + " " + (await response.text()));
      return response.json();
    }
    const category = await send("service-categories", {
      name: "Servicios personalizados 52",
    });
    const service = await send("services", {
      name: "Manicura configurable",
      code: "FIN52",
      price_minor: 10000,
      category_id: category.id,
    });
    await send(`services/${service.id}/variants`, {
      code: "LARGA",
      name: "Larga",
      price_minor: 15000,
      duration: 45,
    });
    const addon = await send("service-addons", {
      name: "Decoración 52",
      price_minor: 500,
      duration: 5,
      max_quantity: 2,
    });
    await send(`services/${service.id}/addons`, [addon.id], "PUT");
    await send("service-packages", {
      name: "Paquete configurable 52",
      price_minor: 12001,
      items: [{ service_id: service.id, variant_codes: ["LARGA"] }],
    });
  });
  await page.goto("/app/pos");
  await page.getByRole("button", { name: /Manicura configurable/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Variante").selectOption("LARGA");
  await dialog.getByLabel("Cantidad de Decoración 52").fill("2");
  await dialog.getByRole("button", { name: "Calcular precio" }).click();
  await expect(dialog.getByRole("status")).toContainText("160");
  await dialog.getByRole("button", { name: "Guardar concepto" }).click();
  await page.getByRole("button", { name: /Paquete configurable 52/ }).click();
  await dialog.getByRole("button", { name: "Guardar concepto" }).click();
  await page.getByRole("button", { name: "Crear cuenta" }).click();
  await page.getByText("Cambio extraordinario de precio").click();
  await page
    .getByRole("combobox", { name: /^Concepto/ })
    .selectOption({ index: 1 });
  await page.getByLabel("Nuevo precio unitario").fill("175");
  await page
    .getByLabel("Motivo del cambio de precio")
    .fill("Precio personalizado de prueba");
  await page
    .getByRole("button", { name: "Solicitar cambio de precio" })
    .click();
  await expect(page.getByText("Solicitud PRICE · Pendiente")).toBeVisible();
  const supervisor = await browser.newPage();
  try {
    await enter(supervisor, "admin.bella-studio");
    await supervisor.goto("/app/autorizaciones");
    await supervisor
      .getByLabel("Motivo de la decisión")
      .fill("Revisión por otra sesión");
    await supervisor
      .getByRole("button", { name: "Aprobar", exact: true })
      .click();
    await expect(
      supervisor.getByText(/Cambio de precio · Aprobada/),
    ).toBeVisible();
  } finally {
    await supervisor.close();
  }
  await expect(
    page.getByRole("button", { name: "Aplicar precio autorizado" }),
  ).toBeEnabled({ timeout: 15000 });
  await page.getByRole("button", { name: "Aplicar precio autorizado" }).click();
  await expect(page.getByText("Solicitud PRICE · Aplicada")).toBeVisible();
  await expect(page.getByText(/Saldo.*295/)).toBeVisible();
});

test("congela un arqueo y finaliza el cierre tras una aprobación independiente", async ({
  page,
  browser,
}) => {
  await enter(page, "propietario.bella-studio");
  await page.goto("/app/caja");
  await page.getByLabel("Nombre de la caja").fill("Caja revisión 52");
  await page.getByRole("button", { name: "Crear caja", exact: true }).click();
  await page
    .getByLabel("Caja", { exact: true })
    .selectOption({ label: "Caja revisión 52" });
  await page.getByLabel("Importe de efectivo").fill("50");
  await page.getByRole("button", { name: "Abrir caja", exact: true }).click();
  await expect(page.getByLabel("Sesión de caja")).toBeVisible();
  const session = page.getByLabel("Sesión de caja");
  const option = await session
    .getByRole("option", { name: /Caja revisión 52/ })
    .getAttribute("value");
  await session.selectOption(option!);
  await page.getByLabel("Importe de efectivo").fill("45");
  await page.getByLabel("Observaciones").fill("Diferencia de la jornada");
  page.on("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Cerrar caja", exact: true }).click();
  await expect(
    page.getByText("Caja pendiente de aprobación", { exact: true }),
  ).toBeVisible();
  const supervisor = await browser.newPage();
  try {
    await enter(supervisor, "admin.bella-studio");
    await supervisor.goto("/app/autorizaciones");
    await supervisor
      .getByLabel("Motivo de la decisión")
      .fill("Arqueo revisado por administración");
    const card = supervisor
      .getByRole("article")
      .filter({ hasText: "Diferencia de caja" });
    await card.getByRole("button", { name: "Aprobar", exact: true }).click();
    await expect(card).toContainText("Aprobada");
  } finally {
    await supervisor.close();
  }
  await expect(
    page.getByRole("button", { name: "Finalizar cierre autorizado" }),
  ).toBeEnabled({ timeout: 15000 });
  await page
    .getByRole("button", { name: "Finalizar cierre autorizado" })
    .click();
  await expect(
    page.getByText("Caja pendiente de aprobación", { exact: true }),
  ).toHaveCount(0);
});
