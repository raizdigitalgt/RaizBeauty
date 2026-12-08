import { expect, test } from "@playwright/test";

test("edita variante, complemento y cantidad después de crear la cuenta", async ({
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
    async function send(path: string, value: unknown, method = "POST") {
      const response = await fetch("/api/v1/tenant/" + path, {
        method,
        headers: { "Content-Type": "application/json", "X-Raiz-Request": "1" },
        body: JSON.stringify(value),
      });
      if (!response.ok) throw new Error(await response.text());
      return response.json();
    }
    const category = await send("service-categories", {
      name: "Edición de cuenta de prueba",
    });
    const service = await send("services", {
      name: "Servicio editable POS",
      code: "EDIT-52",
      price_minor: 5000,
      category_id: category.id,
    });
    await send(`services/${service.id}/variants`, {
      code: "EXTRA",
      name: "Extra",
      price_minor: 6500,
      duration: 45,
    });
    const addon = await send("service-addons", {
      name: "Adorno editable",
      price_minor: 500,
      max_quantity: 2,
    });
    await send(`services/${service.id}/addons`, [addon.id], "PUT");
  });
  await page.goto("/app/pos");
  await page.getByRole("button", { name: /Servicio editable POS/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Guardar concepto" }).click();
  await page.getByRole("button", { name: "Crear cuenta" }).click();
  await page
    .getByText("Editar conceptos de la cuenta", { exact: true })
    .click();
  await page
    .getByRole("button", { name: "Editar variante y complementos" })
    .click();
  await dialog.getByLabel("Variante").selectOption("EXTRA");
  await dialog.getByLabel("Cantidad de Adorno editable").fill("2");
  await dialog.getByRole("button", { name: "Guardar concepto" }).click();
  await page.getByLabel("Cantidad de Servicio editable POS").fill("2");
  await page
    .getByRole("button", { name: "Guardar edición de la cuenta" })
    .click();
  await expect(page.getByText(/Saldo.*150\.00/)).toBeVisible();
  await page
    .getByText("Editar conceptos de la cuenta", { exact: true })
    .click();
  await page
    .getByRole("button", { name: "Editar variante y complementos" })
    .click();
  await dialog.getByLabel("Cantidad de Adorno editable").fill("0");
  await dialog.getByRole("button", { name: "Guardar concepto" }).click();
  await page
    .getByRole("button", { name: "Guardar edición de la cuenta" })
    .click();
  await expect(page.getByText(/Saldo.*130\.00/)).toBeVisible();
});

test("corrige la referencia conciliada mediante aprobación independiente", async ({
  page,
  browser,
}) => {
  async function enter(contextPage: typeof page, account: string) {
    await contextPage.goto("/acceso");
    await contextPage.getByLabel("Correo o nombre de usuario").fill(account);
    await contextPage
      .getByLabel("Contraseña", { exact: true })
      .fill(process.env.RAIZ_E2E_PASSWORD!);
    await contextPage.getByRole("button", { name: "Iniciar sesión" }).click();
    const selected = contextPage.getByRole("button", {
      name: "Bella Studio",
      exact: true,
    });
    await expect(
      selected
        .or(contextPage.getByRole("link", { name: "Punto de venta" }))
        .first(),
    ).toBeVisible();
    if (await selected.isVisible()) await selected.click();
    await expect(contextPage).toHaveURL(/\/app$/);
  }
  await enter(page, "propietario.bella-studio");
  const sale = await page.evaluate(async () => {
    async function api(path: string, value?: object) {
      const response = await fetch(
        "/api/v1/tenant/" + path,
        value
          ? {
              method: "POST",
              headers: {
                "Content-Type": "application/json",
                "X-Raiz-Request": "1",
                "Idempotency-Key": crypto.randomUUID(),
              },
              body: JSON.stringify(value),
            }
          : undefined,
      );
      if (!response.ok) throw new Error(await response.text());
      return response.json();
    }
    const branch = (await api("branches")).items.find(
      (item: { name: string }) => item.name === "Bella Studio Centro",
    );
    const category = await api("service-categories", {
      name: "Correcciones de prueba",
    });
    const service = await api("services", {
      name: "Tratamiento corregido",
      code: "CORRECCION-52",
      price_minor: 5000,
      category_id: category.id,
    });
    const created = await api("sales", {
      branch_id: branch.id,
      lines: [{ service_id: service.id }],
    });
    await api(`sales/${created.id}/checkout`, {
      version: 1,
      partial: true,
      payments: [
        { method: "TRANSFER", amount_minor: 2000, reference: "ORIGINAL-52" },
      ],
    });
    return created.id;
  });
  await page.goto("/app/ventas?venta=" + sale);
  const title = "Correcciones de asignación y conciliación";
  await page.getByText(title, { exact: true }).click();
  await page
    .getByRole("combobox", { name: /^Registro de origen/ })
    .selectOption({ index: 1 });
  await page.getByLabel("Nueva referencia").fill("CORREGIDA-52");
  await page
    .getByLabel("Motivo de la corrección")
    .fill("Datos verificados en comprobante");
  await page.getByRole("button", { name: "Solicitar corrección" }).click();
  await expect(
    page.getByText("Corrección enviada a autorización"),
  ).toBeVisible();
  const supervisor = await browser.newPage();
  try {
    await enter(supervisor, "admin.bella-studio");
    await supervisor.goto("/app/autorizaciones");
    await supervisor
      .getByLabel("Motivo de la decisión")
      .fill("Validación documental independiente");
    const card = supervisor
      .getByRole("article")
      .filter({ hasText: "CORREGIDA-52" });
    await card.getByRole("button", { name: "Aprobar", exact: true }).click();
    await expect(card).toContainText("Aprobada");
  } finally {
    await supervisor.close();
  }
  const apply = page.getByRole("button", {
    name: "Aplicar corrección aprobada",
  });
  await expect(apply).toBeEnabled({ timeout: 15000 });
  await apply.click();
  await expect(
    page.getByRole("button", { name: "Aplicar corrección aprobada" }),
  ).toHaveCount(0);
  await page.getByText(title, { exact: true }).click();
  await expect(page.getByText(/PAYMENT_DOCUMENT.*CORREGIDA-52/)).toBeVisible();
});

test("aplica un tramo, conserva el saldo y muestra los orígenes de una devolución parcial", async ({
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
  const account = await page.evaluate(async () => {
    async function send(path: string, body?: object, method = "POST") {
      const response = await fetch(
        "/api/v1/tenant/" + path,
        body
          ? {
              method,
              headers: {
                "Content-Type": "application/json",
                "X-Raiz-Request": "1",
                "Idempotency-Key": crypto.randomUUID(),
              },
              body: JSON.stringify(body),
            }
          : undefined,
      );
      if (!response.ok) throw new Error(path + " " + (await response.text()));
      return response.json();
    }
    const branch = (await send("branches")).items.find(
      (item: { name: string }) => item.name === "Bella Studio Centro",
    );
    const category = await send("service-categories", {
      name: "Anticipos automatizados",
    });
    const service = await send("services", {
      name: "Servicio con anticipo 52",
      code: "ANTI-52",
      category_id: category.id,
      price_minor: 30000,
    });
    const shift = { weekday: 0, start: "09:00", end: "18:00" };
    await send(
      `branches/${branch.id}/business-hours`,
      { shifts: [shift] },
      "PUT",
    );
    const worker = await send("specialists", {
      name: "Especialista de anticipo",
      code: "ANTI-52",
      branches: [branch.id],
      shifts: [{ ...shift, branch_id: branch.id }],
      assignments: [{ service_id: service.id }],
    });
    const booking = await send("appointments", {
      branch_id: branch.id,
      start: "2030-07-01T15:00:00Z",
      services: [{ service_id: service.id, specialist_id: worker.id }],
      customer: { name: "Cliente anticipo 52", phone: "55555252" },
    });
    const path = "appointments/" + booking.id;
    const deposit = await send(path + "/deposits", {
      version: 1,
      amount_minor: 15000,
      method: "TRANSFER",
    });
    await send(`deposits/${deposit.id}/confirm`, { version: 2 });
    await send(path + "/check-in", { version: 3 });
    const step = (await send(path)).services[0].id;
    await send(`${path}/steps/${step}`, { version: 4, status: "IN_PROGRESS" });
    await send(`${path}/steps/${step}`, { version: 5, status: "COMPLETED" });
    await send(path + "/complete", { version: 6 });
    const sale = await send("sales/from-appointment/" + booking.id, {});
    await send(
      `sales/${sale.id}/reconcile-deposit?reason=Validado%20en%20comprobante`,
      { version: 1, deposit_id: deposit.id },
    );
    await send(
      `sales/${sale.id}`,
      {
        version: 1,
        lines: [{ service_id: service.id }],
        notes: "Concepto adicional",
      },
      "PATCH",
    );
    return sale.id;
  });
  await page.goto("/app/ventas?venta=" + account);
  await page.getByLabel("Importe parcial del anticipo").fill("10.00");
  await page.getByRole("button", { name: "Aplicar importe parcial" }).click();
  await expect(
    page.getByText(/Saldo disponible del anticipo.*140\.00/),
  ).toBeVisible();
  await page.evaluate(async (id) => {
    const response = await fetch(`/api/v1/tenant/sales/${id}/checkout`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Raiz-Request": "1",
        "Idempotency-Key": crypto.randomUUID(),
      },
      body: JSON.stringify({
        version: 3,
        payments: [{ method: "CARD", amount_minor: 59000 }],
      }),
    });
    if (!response.ok) throw new Error(await response.text());
  }, account);
  await page.reload();
  await page.getByText("Registrar devolución", { exact: true }).click();
  const panel = page
    .locator("details")
    .filter({ hasText: "Registrar devolución" });
  await panel.getByRole("spinbutton").first().fill("1");
  await panel
    .getByLabel("Motivo de devolución")
    .fill("Devolución parcial verificada");
  await panel
    .getByRole("combobox", { name: /Método de devolución/ })
    .selectOption("CARD");
  await panel
    .getByRole("button", { name: "Confirmar devolución manual" })
    .click();
  await expect(page.getByText(/Origen de devolución.*300/)).toBeVisible();
  await expect(page.getByText(/Pago.*300\.00/)).toBeVisible();
});
