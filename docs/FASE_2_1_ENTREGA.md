# Fase 2.1 · Cierre y estabilización comercial

## Implementación

- Apariencia de plataforma persistente. El acceso móvil y de escritorio, el Superadmin y el portal público aplican los recursos y colores configurados. El sistema conserva el contraste de Dark Beauty y permite restaurar la apariencia. Los comprobantes internos incluyen la identidad y el contacto configurados.
- Identidad de salón independiente. Se aplica el alcance del tenant al editar colores, datos comerciales y logotipo. Las cargas de logotipo se rigen por los permisos y el entitlement del plan.
- Cuotas versionadas y medición por categoría. Los paneles del salón y del Superadmin muestran el consumo real. La carga, sustitución y eliminación repercuten en la cuota. El backend bloquea escrituras simultáneas que superarían el límite y cambios a planes con capacidad insuficiente.
- Correos comerciales y de soporte en cola persistente. El worker registra intentos, deduplica eventos por destinatario y respeta las preferencias del salón. El historial muestra estados y errores sanitizados y permite reencolar envíos agotados con autorización.
- Suspensión comercial independiente del estado administrativo. Las validaciones financieras preservan precios, renovaciones idempotentes y referencias de devolución.
- Diagnóstico operativo. El Superadmin ve la actividad real del worker, estados de SMTP y almacenamiento, versión, revisión y último respaldo. La API devuelve un identificador de correlación. Compose declara los tres servicios, volúmenes privados y comprobaciones de salud.

## Archivos y migración

| Área | Archivos principales |
| --- | --- |
| Datos | `backend/alembic/versions/0006_storage_worker_delivery.py` |
| Apariencia | `backend/app/modules/settings/router.py`, `backend/app/modules/tenants/router.py`, `frontend/src/lib/appearance.ts`, `frontend/src/providers/appearance.tsx` |
| Almacenamiento y finanzas | `backend/app/shared/files.py`, `backend/app/modules/commercial/service.py`, `backend/app/modules/billing/router.py`, `backend/app/modules/support/router.py`, `frontend/src/features/commercial/storage.tsx` |
| Correo, worker y observabilidad | `backend/app/modules/communications`, `backend/app/modules/automation`, `backend/app/core/observability.py`, `backend/app/main.py` |
| Operación y pruebas | `docker-compose.yml`, ambos `Dockerfile`, `backend/tests/test_phase_21.py`, `frontend/tests/phase-two-stabilization.spec.ts` |

La revisión `0006` agrega categorías a archivos existentes, referencias de logotipo, preferencias de correo, códigos sanitizados de entrega y el último resultado de los trabajos. Se verificó una actualización desde una copia consistente de la base local en `0005`. Se preservaron los conteos de datos. `foreign_key_check` finalizó sin filas y `alembic check` aprobó el esquema. [Inventario de API](API.md)

## Ejecución local

Usa el Python del entorno virtual desde `backend`. En Windows reemplaza `python` por `..\.venv\Scripts\python.exe` si el entorno no está activado. En Linux usa `../.venv/bin/python`.

```bash
python -m alembic upgrade head
python -m app.cli seed
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Ejecuta `npm run dev` desde `frontend` en otra terminal. Para el worker ejecuta `python -m app.modules.automation.worker` desde `backend`. Usa `--once --force` para una ejecución manual y `--health` para comprobar la actividad del proceso continuo.

## Verificaciones

| Comprobación | Resultado |
| --- | --- |
| Pytest | 56 pruebas aprobadas y 0 fallidas. Se conservaron las 39 pruebas anteriores |
| Coverage.py | 91,71 % de líneas y ramas. Se superó el umbral de 90 % |
| Ruff | Análisis y formato aprobados |
| Playwright | 9 recorridos aprobados, incluidos los 7 anteriores |
| ESLint, TypeScript y Prettier | Aprobados |
| Compilación de producción | Aprobada con Next.js 16.5.0 |
| Migración | `0005` → `0006` sobre una copia local. Se verificaron integridad referencial y 13 conteos antes y después |
| Worker | Una pasada manual dejó salud inactiva. El proceso continuo separado registró un ciclo exitoso y respondió a `--health` |
| SMTP | Simulación de STARTTLS y TLS, autenticación, errores sanitizados, reintento y deduplicación |
| Docker Compose | Configuración válida para `backend`, `worker` y `frontend` |
| OpenAPI | 165 operaciones |

- [Personalización](PERSONALIZACION_VISUAL.md)
- [Cuotas, consumo y eliminación](CONTROL_ALMACENAMIENTO.md)
- [Configuración y simulación SMTP](CONFIGURACION_SMTP.md)
- [Worker y diagnósticos](OBSERVABILIDAD.md)
- [Despliegue y volúmenes privados](INSTALACION_LOCAL.md)

## Límites y siguiente fase

Se usó transporte SMTP simulado. Las invitaciones y la recuperación de contraseña mantienen la entrega inmediata del flujo de autenticación para conservar únicamente el hash del token y los enlaces de un solo uso. Los eventos comerciales y de soporte usan el worker. Una interrupción entre la aceptación SMTP y el registro local puede producir un reintento con el mismo Message-ID.

La configuración de Compose se validó localmente. El daemon de Docker no respondió y WSL devolvió acceso denegado. Queda pendiente el arranque de contenedores, la recuperación después de reinicios y la prueba del proveedor SMTP en el entorno final.

Antes de iniciar la Fase 3, valida el proveedor y los volúmenes en Ubuntu, repite la restauración con una base representativa del tamaño contratado y comprueba la ventana de respaldo. Reutiliza los permisos y entitlements existentes para los primeros módulos del salón.
