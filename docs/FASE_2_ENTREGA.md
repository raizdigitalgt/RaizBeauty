# Entrega de la Fase 2

## Núcleo implementado

El panel conserva las invitaciones manuales y añade planes versionados, catálogo de funcionalidades, suscripciones, cobros, pagos, avisos, soporte y respaldos. Los contratos se controlan de forma independiente del estado administrativo del negocio. El portal del salón muestra condiciones, cupos, documentos, pagos y solicitudes comerciales. Los reportes separan los datos de demostración y permiten exportar CSV, Excel y PDF.

Las rutas nuevas están organizadas en `backend/app/modules/commercial`, `billing`, `communications`, `notifications`, `support`, `automation`, `backups`, `reports` y `settings`. Los componentes visuales se encuentran en `frontend/src/features/commercial`. La migración `0004` agrega las tablas de esos dominios y `0005` agrega activación de plataforma y metadatos de retención.

La API mantiene `/api/v1`. Swagger local incluye los grupos **Comercial SaaS**, **Cobros SaaS**, **Correo electrónico**, **Comunicaciones**, **Soporte**, **Respaldos**, **Reportes**, **Administración de la plataforma** y sus rutas de acceso por negocio.

## Archivos, entidades y rutas

| Dominio | Entidades principales | Módulo y rutas |
| --- | --- | --- |
| Planes y suscripciones | `Plan`, `PlanVersion`, `Feature`, `Subscription`, `SubscriptionPeriod`, `SubscriptionEvent`, `ChangeRequest` | `commercial`, `/platform/plans`, `/platform/features`, `/platform/subscriptions`, `/platform/subscription-requests`, `/tenant/subscription` |
| Cobros y pagos | `BillingDocument`, `Payment`, `Refund` | `billing`, `/platform/billing`, `/platform/payments`, `/tenant/billing`, `/tenant/payments` |
| Correo y avisos | `SMTPSettings`, `EmailTemplate`, `EmailTemplateVersion`, `EmailOutbox`, `EmailDelivery` y la entidad `Notification` ampliada | `communications`, `notifications`, `/platform/settings/smtp`, `/platform/email-templates`, `/platform/email-deliveries`, `/platform/notifications`, `/tenant/notifications` |
| Soporte | `Ticket`, `TicketMessage`, `TicketEvent` | `support`, `/platform/support/tickets`, `/tenant/support/tickets` |
| Operación | `ScheduledJob`, `JobExecution`, `BackupRecord`, `BackupVerification`, `RestoreLog`, `PlatformSettings`, `PlatformActivationToken` | `automation`, `backups`, `settings`, `/platform/backups`, `/platform/settings`, `/platform/system`, `/platform/users`, `/platform/sessions` |
| Reportes | Consultas sobre los dominios comerciales | `reports`, `/platform/commercial-dashboard`, `/platform/reports/{name}` y `/platform/reports/{name}/export` |

Los módulos de la tabla se encuentran en `backend/app/modules`. La interfaz comercial está en `frontend/src/features/commercial` y la ficha de negocios se amplía desde `frontend/src/features/management`. El inventario de 152 operaciones está disponible en `/docs` cuando Swagger está habilitado. Consulta el [resumen de API](API.md) para las rutas de invitaciones que siguen vigentes.

## Procedimientos

- [Actualización desde la Fase 1](MIGRACION_COMERCIAL.md)
- [Planes, cambios, cobros y renovación](PLANES_Y_SUSCRIPCIONES.md)
- [Configuración de SMTP y prueba](CONFIGURACION_SMTP.md)
- [Worker y procesamiento manual](TAREAS_PROGRAMADAS.md)
- [Respaldos y restauración aislada](RESPALDOS_RESTAURACION.md)

Con el entorno configurado según el [README](../README.md), inicia el backend local desde la raíz en PowerShell.

```powershell
cd backend
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m app.cli seed
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

En otra terminal desde la raíz, ejecuta el frontend.

```powershell
cd frontend
npm.cmd run dev
```

Ejecuta el worker desde `backend` en una tercera terminal.

```powershell
..\.venv\Scripts\python.exe -m app.modules.automation.worker
```

Para procesar una sola pasada local, agrega `--once --force` al comando del worker. Para probar una suscripción, registra un negocio con una versión de plan, activa al propietario con la invitación manual y consulta el plan desde el salón. Genera un documento y confirma un pago parcial para comprobar que la fecha se conserva. Liquida el saldo y comprueba que la renovación se registra una sola vez. En **Respaldos**, crea un archivo y usa **Verificar** antes de probar la restauración aislada desde CLI.

## Resultados verificados

| Verificación local | Resultado |
| --- | --- |
| Backend | 39 pruebas aprobadas, 0 fallidas |
| Cobertura de líneas y ramas | 88.59 % con umbral de 85 % |
| Ruff | Análisis y formato aprobados |
| ESLint, TypeScript y Prettier | Aprobados |
| Compilación de producción | `npm run build` aprobada con Next.js 16.5.0 |
| Playwright | 7 recorridos aprobados, 0 fallidos. Cubren invitaciones manuales, menú móvil, contratación, cobro y renovación, aislamiento de soporte, prueba simulada de plantilla y verificación de respaldo |
| Migraciones | `0005 (head)` y `alembic check` aprobados. Se conservaron los conteos de 3 negocios, 7 membresías, 4 sucursales, 6 invitaciones y 34 registros de auditoría de la base local actualizada |
| Worker | Una pasada manual completada con resultado persistido |
| Respaldo y restauración aislada | Archivo SQLite cifrado y verificado. La CLI restauró una copia aislada que conservó la revisión. La verificación detectó un archivo manipulado |
| SMTP | Pruebas con transporte simulado |

La cobertura del backend supera el mínimo de 85 %. La referencia inicial de la Fase 1 era 92.26 % y la cobertura actual queda por debajo del objetivo preferido de 90 %.

## Pendientes y recomendaciones

La entrega de correo se verificó con un transporte simulado. Quedan pendientes la prueba con un proveedor real, el ensayo del despliegue en Linux o Docker y la observabilidad de producción. Algunos acontecimientos comerciales y de soporte generan solo avisos internos aunque exista una plantilla en el catálogo. Los ajustes de apariencia se guardan y su aplicación visual sigue pendiente. El plan admite configurar el límite global de almacenamiento y su aplicación al guardar archivos sigue pendiente. Los archivos externos referenciados por URL requieren su propio respaldo.

Para la Fase 3, conecta las nuevas operaciones de servicios, clientes y especialistas mediante los mismos entitlements y controles de sucursal. Prioriza pruebas de carga y de recuperación con la infraestructura elegida antes de manejar datos reales.

