# API REST

La Fase 5.2 publica cotización y configuración POS, cambio versionado de precio, solicitud de compensación y revisión del cierre a través de las autorizaciones existentes. [Entrega de la Fase 5.2](FASE_5_2_ENTREGA.md)

OpenAPI incorpora el dashboard, antigüedad, estados de cuenta, autorizaciones, ajustes, conciliación y comprobantes financieros. Las escrituras idempotentes se identifican con `Idempotency-Key`. [Dashboard](DASHBOARD_FINANCIERO.md) · [Autorizaciones](AUTORIZACIONES_FINANCIERAS.md) · [Conciliación](CONCILIACION_FINANCIERA.md)

## Punto de venta y caja

Las rutas bajo `/api/v1/tenant` usan sesión, permisos y alcance de sucursal. Las operaciones monetarias reciben `Idempotency-Key`. Los cambios de venta comprueban su versión.

| Recurso | Rutas |
| --- | --- |
| Catálogo y configuración | `/pos/catalog`, `/pos/products`, `/pos/settings`, `/payment-methods` |
| Ventas y anticipos | `/sales`, `/sales/{id}`, `/sales/from-appointment/{id}`, `/pos/pending-accounts` y las acciones de cobro, conciliación, suspensión, anulación y devolución |
| Caja | `/cash-registers`, `/cash-sessions`, `/cash-transfers` |
| Finanzas | `/receivables`, `/expenses`, `/other-income`, `/finance/entries/{id}/reverse` |
| Liquidaciones | `/commissions`, `/commissions/my`, `/tips`, `/commission-settlements`, `/tip-settlements` |
| Comprobantes y reportes | `/sales/{id}/receipt`, `/sales/{id}/receipts`, `/reports/{sales|cash|expenses|receivables|commissions|profitability}` |

## Estabilización de agenda

- `WS /tenant/calendar/live?scope=tenant:sucursal&after=secuencia` envía invalidaciones autenticadas.
- `POST /tenant/appointments/{id}/reschedule?preview=true` verifica un cambio sin persistirlo. El campo `step_id` selecciona el servicio a ajustar.
- `GET /tenant/appointment-series` lista series y `POST /tenant/appointment-series/{id}/reschedule/{occurrence}` mueve ocurrencias futuras en conjunto.
- `GET /tenant/appointments/{id}/communications` proyecta el historial. `POST /tenant/appointments/{id}/communications/{message}/resend` encola un reenvío. La respuesta 202 indica encolado.
- `POST /tenant/deposits/{id}/refund` registra una devolución ya realizada. El registro de anticipo acepta una clave idempotente opcional.
- `GET /tenant/reports/consolidated-appointments` acepta parámetros `branch_id` repetidos y formatos JSON, CSV, Excel y PDF.

## Agenda y reservaciones de la Fase 4

Las rutas usan el prefijo `/api/v1`. El identificador de cliente y los filtros de citas se validan con el tenant y las sucursales de sesión.

| Recurso | Operaciones |
| --- | --- |
| Agenda | `GET /tenant/calendar`, `/calendar/specialists`, `/calendar/resources`, `/calendar/my-agenda`, `/calendar/options/{kind}` |
| Citas | `GET` y `POST /tenant/appointments`, `GET` y `PATCH /tenant/appointments/{id}`, `GET /tenant/appointments/{id}/history`, `GET /tenant/customers/{id}/appointments` |
| Acciones de cita | `POST /tenant/appointments/{id}/{acción}` para confirmación, llegada, inicio, finalización, cancelación, ausencia y reprogramación. `POST /tenant/appointments/{id}/steps/{step_id}` para estados del servicio. |
| Disponibilidad | `POST /tenant/availability/search`, `/availability/validate`, `/availability/packages` |
| Anticipos | `GET` y `POST /tenant/appointments/{id}/deposits`, `POST /tenant/deposits/{id}/{confirm|reject}`, `GET /tenant/deposits/{id}/attachment` |
| Lista de espera | `GET` y `POST /tenant/waitlist`, `PATCH /tenant/waitlist/{id}`, `POST /tenant/waitlist/{id}/{offer|convert|cancel}` |
| Series | `POST /tenant/appointment-series/preview`, `POST /tenant/appointment-series`, `POST /tenant/appointment-series/{id}/cancel` |
| Portal | `GET /public/businesses/{slug}/booking-options`, `POST /public/businesses/{slug}/{availability|holds|appointments}`, `DELETE /public/businesses/{slug}/holds/{id}` |
| Gestión pública | `GET /public/appointments/manage`, `POST /public/appointments/{cancel|reschedule}` |
| Reportes | `GET /tenant/reports/{appointments|occupancy|cancellations|resources}` |

