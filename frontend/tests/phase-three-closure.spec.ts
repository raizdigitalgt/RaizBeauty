import { expect, test, type Page } from "@playwright/test";

async function enter(page: Page) {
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
}
const fixture = (page: Page) =>
  page.evaluate(async () => {
    const branch = await fetch("/api/v1/tenant/branches").then((r) => r.json());
    const result = await fetch("/api/v1/tenant/specialists", {
      method: "POST",
      headers: { "X-Raiz-Request": "1", "Content-Type": "application/json" },
      body: JSON.stringify({
        name: "Estilista para plantilla",
        code: "ESP31",
        branches: [branch.items[0].id],
      }),
    });
    return result.status;
  });
test("crea una plantilla con descanso, la aplica y copia un día desde el calendario", async ({
  page,
}) => {
  await enter(page);
  expect(await fixture(page)).toBe(201);
  await page.goto("/app/plantillas-horarios");
  await page.getByRole("button", { name: "Nueva plantilla semanal" }).click();
  const editor = page.getByRole("dialog", { name: "Nueva plantilla semanal" });
  await editor.getByLabel("Nombre").fill("Jornada con pausa");
  await editor.getByRole("button", { name: "Añadir descanso" }).click();
  await editor.getByRole("button", { name: "Guardar plantilla" }).click();
  await expect(editor).toBeHidden();
  await page.goto("/app/horarios");
  await page
    .getByRole("button", { name: "Aplicar o copiar horarios", exact: true })
    .click();
  const batch = page.getByRole("dialog", { name: "Aplicar o copiar horarios" });
  await batch
    .getByRole("combobox", { name: "Plantilla", exact: true })
    .selectOption({ label: "Jornada con pausa" });
  await batch
    .getByRole("combobox", { name: "Sucursal de destino" })
    .selectOption({ label: "Bella Studio Centro" });
  await batch
    .getByRole("checkbox", { name: "Estilista para plantilla" })
    .check();
  await batch.getByLabel("Fecha inicial").fill("2035-07-02");
  await batch.getByLabel("Fecha final").fill("2035-07-08");
  await batch.getByRole("button", { name: "Ver vista previa" }).click();
  await expect(
    batch.getByText("0 turnos afectados", { exact: false }),
  ).toBeVisible();
  await batch.getByRole("button", { name: "Confirmar cambios" }).click();
  await expect(batch).toBeHidden();
  await page
    .getByRole("button", { name: "Aplicar o copiar horarios", exact: true })
    .click();
  await batch
    .getByRole("combobox", { name: "Origen", exact: true })
    .selectOption("EMPLOYEE");
  await batch
    .getByRole("combobox", { name: "Empleado de origen" })
    .selectOption({ label: "Estilista para plantilla" });
  await batch
    .getByRole("combobox", { name: "Sucursal de origen" })
    .selectOption({ label: "Bella Studio Centro" });
  await batch.getByLabel("Lunes de origen").fill("2035-07-02");
  await batch
    .getByRole("combobox", { name: "Día de origen" })
    .selectOption("0");
  await batch.getByRole("checkbox", { name: "Miércoles" }).check();
  await batch
    .getByRole("combobox", { name: "Sucursal de destino" })
    .selectOption({ label: "Bella Studio Centro" });
  await batch
    .getByRole("checkbox", { name: "Estilista para plantilla" })
    .check();
  await batch.getByLabel("Fecha inicial").fill("2035-07-09");
  await batch.getByLabel("Fecha final").fill("2035-07-15");
  await batch.getByRole("button", { name: "Ver vista previa" }).click();
  await expect(
    batch.getByText("Miércoles · 09:00", { exact: false }),
  ).toBeVisible();
  await batch.getByRole("button", { name: "Confirmar cambios" }).click();
  await expect(batch).toBeHidden();
});

