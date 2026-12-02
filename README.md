# Raíz Beauty

Raíz Beauty es un ERP SaaS de Raíz Digital para negocios de belleza. La Fase 1 entrega paneles de plataforma y negocio, autenticación, aislamiento multitenant, gestión de sucursales y una base para el portal público. Los valores iniciales son español, GTQ y America/Guatemala.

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

- [Instalación local y Docker](docs/INSTALACION_LOCAL.md)
- [Arquitectura](docs/ARQUITECTURA.md) y [modelo multitenant](docs/MODELO_MULTITENANT.md)
- [Base de datos y relaciones](docs/BASE_DE_DATOS.md)
- [Seguridad](docs/SEGURIDAD.md) y [roles y permisos](docs/ROLES_Y_PERMISOS.md)
- [API](docs/API.md), [diseño](docs/DISENO_UI_UX.md) y [pruebas](docs/PRUEBAS.md)
- [Entrega de la Fase 1](docs/FASE_1_ENTREGA.md) y [roadmap](docs/ROADMAP.md)

