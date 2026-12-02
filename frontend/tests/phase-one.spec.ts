import { readdir, readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";

const password = process.env.RAIZ_E2E_PASSWORD!;

async function signIn(page: Page, user: string, value = password) {
  await page.goto("/acceso");
  await page.getByLabel("Correo o nombre de usuario").fill(user);
  await page.getByLabel("Contraseña", { exact: true }).fill(value);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
}

test("validaciones, selección de negocio y sucursal y cierre de sesión", async ({
  page,
}) => {
  await page.goto("/acceso");
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page.getByText("Introduce tu correo o usuario.")).toBeVisible();
  await signIn(page, "propietario.bella-studio", "incorrecta");
  await expect(page.locator("form").getByRole("alert")).toContainText(
    "No pudimos iniciar sesión",
  );
  await signIn(page, "propietario.bella-studio");
  await expect(page).toHaveURL(/\/cuenta$/);
  await page.getByRole("button", { name: "Bella Studio", exact: true }).click();
  await expect(page).toHaveURL(/\/app$/);
  await expect(
    page.getByRole("heading", { name: "Agenda del día" }),
  ).toBeVisible();
  const selector = page.getByLabel("Sucursal activa");
  await selector.selectOption({ label: "Bella Studio Norte" });
  await expect(
    page.getByText("Bella Studio · Bella Studio Norte"),
  ).toBeVisible();
  await page.getByRole("link", { name: "Sucursales", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Sucursales", exact: true }),
  ).toBeVisible();
  await page.getByLabel("Menú de cuenta").click();
  await page.getByRole("button", { name: "Cerrar sesión" }).click();
  await expect(page).toHaveURL(/\/acceso$/);
});

test("el menú móvil presenta las rutas permitidas", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page, "especialista.bella-studio");
  await expect(page).toHaveURL(/\/app$/);
  await page.getByRole("button", { name: "Abrir menú" }).click();
  const drawer = page.getByRole("dialog", { name: "Menú principal" });
  await expect(drawer).toBeVisible();
  await expect(
    drawer.getByRole("link", { name: "Usuarios", exact: true }),
  ).toHaveCount(0);
  await drawer.getByRole("link", { name: "Sucursales", exact: true }).click();
  await expect(drawer).toHaveCount(0);
  await expect(
    page.getByText("Bella Studio Centro", { exact: true }).last(),
  ).toBeVisible();
  await page.goto("/app/usuarios");
  await expect(
    page.getByText("Módulo no disponible", { exact: true }),
  ).toBeVisible();
});

