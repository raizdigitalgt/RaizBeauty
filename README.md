# Raíz Beauty

Raíz Beauty es un ERP SaaS de Raíz Digital para negocios de belleza. La Fase 2 incorpora gestión comercial de planes, contratos, cobros y pagos a la base multitenant de la Fase 1. También añade soporte, SMTP, comunicaciones, reportes y respaldos. Los valores iniciales son español, GTQ y America/Guatemala.

## Inicio rápido

Requisitos probados en Windows con Python 3.14.5 y Node.js 24.16.0. Instala Python 3.14 y Node.js 24 LTS para reproducir el entorno de CI.

**Windows (PowerShell)**

```powershell
./scripts/setup.ps1
cd backend
../.venv/Scripts/python.exe -m app.cli create-superadmin
../.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Abre otra terminal en la raíz del proyecto.

```powershell
cd frontend
npm.cmd run dev
```

**Linux (Bash)**

```bash
bash scripts/setup.sh
cd backend
../.venv/bin/python -m app.cli create-superadmin
../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

En otra terminal, desde la raíz, ejecuta `cd frontend && npm run dev`.

Abre [el acceso local](http://localhost:3000/acceso). Consulta [Swagger](http://localhost:8000/docs) y la [verificación de la API](http://localhost:8000/api/v1/ready). El comando de creación solicita la contraseña de forma interactiva.

## Actualizar la Fase 1 y ejecutar el worker

Desde `backend`, aplica las migraciones y actualiza el catálogo con el Python del entorno virtual.

```powershell
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m app.cli seed
..\.venv\Scripts\python.exe -m app.modules.automation.worker
```

En Linux, usa `../.venv/bin/python` para los mismos comandos. El worker se ejecuta en su propia terminal. Para una ejecución puntual usa el argumento `--once --force`.

Configura `SMTP_ALLOWED_HOSTS` para autorizar un proveedor antes de guardar SMTP desde el panel. Para respaldos, define `BACKUP_DIR` en una ubicación privada fuera del repositorio. [SMTP](docs/CONFIGURACION_SMTP.md) · [Respaldos](docs/RESPALDOS_RESTAURACION.md)

## Invitaciones de propietarios

Al registrar un negocio, el panel de plataforma muestra el enlace que puedes copiar y compartir directamente. Para consultar el historial, abre **Negocios → Ver detalles → Invitaciones**. Puedes revocar una invitación pendiente o generar otro enlace para el propietario. El enlace nuevo invalida el anterior si sigue pendiente. Con SMTP configurado se habilita el reenvío por correo.

Si ya tienes una instalación de la Fase 1, aplica `python -m alembic upgrade head` desde `backend` con el Python del entorno virtual. Ajusta `INVITATION_TTL_HOURS` en `backend/.env` si quieres cambiar las 72 horas de vigencia de los enlaces nuevos.

Configura `APP_ORIGIN` con la dirección del frontend que podrá abrir el propietario. `http://localhost:3000` sirve para pruebas en el mismo equipo.

## Demostración

Desde `backend`, ejecuta `../.venv/Scripts/python.exe -m app.cli demo` en Windows o `../.venv/bin/python -m app.cli demo` en Linux. El comando solicita la contraseña en una terminal interactiva y muestra la tabla de cuentas. Si las cuentas ya existen, vuelven a aparecer en la tabla y conservan la contraseña original.

Todas las cuentas ficticias ingresan por `/acceso`.

| Negocio | Correo | Rol |
| --- | --- | --- |
| Bella Studio | `admin.bella-studio@example.com` | Administrador |
| Bella Studio | `propietario.bella-studio@example.com` | Propietario |
| Bella Studio | `recepcion.bella-studio@example.com` | Recepción |
| Bella Studio | `especialista.bella-studio@example.com` | Especialista |
| Glamour Nails | `propietario.glamour-nails@example.com` | Propietario |
| Glamour Nails | `especialista.glamour-nails@example.com` | Especialista |

En desarrollo, el buzón `backend/var/mail` sigue disponible para recuperación de cuenta, verificación e invitaciones desde el panel del salón. Las invitaciones de propietarios desde plataforma se copian en el panel si falta SMTP.

## Documentación

El cierre de la Fase 5.2 incorpora la revisión 0015 para guardar tramos de anticipos y correcciones autorizadas de fondos. [Estado y verificaciones](docs/FASE_5_2_ENTREGA.md)

La Fase 5.2 usa Alembic 0014. Actualiza la base y ejecuta `python -m app.cli seed` para renovar permisos. [Entrega de la Fase 5.2](docs/FASE_5_2_ENTREGA.md)

La Fase 5.1 usa Alembic 0013. Tras ejecutar `python -m alembic upgrade head`, ejecuta `python -m app.cli seed` para actualizar permisos. Abre **Finanzas**, **Cuentas por cobrar** o **Autorizaciones** desde el salón. El diagnóstico local se ejecuta con `python -m app.cli reconcile-finance`. [Entrega de la Fase 5.1](docs/FASE_5_1_ENTREGA.md)

La Fase 5 habilita el POS, caja y finanzas operativas. Actualiza a la revisión 0012 y ejecuta el seed para cargar los permisos. [Entrega de la Fase 5](docs/FASE_5_ENTREGA.md)

La Fase 4.1 añade simultaneidad, sincronización de agenda, series, comunicaciones y reporte consolidado. Ejecuta las revisiones 0010 y 0011 con `python -m alembic upgrade head` y luego `python -m app.cli seed`. [Entrega de la Fase 4.1](docs/FASE_4_1_ENTREGA.md)

La agenda se abre en `/app/agenda`. Actualiza a la migración 0009, ejecuta el seed para cargar los permisos y arranca el worker para procesar vencimientos y recordatorios. El demo añade citas a Bella Studio y Glamour Nails cuando sus horarios lo permiten. [Entrega de la Fase 4](docs/FASE_4_ENTREGA.md)

- [Instalación local y Docker](docs/INSTALACION_LOCAL.md)
- [Arquitectura](docs/ARQUITECTURA.md) y [modelo multitenant](docs/MODELO_MULTITENANT.md)
- [Base de datos y relaciones](docs/BASE_DE_DATOS.md)
- [Seguridad](docs/SEGURIDAD.md) y [roles y permisos](docs/ROLES_Y_PERMISOS.md)
- [API](docs/API.md), [diseño](docs/DISENO_UI_UX.md) y [pruebas](docs/PRUEBAS.md)
- [Entrega de la Fase 1](docs/FASE_1_ENTREGA.md) y [roadmap](docs/ROADMAP.md)
- [Entrega de la Fase 2](docs/FASE_2_ENTREGA.md) y [transición comercial](docs/MIGRACION_COMERCIAL.md)
- [Entrega de la Fase 2.1](docs/FASE_2_1_ENTREGA.md), [almacenamiento](docs/CONTROL_ALMACENAMIENTO.md), [personalización](docs/PERSONALIZACION_VISUAL.md) y [observabilidad](docs/OBSERVABILIDAD.md)
- [Planes](docs/PLANES_Y_SUSCRIPCIONES.md), [entitlements](docs/ENTITLEMENTS.md) y [cobros SaaS](docs/FACTURACION_SAAS.md)
- [Plantillas de correo](docs/PLANTILLAS_CORREO.md), [worker](docs/TAREAS_PROGRAMADAS.md) y [soporte](docs/SOPORTE_TECNICO.md)

- [Entrega de la Fase 3](docs/FASE_3_ENTREGA.md) y [guía de disponibilidad](docs/HORARIOS_DISPONIBILIDAD.md)
- [Entrega de la Fase 3.1](docs/FASE_3_1_ENTREGA.md) y [contrato técnico de agenda](docs/CONTRATO_TECNICO_FASE_4.md)

## Inventario, compras y costos reales

Desde `backend`, ejecuta `python -m alembic upgrade head` y `python -m app.cli seed`. La revisión `0016_inventory` prepara la base y el seed agrega permisos sin modificar las versiones de planes contratadas. En el salón encontrarás **Inventario**, **Compras**, **Proveedores** y **Cuentas por pagar** según el plan y el rol. El inventario empieza con una [apertura confirmada por sucursal](docs/APERTURA_INVENTARIO.md).

`python -m app.cli demo` prepara inventario ficticio para Bella Studio cuando su contrato vigente permite las funciones. Glamour Nails continúa con el plan Básico. Para certificar datos antes o después de restaurar, ejecuta `python -m app.cli reconcile-finance` y `python -m app.cli reconcile-inventory`. Consulta [la entrega de la Fase 6](docs/FASE_6_ENTREGA.md).

La revisión `0017_inventory_close` agrega conteo ciego, reportes históricos, rentabilidad con costos reales y estado de proveedores al corte. Ejecuta la migración antes de abrir el backend. [Entrega de la Fase 6.1](docs/FASE_6_1_ENTREGA.md).
