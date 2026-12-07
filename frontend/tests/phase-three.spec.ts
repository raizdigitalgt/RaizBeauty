import { expect, test, type Page } from "@playwright/test";

async function login(page: Page, user: string) {
  await page.goto("/acceso");
  await page.getByLabel("Correo o nombre de usuario").fill(user);
  await page
    .getByLabel("Contraseña", { exact: true })
    .fill(process.env.RAIZ_E2E_PASSWORD!);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  if (user === "propietario.bella-studio") {
    await page
      .getByRole("button", { name: "Bella Studio", exact: true })
      .click();
  }
  await expect(page).toHaveURL(/\/app$/);
}

async function create(
  page: Page,
  title: string,
  values: Record<string, string>,
  dependent?: (dialog: ReturnType<Page["getByRole"]>) => Promise<unknown>,
  rowName?: RegExp,
) {
  const target = rowName ? page.getByRole("row", { name: rowName }) : page;
  await target.getByRole("button", { name: title, exact: true }).click();
  const dialog = page.getByRole("dialog", { name: title, exact: true });
  for (const [name, value] of Object.entries(values)) {
    await dialog.getByLabel(name, { exact: true }).fill(value);
  }
  await dependent?.(dialog);
  await dialog.getByRole("button", { name: "Confirmar", exact: true }).click();
  await expect(dialog).toBeHidden();
}

