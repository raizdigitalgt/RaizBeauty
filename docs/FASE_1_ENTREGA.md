# Entrega de Raíz Beauty · Fase 1

## Ajuste complementario de invitaciones

El panel de plataforma permite copiar el enlace del propietario al registrar el negocio y consultar, generar, revocar o reenviar invitaciones desde **Negocios → Ver detalles → Invitaciones**. El estado de entrega se registra por separado. La migración `0003` se aplicó a la base local y se validó con una prueba de actualización de datos históricos.

La verificación del ajuste registró **25 pruebas de backend aprobadas y 92,26 % de cobertura**, y **4 pruebas Playwright aprobadas**. La prueba de navegador nueva cubrió copia, reemplazo, rechazo del enlace anterior, corrección de la confirmación de contraseña y acceso al panel del propietario. Ruff, ESLint, TypeScript, Prettier y la compilación de producción también pasaron. Se usó SMTP simulado para comprobar el estado de envío. En Windows fue necesario detener los servidores del entorno de prueba tras las aserciones y Playwright cerró con código 0.

Los comandos de ejecución y los seis correos ficticios están en el [README](../README.md).

## Entrega inicial

Verificación local realizada el 2 de diciembre de 2026 en Windows, con Python 3.14.5, Node.js 24.16.0 y Chrome instalado.

## Funcionalidades

- Gestión transaccional de negocios, sucursal principal y asignación del propietario mediante invitación. Activación, suspensión y archivado desde plataforma.
- Selección de negocio y sucursal, gestión de membresías, asignaciones y roles personalizados. Contextos independientes para plataforma y negocio, con verificaciones en API y restricciones compuestas en SQLite.
- Inicio y cierre de sesión, rotación y revocación de refresh, recuperación de contraseña, verificación por correo, TOTP y códigos de recuperación. TOTP obligatorio para superadministradores en configuración de producción.
- Paneles responsivos Dark Beauty con navegación por permisos, búsqueda de módulos, personalización por negocio y métricas de plataforma calculadas desde la base.
- Auditoría, base de notificaciones y resolución pública de negocios activos en `/reservar/[slug]`. El dashboard de negocio identifica funciones de agenda, ventas y servicios previstas para sus fases posteriores.

## Archivos principales

| Archivo o carpeta | Responsabilidad |
| --- | --- |
| [backend/app/main.py](../backend/app/main.py) | API FastAPI versionada, CORS y errores. |
| [backend/app/dependencies/access.py](../backend/app/dependencies/access.py) | Sesión, contexto y controles RBAC. |
| [backend/app/modules](../backend/app/modules) | Autenticación, usuarios, negocios, sucursales, roles y auditoría. |
| [backend/alembic/versions](../backend/alembic/versions) | `0001` para el esquema y `0002` para aceptación de membresías. |
| [frontend/src/layouts](../frontend/src/layouts) | Navegación y contexto de los paneles. |
| [frontend/src/features](../frontend/src/features) | Acceso, cuenta, dashboards y administración. |
| [frontend/src/app/globals.css](../frontend/src/app/globals.css) | Design tokens Dark Beauty. |
| [backend/tests](../backend/tests), [frontend/tests](../frontend/tests) | Pruebas de API y Playwright. |
| [CI](../.github/workflows/ci.yml) | Workflow para push y pull request a `main`. |

El esquema OpenAPI contiene 54 operaciones. El catálogo de API documenta sus rutas y los encabezados de sesión y contexto. El modelo de datos incluye el diagrama Mermaid y el procedimiento para ensayar una migración a PostgreSQL. [Catálogo de API](API.md) · [Modelo de datos](BASE_DE_DATOS.md)

## Resultados

| Verificación | Resultado local |
| --- | --- |
| Alembic | `upgrade head`, `downgrade base`, nueva subida y `alembic check` aprobados en una base desechable. Desarrollo actualizado a `0002`. |
| Catálogo y datos demo | Dos ejecuciones consecutivas de ambos seeds verificadas. La segunda carga demo conservó 2 negocios, 3 sucursales y 6 usuarios ficticios. |
| Backend | 19 pruebas aprobadas. Cobertura de líneas y ramas combinadas de **90,21 %**, sobre el objetivo del 85 %. |
| Playwright | 3 pruebas aprobadas y código de salida 0. Validación y selección de contexto, permisos y drawer móvil, alta completa con invitación y acceso de la propietaria. En este entorno fue necesario detener los servidores de prueba al terminar las aserciones. |
| Validación de código | Ruff, formato de Ruff, ESLint, TypeScript estricto y Prettier aprobados. |
| Compilación | `next build` aprobado con Next.js 16.5.0 y salida standalone. |
| Docker | Configuración Compose validada. El daemon local no estaba disponible para ejecutar los contenedores. |

## Ejecutar en Windows

Desde la raíz, ejecuta `./scripts/setup.ps1`. Después, desde `backend`:

```powershell
../.venv/Scripts/python.exe -m app.cli create-superadmin
../.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

En otra terminal, desde `frontend`, ejecuta `npm.cmd run dev` y abre [el acceso local](http://localhost:3000/acceso).

Para cargar Bella Studio y Glamour Nails, ejecuta `../.venv/Scripts/python.exe -m app.cli demo` desde `backend`. El comando solicita una contraseña de demostración. Consulta [la instalación local](INSTALACION_LOCAL.md) para Linux y Docker.

## Límites y Fase 2

- El adjunto contenía la especificación escrita. La interfaz se diseñó con la paleta y la distribución descritas, sin la imagen mencionada en el texto.
- La verificación se ejecutó en Windows. Quedan por comprobar Linux, el workflow remoto de GitHub Actions, el envío por un servidor SMTP real y el funcionamiento con PostgreSQL.
- Quedan por validar la capacidad bajo carga sostenida, restauración y retención de datos antes de un despliegue productivo. Los roles globales incorporados se consultan en el panel y el alta inicial de superadministradores se realiza con la CLI.
- Para la Fase 2, prioriza gestión comercial de planes y suscripciones, correo con cola transaccional y respaldos con restauración probada. Implementa el acceso excepcional de soporte con autorización, motivo, expiración y auditoría.

