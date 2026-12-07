import { expect, test } from "@playwright/test";

test("recupera una cita de otra sesión en vivo y modifica su duración", async ({
  page,
  browser,
  baseURL,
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
  const ids = await page.evaluate(async () => {
    const write = async (path: string, body: unknown, method = "POST") => {
      const response = await fetch("/api/v1/tenant/" + path, {
        method,
        headers: { "X-Raiz-Request": "1", "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!response.ok)
        throw new Error("Error al preparar " + path + " " + response.status);
      return response.json();
    };
    const data = await fetch("/api/v1/tenant/branches").then((result) =>
      result.json(),
    );
    const branch = data.items.find(
      (item: { name: string }) => item.name === "Bella Studio Centro",
    ).id;
    const category = await write("service-categories", {
      name: "Categoría de sincronización",
    });
    const service = await write("services", {
      code: "P41-LIVE",
      name: "Servicio en vivo",
      category_id: category.id,
      duration: 45,
    });
    const shift = { weekday: 0, start: "09:00", end: "18:00" };
    await write(
      "branches/" + branch + "/business-hours",
      { shifts: [shift] },
      "PUT",
    );
    const person = await write("specialists", {
      name: "Profesional en vivo",
      code: "P41-LIVE",
      branches: [branch],
      shifts: [{ ...shift, branch_id: branch }],
      assignments: [{ service_id: service.id }],
    });
    return { service: service.id, person: person.id, branch };
  });
  await page.goto("/app/agenda");
  await page.getByLabel("Fecha", { exact: true }).fill("2035-07-02");
  await expect(page.getByText("Conectado", { exact: true })).toBeVisible({
    timeout: 15000,
  });
  const other = await browser.newContext({ baseURL });
  try {
    const writer = await other.newPage();
    await writer.goto("/acceso");
    await writer
      .getByLabel("Correo o nombre de usuario")
      .fill("propietario.bella-studio");
    await writer
      .getByLabel("Contraseña", { exact: true })
      .fill(process.env.RAIZ_E2E_PASSWORD!);
    await writer.getByRole("button", { name: "Iniciar sesión" }).click();
    await writer
      .getByRole("button", { name: "Bella Studio", exact: true })
      .click();
    await expect(writer).toHaveURL(/\/app$/);
    await writer.evaluate(async (ids) => {
      const result = await fetch("/api/v1/tenant/appointments", {
        method: "POST",
        headers: {
          "X-Raiz-Request": "1",
          "Content-Type": "application/json",
          "Idempotency-Key": "playwright-phase-41",
        },
        body: JSON.stringify({
          branch_id: ids.branch,
          start: "2035-07-02T16:00:00Z",
          services: [{ service_id: ids.service, specialist_id: ids.person }],
          customer: { name: "Cliente en vivo" },
        }),
      });
      if (!result.ok) throw new Error("Error al registrar " + result.status);
    }, ids);
  } finally {
    await other.close();
  }
  await expect(page.getByText("Cliente en vivo", { exact: true })).toBeVisible({
    timeout: 10000,
  });
  const handle = page.getByRole("slider", {
    name: "Redimensionar Servicio en vivo",
  });
  await handle.focus();
  await handle.press("ArrowRight");
  await expect(page.getByText(/45 → 46 min/)).toBeVisible();
  await page.getByRole("button", { name: "Confirmar duración" }).click();
  await expect(
    page.getByText("Duración actualizada", { exact: true }),
  ).toBeVisible();
  await expect(handle).toHaveValue("46");
  await page.context().setOffline(true);
  await expect(page.getByText("Sin conexión", { exact: true })).toBeVisible();
  await page.context().setOffline(false);
  await expect(page.getByText("Conectado", { exact: true })).toBeVisible({
    timeout: 15000,
  });

  await page.getByRole("button", { name: "Nueva cita" }).click();
  const form = page.getByRole("dialog", { name: "Nueva cita" });
  await form.getByLabel("Registrar cliente nuevo").check();
  await form.getByLabel("Nombre del cliente").fill("Serie de prueba");
  await form.getByLabel("Buscar servicio").fill("Servicio en vivo");
  await form
    .getByRole("button", { name: "Servicio en vivo", exact: true })
    .click();
  await form.getByLabel("Fecha", { exact: true }).fill("2035-07-09");
  await form.getByLabel("Desde", { exact: true }).fill("11:00");
  await form.getByLabel("Frecuencia", { exact: true }).selectOption("WEEKLY");
  await form.getByLabel("Ocurrencias", { exact: true }).fill("2");
  await form.getByRole("button", { name: "Previsualizar serie" }).click();
  await expect(form.getByText(/2035-07-09 · Disponible/)).toBeVisible();
  await form.getByRole("button", { name: "Registrar serie" }).click();
  await expect(
    page
      .getByRole("dialog", { name: "Detalle de cita" })
      .getByText("Serie de prueba"),
  ).toBeVisible();
  await page.goto("/app/citas");
  await page.getByText("Series recurrentes", { exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Serie de prueba · 2 citas" }),
  ).toBeVisible();
});
