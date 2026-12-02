import { expect, test, type Page } from "@playwright/test";

const password = process.env.RAIZ_E2E_PASSWORD!;
async function signIn(page: Page, user: string) {
  await page.goto("/acceso");
  await page.getByLabel("Correo o nombre de usuario").fill(user);
  await page.getByLabel("Contraseña", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
}
async function fill(page: Page, name: string, values: Record<string, string>) {
  const dialog = page.getByRole("dialog", { name, exact: true });
  for (const [label, value] of Object.entries(values))
    await dialog.getByLabel(label, { exact: true }).fill(value);
  return dialog;
}
async function confirm(page: Page, name: string) {
  const dialog = page.getByRole("dialog", { name, exact: true });
  await dialog.getByRole("button", { name: "Confirmar" }).click();
  await expect(dialog).not.toBeVisible();
}

test("contrata un plan versionado, activa al propietario, aplica el límite y renueva con un pago", async ({
  page,
  browser,
  baseURL,
}) => {
  await signIn(page, "plataforma");
  await expect(page).toHaveURL(/\/superadmin$/);
  await page.getByRole("link", { name: "Planes", exact: true }).click();
  await page.getByRole("button", { name: "Crear plan", exact: true }).click();
  await fill(page, "Crear plan comercial", {
    Nombre: "Plan Lirio",
    "Código interno (mayúsculas)": "LIRIO",
    "Precio mensual": "210.10",
    "Usuarios (vacío para ilimitado)": "1",
  });
  await confirm(page, "Crear plan comercial");
  const plan = page.getByRole("row", { name: /Plan Lirio/ });
  await expect(plan).toBeVisible();
  await plan.getByRole("button", { name: "Nueva versión" }).click();
  await fill(page, "Publicar nueva versión", { "Precio mensual": "215.10" });
  await confirm(page, "Publicar nueva versión");
  await page.goto("/superadmin/negocios/nuevo");
  const form = await fill(page, "Registrar negocio", {
    "Nombre comercial": "Estudio Lirio",
    "Razón social": "Estudio Lirio, S.A.",
    "Correo electrónico": "lirio@example.com",
    Teléfono: "5555-3142",
    Dirección: "Zona de pruebas",
    Departamento: "Guatemala",
    Municipio: "Guatemala",
    "Identificador público": "estudio-lirio",
    "Nombre de sucursal principal": "Lirio Centro",
    "Nombre del propietario": "Propietaria Lirio",
    "Correo del propietario": "lirio-owner@example.com",
  });
  await form.getByLabel("Tipo de negocio").selectOption("BEAUTY_SALON");
  await form.getByLabel("Plan inicial").selectOption({ label: "Plan Lirio" });
  await form.getByRole("button", { name: "Guardar" }).click();
  const invitation = page.getByRole("dialog", { name: "Negocio registrado" });
  const link = await invitation.getByLabel("Enlace de activación").inputValue();
  await invitation.getByRole("button", { name: "Listo" }).click();

  const ownerContext = await browser.newContext({ baseURL });
  try {
    const owner = await ownerContext.newPage();
    await owner.goto(link);
    await expect(
      owner.getByText("Estudio Lirio", { exact: true }),
    ).toBeVisible();
    await owner.getByLabel("Contraseña", { exact: true }).fill(password);
    await owner
      .getByLabel("Confirmar contraseña", { exact: true })
      .fill(password);
    await owner.getByRole("button", { name: "Aceptar invitación" }).click();
    await expect(
      owner.getByText("Operación completada. Ya puedes iniciar sesión."),
    ).toBeVisible();
    await signIn(owner, "lirio-owner@example.com");
    await expect(owner).toHaveURL(/\/app$/);
    await owner.getByRole("link", { name: "Suscripción", exact: true }).click();
    await expect(owner.getByText("Plan Lirio", { exact: true })).toBeVisible();
    await expect(
      owner.getByText(/Usuarios e invitaciones 1 \/ 1/),
    ).toBeVisible();
    const limit = await owner.evaluate(async () => {
      const roles = await fetch("/api/v1/tenant/roles").then((response) =>
        response.json(),
      );
      const role = roles.items.find(
        (entry: { code: string }) => entry.code === "SPECIALIST",
      );
      const response = await fetch("/api/v1/tenant/users/invite", {
        method: "POST",
        headers: { "X-Raiz-Request": "1", "Content-Type": "application/json" },
        body: JSON.stringify({
          name: "Empleado Lirio",
          email: "lirio-staff@example.com",
          role_ids: [role.id],
          all_branches: true,
        }),
      });
      return response.status;
    });
    expect(limit).toBe(409);

    await page.goto("/superadmin/suscripciones");
    await page
      .getByRole("row", { name: /Estudio Lirio/ })
      .getByRole("button", { name: "Generar cobro de renovación" })
      .click();
    await confirm(page, "Generar cobro de renovación");
    await page.goto("/superadmin/cobros");
    await page
      .getByRole("row", { name: /RB-/ })
      .getByRole("button", { name: "Registrar pago" })
      .click();
    await fill(page, "Registrar pago", {
      Referencia: "LIRIO-001",
      Importe: "215.10",
    });
    await confirm(page, "Registrar pago");
    await page.goto("/superadmin/pagos");
    await page
      .getByRole("row", { name: /LIRIO-001/ })
      .getByRole("button", { name: "Confirmar pago" })
      .click();
    await confirm(page, "Confirmar pago");
    await expect(page.getByRole("row", { name: /LIRIO-001/ })).toContainText(
      "Confirmado",
    );
    await owner.reload();
    await owner
      .getByRole("button", { name: "Documentos", exact: true })
      .click();
    await expect(owner.getByRole("row", { name: /RB-/ })).toContainText(
      "Pagado",
    );
  } finally {
    await ownerContext.close();
  }
});

test("un ticket del salón recibe respuesta y queda aislado de otros negocios", async ({
  page,
  browser,
  baseURL,
}) => {
  await signIn(page, "propietario.glamour-nails");
  await expect(page).toHaveURL(/\/app$/);
  await page.getByRole("link", { name: "Soporte", exact: true }).click();
  await page.getByRole("button", { name: "Crear ticket", exact: true }).click();
  const form = await fill(page, "Crear ticket", {
    Asunto: "Consulta sobre vencimiento",
    Mensaje: "Necesito información de mi suscripción.",
  });
  await form.getByLabel("Categoría").selectOption("SUBSCRIPTION");
  await confirm(page, "Crear ticket");
  await expect(
    page.getByText("Consulta sobre vencimiento", { exact: true }),
  ).toBeVisible();
  const adminContext = await browser.newContext({ baseURL });
  try {
    const platform = await adminContext.newPage();
    await signIn(platform, "plataforma");
    await expect(platform).toHaveURL(/\/superadmin$/);
    await platform.getByRole("link", { name: "Tickets", exact: true }).click();
    await platform
      .getByRole("row", { name: /Consulta sobre vencimiento/ })
      .getByRole("button", { name: "Ver conversación" })
      .click();
    await platform
      .getByRole("button", { name: "Responder", exact: true })
      .click();
    await fill(platform, "Responder ticket", {
      Mensaje: "Consulta el período desde Suscripción.",
    });
    await confirm(platform, "Responder ticket");
    await expect(
      platform.getByText("Consulta el período desde Suscripción."),
    ).toBeVisible();
  } finally {
    await adminContext.close();
  }
  await page.reload();
  await page.getByRole("button", { name: "Ver conversación" }).click();
  await expect(
    page.getByText("Consulta el período desde Suscripción."),
  ).toBeVisible();
  await signIn(page, "admin.bella-studio");
  await expect(page).toHaveURL(/\/app$/);
  await page.getByRole("link", { name: "Soporte", exact: true }).click();
  await expect(
    page.getByText("No hay registros", { exact: true }),
  ).toBeVisible();
});

test("configuración SMTP simulada y respaldo cifrado verificado desde plataforma", async ({
  page,
}) => {
  await signIn(page, "plataforma");
  await expect(page).toHaveURL(/\/superadmin$/);
  await page.getByRole("link", { name: "Configuración", exact: true }).click();
  await page.getByRole("button", { name: "Correo SMTP", exact: true }).click();
  await page
    .getByRole("button", { name: "Configurar SMTP", exact: true })
    .click();
  const smtp = await fill(page, "Configurar correo SMTP", {
    "Servidor autorizado": "smtp.example.com",
    Remitente: "sistema@example.com",
  });
  await smtp.getByRole("checkbox", { name: "Activar SMTP" }).check();
  await confirm(page, "Configurar correo SMTP");
  await page
    .getByRole("button", { name: "Enviar prueba", exact: true })
    .click();
  await fill(page, "Enviar correo de prueba", {
    "Correo destinatario": "prueba@example.com",
  });
  await confirm(page, "Enviar correo de prueba");
  await expect(page.getByText("Enviado", { exact: true })).toBeVisible();
  await page
    .getByRole("link", { name: "Plantillas de correo", exact: true })
    .click();
  await page
    .getByRole("row", { name: /Invitación de propietario/ })
    .getByRole("button", { name: "Enviar prueba", exact: true })
    .click();
  await fill(page, "Enviar prueba de Invitación de propietario", {
    Correo: "prueba@example.com",
  });
  await confirm(page, "Enviar prueba de Invitación de propietario");
  await expect(
    page.getByText("El servidor SMTP aceptó el correo de prueba."),
  ).toBeVisible();
  await page.getByRole("link", { name: "Respaldos", exact: true }).click();
  await page
    .getByRole("button", { name: "Crear respaldo", exact: true })
    .click();
  await confirm(page, "Crear respaldo");
  await page.getByRole("button", { name: "Verificar", exact: true }).click();
  await confirm(page, "Verificar respaldo");
  await expect(page.getByText("Verificado", { exact: true })).toBeVisible();
});
