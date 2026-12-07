import { expect, test } from "@playwright/test";

test("crea una cita, atiende el servicio y conserva el historial desde la agenda", async ({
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
  const statuses = await page.evaluate(async () => {
    const request = (path: string, method: string, body?: unknown) =>
      fetch("/api/v1/tenant/" + path, {
        method,
        headers: { "X-Raiz-Request": "1", "Content-Type": "application/json" },
        body: body ? JSON.stringify(body) : undefined,
      });
    const branches = await request("branches", "GET").then((result) =>
      result.json(),
    );
    const branch = branches.items.find(
      (row: { name: string }) => row.name === "Bella Studio Centro",
    ).id;
    const category = await request("service-categories", "POST", {
      name: "Agenda pruebas",
    }).then((result) => result.json());
    const service = await request("services", "POST", {
      code: "P4-E2E",
      name: "Servicio E2E Agenda",
      category_id: category.id,
      price_minor: 9500,
      duration: 30,
    }).then((result) => result.json());
    const shift = { weekday: 0, start: "09:00", end: "18:00" };
    const branchSchedule = await request(
      "branches/" + branch + "/business-hours",
      "PUT",
      { shifts: [shift] },
    );
    const worker = await request("specialists", "POST", {
      code: "P4-E2E",
      name: "Profesional E2E Agenda",
      branches: [branch],
      shifts: [{ ...shift, branch_id: branch }],
      assignments: [{ service_id: service.id }],
    });
    return [branchSchedule.status, worker.status];
  });
  expect(statuses).toEqual([200, 201]);
  await page.goto("/app/agenda");
  await page.getByRole("button", { name: "Nueva cita" }).click();
  const editor = page.getByRole("dialog", { name: "Nueva cita" });
  await editor.getByLabel("Registrar cliente nuevo").check();
  await editor.getByLabel("Nombre del cliente").fill("Persona Agenda E2E");
  await editor.getByLabel("Buscar servicio").fill("Servicio E2E Agenda");
  await editor
    .getByRole("button", { name: "Servicio E2E Agenda", exact: true })
    .click();
  await editor.getByLabel("Fecha", { exact: true }).fill("2035-07-02");
  await editor
    .getByRole("button", { name: "Consultar disponibilidad" })
    .click();
  await editor
    .getByLabel("Horario disponible")
    .selectOption({ label: "09:00–09:30" });
  await editor
    .getByRole("button", { name: "Registrar cita", exact: true })
    .click();
  const detail = page.getByRole("dialog", { name: "Detalle de cita" });
  await expect(detail.getByText("Persona Agenda E2E")).toBeVisible();
  await detail.getByRole("button", { name: "Registrar llegada" }).click();
  await detail.getByRole("button", { name: "Iniciar servicio" }).click();
  await detail.getByRole("button", { name: "Completar servicio" }).click();
  await detail.getByRole("button", { name: "Completar cita" }).click();
  await expect(detail.getByText(/Completada/)).toBeVisible();
  await detail.getByText("Historial", { exact: true }).click();
  await expect(detail.getByText(/service state/).first()).toBeVisible();
});