test("administra un catálogo y filtra clientes desde móvil", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await enter(page);
  await page.getByRole("button", { name: "Abrir menú" }).click();
  await page
    .getByRole("dialog", { name: "Menú principal" })
    .getByRole("link", { name: "Catálogos operativos" })
    .click();
  await page.getByRole("button", { name: "Orígenes de clientes" }).click();
  await page
    .getByRole("button", { name: "Nuevo elemento de catálogo" })
    .click();
  const editor = page.getByRole("dialog", {
    name: "Nuevo elemento de catálogo",
  });
  await editor.getByLabel("Nombre", { exact: true }).fill("Red local");
  await editor.getByLabel("Código", { exact: true }).fill("REDLOCAL");
  await editor.getByRole("button", { name: "Confirmar" }).click();
  await expect(editor).toBeHidden();
  const status = await page.evaluate(async () => {
    const source = await fetch(
      "/api/v1/tenant/operational-catalogs/customer-origins",
    ).then((r) => r.json());
    const origin = source.items.find(
      (entry: { code: string }) => entry.code === "REDLOCAL",
    );
    const headers = {
      "X-Raiz-Request": "1",
      "Content-Type": "application/json",
    };
    const result = await fetch("/api/v1/tenant/customers", {
      method: "POST",
      headers,
      body: JSON.stringify({
        name: "Cliente de red local",
        code: "RED31",
        origin_id: origin.id,
      }),
    });
    const other = await fetch("/api/v1/tenant/customers", {
      method: "POST",
      headers,
      body: JSON.stringify({ name: "Cliente sin origen", code: "SIN31" }),
    });
    return [result.status, other.status];
  });
  expect(status).toEqual([201, 201]);
  await page.goto("/app/clientes");
  await page
    .getByRole("combobox", { name: "Origen", exact: true })
    .selectOption({ label: "Red local" });
  await expect(
    page.getByText("Cliente de red local", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Cliente sin origen", { exact: true }),
  ).toHaveCount(0);
});

test("asigna un servicio desde la matriz y consulta capacidad en disponibilidad preliminar", async ({
  page,
}) => {
  await enter(page);
  const prepared = await page.evaluate(async () => {
    const headers = {
      "X-Raiz-Request": "1",
      "Content-Type": "application/json",
    };
    const send = (path: string, method: string, body?: unknown) =>
      fetch("/api/v1/tenant/" + path, {
        method,
        headers,
        body: body ? JSON.stringify(body) : undefined,
      }).then((r) => r.json());
    const branch = (await send("branches", "GET")).items[0];
    const category = await send("service-categories", "POST", {
      name: "Preparación de agenda",
    });
    const service = await send("services", "POST", {
      name: "Servicio de capacidad",
      code: "CAP31",
      category_id: category.id,
      duration: 45,
    });
    const employee = await send("specialists", "POST", {
      name: "Especialista de capacidad",
      code: "CAPEMP",
      branches: [branch.id],
      shifts: [
        { weekday: 0, branch_id: branch.id, start: "00:01", end: "23:59" },
      ],
    });
    const resource = await send("resources", "POST", {
      name: "Estación dual",
      code: "DUAL31",
      resource_type: "Mesa dual",
      capacity: 2,
      branch_id: branch.id,
    });
    await send("branches/" + branch.id + "/business-hours", "PUT", {
      shifts: [{ weekday: 0, start: "00:01", end: "23:59" }],
    });
    return Boolean(service.id && employee.id && resource.id);
  });
  expect(prepared).toBe(true);
  await page.goto("/app/especialistas");
  await page
    .getByRole("combobox", { name: "Servicio de la matriz" })
    .selectOption({ label: "Servicio de capacidad" });
  await page
    .getByRole("checkbox", { name: "Especialista de capacidad" })
    .check();
  await page.getByRole("button", { name: "Guardar asignaciones" }).click();
  await expect(
    page.getByRole("button", { name: "Guardar asignaciones" }),
  ).toBeDisabled();
  await page.goto("/app/servicios");
  const row = page.getByRole("row", { name: /Servicio de capacidad/ });
  await row
    .getByRole("button", { name: "Añadir requisito de capacidad" })
    .click();
  const requirement = page.getByRole("dialog", {
    name: "Añadir requisito de capacidad",
  });
  await requirement
    .getByRole("combobox", { name: "Sucursal", exact: true })
    .selectOption({ label: "Bella Studio Centro" });
  await requirement
    .getByRole("combobox", { name: "Recurso específico" })
    .selectOption({ label: "Estación dual" });
  await requirement.getByLabel("Unidades de capacidad").fill("2");
  await requirement.getByRole("button", { name: "Confirmar" }).click();
  await expect(requirement).toBeHidden();
  await page.goto("/app/horarios");
  await page
    .getByRole("button", { name: "Buscar especialistas compatibles" })
    .click();
  const request = page.getByRole("dialog", {
    name: "Buscar especialistas compatibles",
  });
  await request
    .getByRole("combobox", { name: "Servicio", exact: true })
    .selectOption({ label: "Servicio de capacidad" });
  await request
    .getByRole("combobox", { name: "Sucursal", exact: true })
    .selectOption({ label: "Bella Studio Centro" });
  await request.getByLabel("Inicio", { exact: true }).fill("2035-07-02T16:00");
  await request.getByLabel("Fin", { exact: true }).fill("2035-07-02T19:00");
  await request.getByRole("button", { name: "Confirmar" }).click();
  await expect(
    page
      .getByRole("region", { name: "Candidatos preliminares" })
      .getByText("Especialista de capacidad", { exact: false }),
  ).toBeVisible();
});