test("el alta desde plataforma guarda el negocio y su sucursal principal", async ({
  page,
}) => {
  await signIn(page, "plataforma");
  await expect(page).toHaveURL(/\/superadmin$/);
  await page.getByRole("link", { name: "Nuevo negocio" }).click();
  const dialog = page.getByRole("dialog", { name: "Registrar negocio" });
  await expect(dialog).toBeVisible();
  const inputs: Record<string, string> = {
    "Nombre comercial": "Atelier Lila",
    "Razón social": "Atelier Lila, S.A.",
    "Correo electrónico": "atelier@example.com",
    Teléfono: "5555-0101",
    Dirección: "Zona de pruebas",
    Departamento: "Guatemala",
    Municipio: "Guatemala",
    "Identificador público": "atelier-lila",
    "Nombre de sucursal principal": "Atelier Centro",
    "Nombre del propietario": "Persona de prueba",
    "Correo del propietario": "atelier-owner@example.com",
  };
  for (const [label, value] of Object.entries(inputs))
    await dialog.getByLabel(label, { exact: true }).fill(value);
  await dialog.getByLabel("Tipo de negocio").selectOption("BEAUTY_SALON");
  await dialog.getByRole("button", { name: "Guardar" }).click();
  await expect(dialog).not.toBeVisible();
  await page
    .getByRole("dialog", { name: "Negocio registrado" })
    .getByRole("button", { name: "Listo" })
    .click();
  await expect(page.getByText("Atelier Lila", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Sucursales", exact: true }).click();
  await expect(page.getByText("Atelier Centro", { exact: true })).toBeVisible();
  await page.goto("/reservar/atelier-lila");
  await expect(
    page.getByRole("heading", { name: "Atelier Lila", exact: true }),
  ).toBeVisible();
  const mailbox = resolve("../backend/var/e2e-mail", process.env.RAIZ_E2E_ID!);
  const files = await readdir(mailbox);
  const email = await readFile(resolve(mailbox, files[0]), "utf8");
  const invitation = email
    .replace(/=\r?\n/g, "")
    .replace(/=3D/g, "=")
    .match(/https?:\/\/[^\s]+\/invitacion#token=[\w-]+/)?.[0];
  expect(invitation).toBeTruthy();
  await page.goto(invitation!);
  await page.getByLabel("Contraseña", { exact: true }).fill(password);
  await page.getByLabel("Confirmar contraseña", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Aceptar invitación" }).click();
  await expect(
    page.getByText("Operación completada. Ya puedes iniciar sesión."),
  ).toBeVisible();
  await signIn(page, "atelier-owner@example.com");
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByLabel("Sucursal activa")).toHaveValue(
    /^[0-9a-f-]{36}$/,
  );
  await expect(
    page.getByText("Atelier Lila · Atelier Centro", { exact: true }),
  ).toBeVisible();
});

test("el superadministrador copia y reemplaza una invitación sin SMTP", async ({
  page,
  context,
  browser,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await signIn(page, "plataforma");
  await page.getByRole("link", { name: "Nuevo negocio" }).click();
  const form = page.getByRole("dialog", { name: "Registrar negocio" });
  const fields = {
    "Nombre comercial": "Estudio Lavanda",
    "Razón social": "Estudio Lavanda, S.A.",
    "Correo electrónico": "lavanda@example.com",
    Teléfono: "5555-0102",
    Dirección: "Zona de pruebas",
    Departamento: "Guatemala",
    Municipio: "Guatemala",
    "Identificador público": "estudio-lavanda",
    "Nombre de sucursal principal": "Lavanda Centro",
    "Nombre del propietario": "Propietaria de prueba",
    "Correo del propietario": "lavanda-owner@example.com",
  };
  for (const [label, value] of Object.entries(fields))
    await form.getByLabel(label, { exact: true }).fill(value);
  await form.getByLabel("Tipo de negocio").selectOption("BEAUTY_SALON");
  await form.getByRole("button", { name: "Guardar" }).click();
  const registered = page.getByRole("dialog", { name: "Negocio registrado" });
  await expect(registered).toContainText(
    "El servicio de correo electrónico no está configurado.",
  );
  await registered.getByRole("button", { name: "Copiar enlace" }).click();
  await expect(page.getByText("Enlace copiado.")).toBeVisible();
  const originalLink = await page.evaluate(() =>
    navigator.clipboard.readText(),
  );
  expect(originalLink.includes("/invitacion#token=")).toBe(true);
  await registered.getByRole("link", { name: "Ver invitaciones" }).click();
  const history = page.getByRole("region", { name: "Invitaciones" });
  await expect(history.getByText("Pendiente", { exact: true })).toBeVisible();
  await expect(
    history.getByRole("button", { name: "Reenviar al propietario" }),
  ).toHaveCount(0);
  await history.getByRole("button", { name: "Generar nuevo enlace" }).click();
  await page
    .getByRole("dialog", { name: "Generar nuevo enlace" })
    .getByRole("button", { name: "Confirmar" })
    .click();
  const generated = page.getByRole("dialog", { name: "Invitación generada" });
  const replacement = await generated
    .getByLabel("Enlace de activación")
    .inputValue();
  expect(replacement !== originalLink).toBe(true);
  await generated.getByRole("button", { name: "Listo" }).click();
  await expect(history.getByText("Revocada", { exact: true })).toBeVisible();
  await expect(history.getByLabel("Enlace de activación")).toHaveCount(0);

  const owner = await browser.newContext({
    baseURL: new URL(originalLink).origin,
  });
  try {
    const publicPage = await owner.newPage();
    await publicPage.goto(originalLink);
    await expect(
      publicPage.getByText("El enlace no es válido o ha expirado."),
    ).toBeVisible();
    await publicPage.goto(replacement);
    await expect(
      publicPage.getByText("Estudio Lavanda", { exact: true }),
    ).toBeVisible();
    await publicPage.getByLabel("Contraseña", { exact: true }).fill(password);
    await publicPage
      .getByLabel("Confirmar contraseña", { exact: true })
      .fill(password + "a");
    await publicPage
      .getByRole("button", { name: "Aceptar invitación" })
      .click();
    await expect(
      publicPage.getByText("Las contraseñas deben coincidir."),
    ).toBeVisible();
    await publicPage
      .getByLabel("Confirmar contraseña", { exact: true })
      .fill(password);
    await publicPage
      .getByRole("button", { name: "Aceptar invitación" })
      .click();
    await expect(
      publicPage.getByText("Operación completada. Ya puedes iniciar sesión."),
    ).toBeVisible();
    await signIn(publicPage, fields["Correo del propietario"]);
    await expect(publicPage).toHaveURL(/\/app$/);
    await expect(
      publicPage.getByText("Estudio Lavanda · Lavanda Centro", { exact: true }),
    ).toBeVisible();
  } finally {
    await owner.close();
  }
});