test("crea categoría, servicio, variante, complemento, especialista y horario", async ({
  page,
}) => {
  await login(page, "propietario.bella-studio");
  await page.goto("/app/categorias");
  await create(page, "Registrar categoría", { Nombre: "Uñas de prueba" });
  await page.goto("/app/servicios");
  await create(
    page,
    "Registrar servicio",
    {
      Nombre: "Manicura floral",
      "Código interno": "MANI-FLOR",
      Precio: "145.50",
    },
    async (dialog) =>
      dialog
        .getByRole("combobox", { name: "Categoría", exact: true })
        .selectOption({ label: "Uñas de prueba" }),
  );
  await create(
    page,
    "Añadir variante",
    {
      Nombre: "Larga",
      "Código interno": "LARGA",
      "Precio propio": "190.00",
    },
    undefined,
    /Manicura floral/,
  );
  await page.goto("/app/complementos");
  await create(page, "Registrar complemento", {
    Nombre: "Hidratación de prueba",
    Precio: "8.00",
  });
  await page.goto("/app/servicios");
  await create(
    page,
    "Configurar complementos",
    {},
    async (dialog) => dialog.getByLabel("Hidratación de prueba").check(),
    /Manicura floral/,
  );
  await page.goto("/app/especialistas");
  await create(
    page,
    "Registrar especialista",
    { Nombre: "Andrea Demo", "Código interno": "ESP-E2E" },
    async (dialog) =>
      dialog.getByRole("checkbox", { name: /Bella.*Centro|^Centro$/ }).check(),
  );
  await create(
    page,
    "Asignar servicio",
    {},
    async (dialog) =>
      dialog
        .getByRole("combobox", { name: "Servicio", exact: true })
        .selectOption({ label: "Manicura floral" }),
    /Andrea Demo/,
  );
  await page
    .getByRole("row", { name: /Andrea Demo/ })
    .getByRole("link", { name: "Horario", exact: true })
    .click();
  await expect(
    page.getByRole("combobox", { name: "Empleado", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("combobox", { name: "Empleado", exact: true })
    .selectOption({ label: "Andrea Demo" });
  await create(
    page,
    "Añadir turno",
    {
      Entrada: "09:00",
      Salida: "18:00",
      "Inicio de descanso": "13:00",
      "Fin de descanso": "14:00",
    },
    async (dialog) =>
      dialog
        .getByRole("combobox", { name: "Sucursal", exact: true })
        .selectOption({ index: 1 }),
  );
  await expect(page.getByText("Descanso 13:00–14:00")).toBeVisible();
});

test("registra cliente, abre expediente, crea estación y organiza una imagen desde móvil", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, "propietario.bella-studio");
  await page.goto("/app/clientes");
  await create(page, "Registrar cliente", {
    Nombre: "Nora Demo",
    "Código interno": "NORA-01",
    Teléfono: "5555-1804",
  });
  await page
    .getByRole("row", { name: /Nora Demo/ })
    .getByRole("button", { name: "Abrir expediente" })
    .click();
  await expect(page.getByRole("dialog", { name: "Nora Demo" })).toBeVisible();
  await expect(
    page.getByText("55551804", { exact: true }).last(),
  ).toBeVisible();
  await page.goto("/app/recursos");
  await create(
    page,
    "Registrar recurso",
    {
      Nombre: "Mesa para manicura",
      "Código interno": "MESA-E2E",
      "Tipo de recurso": "Mesa",
    },
    async (dialog) =>
      dialog
        .getByRole("combobox", { name: "Sucursal", exact: true })
        .selectOption({ index: 1 }),
  );
  await page.goto("/app/carpetas");
  await create(page, "Registrar carpeta", { Nombre: "Catálogo" });
  await page.goto("/app/multimedia");
  await create(
    page,
    "Cargar imagen",
    { Nombre: "Muestra gráfica" },
    async (dialog) => {
      await dialog.getByLabel("Archivo").setInputFiles({
        name: "muestra.png",
        mimeType: "image/png",
        buffer: Buffer.from(
          "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aAioAAAAASUVORK5CYII=",
          "base64",
        ),
      });
      await dialog
        .getByRole("combobox", { name: "Carpeta", exact: true })
        .selectOption({ label: "Catálogo" });
    },
  );
  await expect(page.getByText("Muestra gráfica")).toBeVisible();
  await login(page, "propietario.glamour-nails");
  await page.goto("/app/clientes");
  await expect(page.getByText("Nora Demo")).toHaveCount(0);
});

test("el catálogo público oculta precios variables y el plan Básico conserva sus restricciones", async ({
  page,
  browser,
  baseURL,
}) => {
  await page.goto("/acceso");
  await page.getByLabel("Correo o nombre de usuario").fill("plataforma");
  await page
    .getByLabel("Contraseña", { exact: true })
    .fill(process.env.RAIZ_E2E_PASSWORD!);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page).toHaveURL(/\/superadmin$/);
  const setup = await page.evaluate(async () => {
    const request = (path: string, method: string, body?: unknown) =>
      fetch("/api/v1" + path, {
        method,
        headers: { "X-Raiz-Request": "1", "Content-Type": "application/json" },
        body: body ? JSON.stringify(body) : undefined,
      });
    const plans = await request("/platform/plans", "GET").then((result) =>
      result.json(),
    );
    const plan = plans.items.find(
      (row: { code: string }) => row.code === "BASICO",
    );
    const salon = await request("/platform/tenants", "POST", {
      name: "Salón público de pruebas",
      legal_name: "Salón público de pruebas",
      slug: "salon-publico-pruebas",
      owner_name: "Dueña de muestra",
      owner_email: "owner-public@example.com",
      email: "salon-public@example.com",
      business_type: "BEAUTY_SALON",
      phone: "5555-2121",
      address: "Zona de prueba",
      department: "Guatemala",
      municipality: "Guatemala",
      branch_name: "Sucursal Central",
      subscription: { version_id: plan.current_version.id },
    });
    return { status: salon.status, payload: await salon.json() };
  });
  expect(setup.status).toBe(201);
  const context = await browser.newContext({ baseURL });
  try {
    const owner = await context.newPage();
    await owner.goto(setup.payload.invitation.activation_link);
    await owner
      .getByLabel("Contraseña", { exact: true })
      .fill(process.env.RAIZ_E2E_PASSWORD!);
    await owner
      .getByLabel("Confirmar contraseña", { exact: true })
      .fill(process.env.RAIZ_E2E_PASSWORD!);
    await owner.getByRole("button", { name: "Aceptar invitación" }).click();
    await expect(
      owner.getByText("Operación completada. Ya puedes iniciar sesión."),
    ).toBeVisible();
    await login(owner, "owner-public@example.com");
    const results = await owner.evaluate(async () => {
      const request = (path: string, method: string, body?: unknown) =>
        fetch("/api/v1" + path, {
          method,
          headers: {
            "X-Raiz-Request": "1",
            "Content-Type": "application/json",
          },
          body: body ? JSON.stringify(body) : undefined,
        });
      const category = await request("/tenant/service-categories", "POST", {
        name: "Cabello",
      }).then((result) => result.json());
      const service = await request("/tenant/services", "POST", {
        name: "Coloración variable",
        code: "COLOR",
        category_id: category.id,
        public: true,
        price_type: "VARIABLE",
        price_minor: 19997,
      });
      const portal = await request("/tenant/booking-settings", "PATCH", {
        public: true,
        minimum_hours: 0,
        manual_confirmation: false,
      });
      const branch = await request("/tenant/branches", "GET").then((result) =>
        result.json(),
      );
      const location = branch.items[0].id;
      const serviceRow = await service.clone().json();
      const hours = Array.from({ length: 7 }, (_, weekday) => ({
        weekday,
        start: "09:00",
        end: "18:00",
      }));
      const shifts = await request(
        "/tenant/branches/" + location + "/business-hours",
        "PUT",
        { shifts: hours },
      );
      const staff = await request("/tenant/specialists", "POST", {
        name: "Estilista de reservaciones",
        code: "PUB4",
        branches: [location],
        public: true,
        accepts_public: true,
        assignments: [{ service_id: serviceRow.id }],
        shifts: hours.map((shift) => ({ ...shift, branch_id: location })),
      });
      const gallery = await request("/tenant/galleries", "GET");
      return [
        service.status,
        portal.status,
        gallery.status,
        shifts.status,
        staff.status,
      ];
    });
    expect(results).toEqual([201, 200, 403, 200, 201]);
    await owner.goto("/reservar/salon-publico-pruebas");
    await expect(
      owner.getByRole("heading", { name: "Coloración variable" }),
    ).toBeVisible();
    await expect(
      owner.getByText("Precio variable", { exact: false }),
    ).toBeVisible();
    await expect(owner.getByText("199.97", { exact: false })).toHaveCount(0);
    await expect(
      owner.getByRole("heading", { name: "Reservar cita" }),
    ).toBeVisible();
    const visitor = await browser.newContext({
      baseURL,
      viewport: { width: 390, height: 844 },
      isMobile: true,
    });
    try {
      const phone = await visitor.newPage();
      await phone.goto("/reservar/salon-publico-pruebas");
      await phone
        .getByLabel("Servicio", { exact: true })
        .selectOption({ label: "Coloración variable" });
      const tomorrow = new Date(Date.now() + 86400000)
        .toISOString()
        .slice(0, 10);
      await phone.getByLabel("Fecha", { exact: true }).fill(tomorrow);
      await phone.getByRole("button", { name: "Consultar horarios" }).click();
      await phone
        .getByRole("button", { name: /09:00.*Sujeto a cotización/ })
        .click();
      await expect(phone.getByText(/Horario retenido/)).toBeVisible();
      await phone
        .getByLabel("Nombre", { exact: true })
        .fill("Visitante agenda");
      await phone.getByLabel("Teléfono", { exact: true }).fill("55555678");
      await phone.getByLabel(/Acepto las políticas/).check();
      await phone.getByRole("button", { name: "Enviar reservación" }).click();
      await expect(
        phone.getByRole("button", { name: "Copiar enlace de gestión" }),
      ).toBeVisible();
      await expect(phone).toHaveURL(/#gestion=[a-f0-9]{64}$/);
      await phone.getByRole("button", { name: "Cancelar reservación" }).click();
      await expect(phone.getByText(/Cancelada/)).toBeVisible();
    } finally {
      await visitor.close();
    }
  } finally {
    await context.close();
  }
});
