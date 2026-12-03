import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, user: string, landing: RegExp) {
  await page.goto("/acceso");
  await page.getByLabel("Correo o nombre de usuario").fill(user);
  await page
    .getByLabel("Contraseña", { exact: true })
    .fill(process.env.RAIZ_E2E_PASSWORD!);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page).toHaveURL(landing);
}

async function confirm(dialog: ReturnType<Page["getByRole"]>) {
  await dialog.getByRole("button", { name: "Confirmar" }).click();
  await expect(dialog).not.toBeVisible();
}

test("la apariencia se aplica en el Superadmin y en el acceso móvil y puede restaurarse", async ({
  page,
  browser,
  baseURL,
}) => {
  await signIn(page, "plataforma", /\/superadmin$/);
  await page.getByRole("link", { name: "Configuración", exact: true }).click();
  await page.getByRole("button", { name: "Apariencia", exact: true }).click();
  await page
    .getByRole("button", { name: "Editar ajustes", exact: true })
    .click();
  const editor = page.getByRole("dialog", {
    name: "Editar apariencia",
    exact: true,
  });
  await editor.getByLabel("Color principal", { exact: true }).fill("#ffeedd");
  await editor.getByLabel("Color secundario", { exact: true }).fill("#111111");
  await editor
    .getByLabel("Texto de bienvenida")
    .fill("Bienvenida al panel de pruebas");
  await confirm(editor);
  await expect(page.locator(".workspace")).toHaveCSS("--primary", "#ffeedd");
  await expect(page.locator(".workspace")).toHaveCSS("--accent", "#d4b5ff");
  const mobile = await browser.newContext({
    baseURL,
    viewport: { width: 390, height: 844 },
  });
  try {
    const login = await mobile.newPage();
    await login.goto("/acceso");
    await expect(
      login.getByText("Bienvenida al panel de pruebas"),
    ).toBeVisible();
    await login.reload();
    await expect(login.locator(".login-layout")).toHaveCSS(
      "--primary",
      "#ffeedd",
    );
  } finally {
    await mobile.close();
  }
  await page
    .getByRole("button", {
      name: "Restaurar apariencia predeterminada",
      exact: true,
    })
    .click();
  await confirm(
    page.getByRole("dialog", {
      name: "Restaurar apariencia predeterminada",
      exact: true,
    }),
  );
  await expect(page.locator(".workspace")).toHaveCSS("--primary", "#b784f5");
});

test("el salón carga su logotipo y la suscripción refleja los bytes guardados y liberados", async ({
  page,
}) => {
  await signIn(page, "propietario.glamour-nails", /\/app$/);
  await page.goto("/app/personalizacion");
  await page
    .getByRole("button", { name: "Cargar logotipo", exact: true })
    .click();
  const dialog = page.getByRole("dialog", {
    name: "Cargar logotipo",
    exact: true,
  });
  const image = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aAioAAAAASUVORK5CYII=",
    "base64",
  );
  await dialog
    .getByLabel("Logotipo", { exact: true })
    .setInputFiles({ name: "salon.png", mimeType: "image/png", buffer: image });
  await confirm(dialog);
  await expect(page.locator(".workspace-icon img")).toHaveAttribute(
    "src",
    /\/public\/logos\//,
  );
  await page.getByRole("link", { name: "Suscripción", exact: true }).click();
  const usage = page.getByRole("region", {
    name: "Almacenamiento",
    exact: true,
  });
  await expect(
    usage.getByText(`Usado ${image.length} B`, { exact: false }),
  ).toBeVisible();
  await page.goto("/app/personalizacion");
  await page
    .getByRole("button", { name: "Eliminar logotipo", exact: true })
    .click();
  await confirm(
    page.getByRole("dialog", { name: "Eliminar logotipo", exact: true }),
  );
  await page.getByRole("link", { name: "Suscripción", exact: true }).click();
  await expect(usage.getByText("Usado 0 B", { exact: false })).toBeVisible();
});