Creación, retención y series aceptan `Idempotency-Key`. Las operaciones de la retención exigen `X-Booking-Session`. La gestión pública exige `X-Booking-Token`. Las modificaciones de citas llevan su versión actual.

Swagger local está en [localhost:8000/docs](http://localhost:8000/docs) y el esquema está en [localhost:8000/openapi.json](http://localhost:8000/openapi.json). Los ejemplos de escritura deben enviar `Origin: http://localhost:3000` y `X-Raiz-Request: 1`, además de las cookies en operaciones autenticadas. Los paneles hacen estas solicitudes desde el mismo origen a través del proxy de Next.js.

Todas las rutas de la tabla están bajo `/api/v1`.

| Grupo | Rutas |
| --- | --- |
| Sistema | GET `/health`, `/ready` |
| Identidad | POST `/auth/login`, `/auth/logout`, `/auth/refresh`. GET `/auth/me` |
| Contexto | POST `/auth/select-tenant`, `/auth/select-branch`, `/auth/select-platform` |
| Cuenta | POST `/auth/forgot-password`, `/auth/reset-password`, `/auth/change-password`, `/auth/request-verification`, `/auth/verify-email`, `/auth/accept-invitation` |
| Doble factor | POST `/auth/mfa/setup`, `/auth/mfa/verify`, `/auth/mfa/disable` |
| Sesiones | GET `/auth/sessions`. DELETE `/auth/sessions/{id}` |
| Plataforma | GET `/platform/dashboard`, `/platform/tenants`, `/platform/tenants/{id}`, `/platform/branches`, `/platform/users`, `/platform/roles`, `/platform/audit`. POST `/platform/tenants`, `/platform/tenants/{id}/activate`, `/platform/tenants/{id}/suspend`, `/platform/tenants/{id}/archive`, `/platform/tenants/{id}/reinvite-owner`. PATCH `/platform/tenants/{id}`, `/platform/users/{id}` |
| Negocio | GET `/tenant/dashboard`, `/tenant/profile`, `/tenant/settings`, `/tenant/theme`, `/tenant/branches`, `/tenant/users`, `/tenant/roles`, `/tenant/permissions`, `/tenant/audit`, `/tenant/notifications`. POST `/tenant/branches`, `/tenant/users/invite`, `/tenant/users/{id}/reinvite`, `/tenant/roles`. PATCH `/tenant/profile`, `/tenant/settings`, `/tenant/branches/{id}`, `/tenant/users/{id}`, `/tenant/roles/{id}` |
| Público | GET `/public/businesses/{slug}` |

Los listados paginados aceptan `page` y `size` (1 a 100), y devuelven `items`, `total`, `page` y `size`. Los listados de negocio, sucursales y usuarios ofrecen `q`. Negocios de plataforma acepta `status`. Los errores usan `detail` y las validaciones incluyen rutas de campos en `fields`. Las respuestas habituales incluyen 201 para creación, 401 para sesión inválida, 403 para acceso denegado, 404 para registros fuera del alcance, 409 para conflictos, 422 para validaciones y 429 para límites de solicitudes.

## Invitaciones de propietarios

`POST /platform/tenants` devuelve la invitación inicial junto con el negocio. Las rutas de historial, generación y revocación requieren `platform.tenants.create` en el contexto de plataforma.

| Operación | Ruta |
| --- | --- |
| Consultar historial paginado, disponibilidad de SMTP y acciones permitidas | `GET /platform/tenants/{id}/invitations` |
| Generar otro enlace del propietario | `POST /platform/tenants/{id}/invitations` con `{}` |
| Generar otro enlace y enviarlo por correo | `POST /platform/tenants/{id}/invitations` con `{"send_email": true}` |
| Revocar una invitación pendiente | `DELETE /platform/tenants/{id}/invitations/{invitation_id}` |
| Validar el enlace y consultar el nombre del negocio sin consumirlo | `POST /auth/invitation-info` con `token` en el cuerpo |
| Aceptar y activar la cuenta | `POST /auth/accept-invitation` con `token`, `password` y `password_confirmation` |

El historial devuelve `status` y `delivery_status` por separado. `activation_link` figura únicamente en las respuestas que generan un enlace. Si SMTP está ausente, la solicitud de reenvío responde 409 y el enlace pendiente conserva su vigencia.

## API comercial de la Fase 2

| Dominio | Rutas raíz bajo `/api/v1` |
| --- | --- |
| Planes y entitlements | `/platform/plans`, `/platform/features`, `/tenant/subscription/features` |
| Suscripciones y solicitudes | `/platform/subscriptions`, `/platform/subscription-requests`, `/tenant/subscription` |
| Documentos y pagos | `/platform/billing`, `/platform/payments`, `/tenant/billing`, `/tenant/payments`, `/tenant/billing-export` |
| Correo | `/platform/settings/smtp`, `/platform/email-templates`, `POST /platform/email-templates/{id}/preview`, `POST /platform/email-templates/{id}/test`, `/platform/email-deliveries` |
| Notificaciones | `/platform/notifications`, `/tenant/notifications` y sus contadores `/unread` |
| Soporte | `/platform/support/tickets`, `/tenant/support/tickets` |
| Respaldos | `/platform/backups`, `POST /platform/backups/{id}/download` con reautenticación |
| Reportes | `/platform/commercial-dashboard`, `/platform/reports/{name}`, `/platform/reports/{name}/export` |
| Administración | `/platform/users`, `/platform/sessions`, `/platform/settings`, `/platform/system` |

El esquema OpenAPI lista mecanismos de consulta y mutación, sus parámetros y cuerpos. Para reportes se puede activar `demo=true` y consultar solo los negocios ficticios.

## Estabilización de la Fase 2.1

| Área | Operaciones bajo `/api/v1` |
| --- | --- |
| Apariencia pública | `GET /public/appearance`, `GET /public/logos/{id}`, `DELETE /platform/settings/appearance` |
| Identidad del salón | `GET /tenant/theme`, `PUT /tenant/settings/logo`, `DELETE /tenant/settings/logo` |
| Cuotas | `GET /tenant/subscription/usage`, `GET /platform/tenants/{id}/storage` |
| Correo | `GET /platform/email-outbox`, `GET /platform/email-deliveries`, `POST /platform/email-deliveries/{id}/retry` |
| Operaciones | `POST /platform/subscriptions/{id}/suspend`, `GET /platform/system`, `GET /health`, `GET /ready` |

Las respuestas de la API incluyen `X-Request-ID` para diagnóstico. Las rutas públicas devuelven únicamente la información destinada al acceso público.

## Operación del salón

| Módulo | Rutas raíz bajo `/api/v1` |
| --- | --- |
| Catálogo | `/tenant/service-categories`, `/tenant/services`, `/tenant/service-addons`, `/tenant/service-packages` |
| Estimación | `POST /tenant/services/estimate`, `GET /tenant/services/{id}/material-estimate`, `POST /tenant/commission-rules/preview` |
| Personal | `/tenant/employees`, `/tenant/specialists`, `/tenant/schedule-templates`, `/tenant/employees/{id}/schedules`, `/tenant/employees/{id}/absences` |
| Disponibilidad | `/tenant/availability/specialists`, `POST /tenant/availability/preview` |
| Expedientes | `/tenant/customers`, `/tenant/customers/{id}/notes`, `/tenant/customers/{id}/consents`, `/tenant/customers/merge`, `/tenant/customers/export` |
| Recursos y políticas | `/tenant/resources`, `/tenant/resources/{id}/blocks`, `/tenant/booking-settings`, `/tenant/branches/{id}/business-hours` |
| Archivos | `/tenant/media`, `/tenant/media/folders`, `/tenant/media/upload`, `/tenant/galleries` |
| Portal | `/public/businesses/{slug}/services`, `/specialists`, `/branches`, `/gallery`, `/media/{id}` bajo el mismo negocio |

OpenAPI enumera cada verbo y esquema. Las estimaciones y los horarios se prepararon para ser reutilizados por la agenda futura.
## Cierre operativo de la Fase 3.1

Los cambios de horario se preparan con `POST /tenant/schedule-changes/preview` y se confirman con `POST /tenant/schedule-changes/apply`. El segundo endpoint recibe el mismo cuerpo y la huella devuelta en la vista previa. Los catálogos usan `/tenant/operational-catalogs/{tipo}` y el selector de clientes usa `/tenant/customers/options`.

Para preparar una cita, el estimador detallado usa `POST /tenant/services/estimate-detail`. La consulta por intervalo usa `POST /tenant/availability/candidates` y los paquetes usan `/tenant/service-packages/{id}/estimate` y `/tenant/service-packages/{id}/availability`. [Motor de disponibilidad](MOTOR_DISPONIBILIDAD.md)

## Operaciones de la Fase 6

Swagger UI enumera estas operaciones en el grupo Inventario. Las transacciones que cambian datos usan `Idempotency-Key`. La exportación registra una auditoría de descarga. Los parámetros de moneda y cantidad usan unidades menores y milésimas respectivamente.

| Método | Ruta |
| --- | --- |
| GET | `/api/v1/tenant/inventory/catalog` |
| POST | `/api/v1/tenant/inventory/catalog/entries` |
| POST | `/api/v1/tenant/inventory/catalog/items` |
| GET, PUT | `/api/v1/tenant/inventory/settings/{branch_id}/alerts` |
| GET, POST | `/api/v1/tenant/inventory/warehouses` |
| GET, PUT | `/api/v1/tenant/inventory/openings/{branch_id}` |
| POST | `/api/v1/tenant/inventory/openings/{branch_id}/confirm` |
| GET | `/api/v1/tenant/inventory/stock` |
| POST | `/api/v1/tenant/inventory/lots/{identifier}/status` |
| GET | `/api/v1/tenant/inventory/kardex` |
| POST | `/api/v1/tenant/inventory/reports/kardex.csv` |
| GET | `/api/v1/tenant/inventory/documents` |
| GET, POST | `/api/v1/tenant/inventory/suppliers` |
| PUT | `/api/v1/tenant/inventory/suppliers/{identifier}/catalog` |
| POST | `/api/v1/tenant/inventory/purchases` |
| POST | `/api/v1/tenant/inventory/purchases/{identifier}/status/{action}` |
| POST | `/api/v1/tenant/inventory/purchases/{identifier}/receipts` |
| GET | `/api/v1/tenant/inventory/payables` |
| POST | `/api/v1/tenant/inventory/payables/{identifier}/payments` |
| POST | `/api/v1/tenant/inventory/transfers` |
| POST | `/api/v1/tenant/inventory/transfers/{identifier}/dispatch` |
| POST | `/api/v1/tenant/inventory/transfers/{identifier}/receipts` |
| POST | `/api/v1/tenant/inventory/transfers/{identifier}/resolve` |
| POST | `/api/v1/tenant/inventory/counts` |
| POST | `/api/v1/tenant/inventory/counts/{identifier}/submit` |
| POST | `/api/v1/tenant/inventory/counts/{identifier}/confirm` |
| GET | `/api/v1/tenant/inventory/attachments/{kind}/{identifier}` |
| GET | `/api/v1/tenant/inventory/sales/{sale_id}/status` |
| POST | `/api/v1/tenant/inventory/sales/{sale_id}/lines/{identifier}/reserve` |
| POST | `/api/v1/tenant/inventory/sales/{sale_id}/lines/{identifier}/release` |
| POST | `/api/v1/tenant/inventory/sales/{sale_id}/lines/{identifier}/deliver` |
| POST | `/api/v1/tenant/inventory/sales/{sale_id}/lines/{identifier}/perform` |
| GET | `/api/v1/tenant/inventory/fulfillments` |
| POST | `/api/v1/tenant/inventory/consumptions/{identifier}/record` |
| POST | `/api/v1/tenant/inventory/sales/{sale_id}/lines/{identifier}/returns` |
| GET | `/api/v1/tenant/inventory/reports/summary` |
| GET | `/api/v1/tenant/inventory/reports/replenishment` |
| GET | `/api/v1/tenant/inventory/documents/{identifier}/history` |
| POST | `/api/v1/tenant/inventory/purchases/{identifier}/returns` |
| POST | `/api/v1/tenant/inventory/purchases/{identifier}/supplier-credits` |

## Operaciones nuevas de la Fase 6.1

| Método | Ruta |
| --- | --- |
| POST | `/api/v1/tenant/inventory/transfers/{identifier}/status/{action}` |
| GET, PUT | `/api/v1/tenant/inventory/counts/policy` |
| GET | `/api/v1/tenant/inventory/counts/assignees` |
| PUT | `/api/v1/tenant/inventory/counts/{identifier}/readings` |
| GET | `/api/v1/tenant/inventory/reports/historical` |
| POST | `/api/v1/tenant/inventory/reports/historical/{format}` |
| POST | `/api/v1/tenant/inventory/reports/kardex/{format}` |
| GET | `/api/v1/tenant/inventory/payables/{identifier}/history` |
| GET | `/api/v1/tenant/inventory/reports/supplier-statement` |
| POST | `/api/v1/tenant/inventory/reports/supplier-statement/{format}` |
| GET | `/api/v1/tenant/inventory/reports/profitability` |
| POST | `/api/v1/tenant/inventory/reports/profitability/{format}` |
| GET | `/api/v1/tenant/inventory/kardex/{identifier}/origin` |
