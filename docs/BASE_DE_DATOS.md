# Base de datos

La revisión 0012 incorpora 17 tablas de finanzas del salón. Conserva unicidad por cita, paso de atención, aplicación de anticipo, correlativo y sesión de caja abierta. El estado de crédito y los vencimientos se guardan en la propia cuenta de venta.

```mermaid
erDiagram
    APPOINTMENT o|--o| SALE : origina
    SALE ||--|{ SALE_LINE : contiene
    SALE ||--o{ SALE_PAYMENT : recibe
    SALE ||--o{ DEPOSIT_APPLICATION : acredita
    SALE ||--o{ RECEIPT : documenta
    SALE ||--o{ REFUND : conserva
    CASH_REGISTER ||--o{ CASH_SESSION : abre
    CASH_SESSION ||--o{ MOVEMENT : suma
    CASH_SESSION ||--o{ CASH_COUNT : arquea
    SALE_LINE ||--o{ EARNING : reconoce
    SETTLEMENT o|--o{ EARNING : liquida
```

La revisión 0009 añade `appointments`, `appointment_services`, `appointment_allocations`, `appointment_events`, `appointment_deposits`, `reservation_holds`, `booking_idempotency`, `booking_rate_limits`, `public_booking_management_tokens` y `waitlist_entries`. Las ocupaciones identifican una cita o retención y un especialista o recurso. Los índices cubren alcance de agenda, conflictos por intervalo y vencimientos. Los precios usan unidades menores y los instantes se guardan en UTC.

SQLite usa WAL, `busy_timeout=5000` y claves foráneas activas en cada conexión. Se inicia una transacción por operación y las escrituras se serializan con `BEGIN IMMEDIATE` para evitar decisiones contradictorias sobre sucursales y tokens. Las marcas de tiempo se guardan en UTC. Los UUID de registros usan cadenas normalizadas de 36 caracteres.

## Relaciones

```mermaid
erDiagram
    USERS ||--o{ TENANT_MEMBERSHIPS : accede
    TENANTS ||--o{ TENANT_MEMBERSHIPS : autoriza
    TENANTS ||--|| TENANT_SETTINGS : configura
    TENANTS ||--o{ BRANCHES : opera
    BRANCHES ||--o{ BRANCH_MEMBERSHIPS : asigna
    TENANT_MEMBERSHIPS ||--o{ BRANCH_MEMBERSHIPS : limita
    TENANTS o|--o{ ROLES : posee
    TENANT_MEMBERSHIPS ||--o{ MEMBERSHIP_ROLES : recibe
    ROLES ||--o{ MEMBERSHIP_ROLES : concede
    ROLES ||--o{ ROLE_PERMISSIONS : incluye
    PERMISSIONS ||--o{ ROLE_PERMISSIONS : habilita
    USERS ||--o{ PLATFORM_USER_ROLES : recibe
    ROLES ||--o{ PLATFORM_USER_ROLES : concede
    USERS ||--o{ USER_SESSIONS : autentica
    USER_SESSIONS ||--o{ REFRESH_TOKENS : rota
    USERS ||--o{ PASSWORD_RESET_TOKENS : recupera
    USERS ||--o{ EMAIL_VERIFICATION_TOKENS : verifica
    TENANT_MEMBERSHIPS ||--o{ USER_INVITATIONS : invita
    USERS ||--o| USER_MFA : protege
    USERS ||--o{ MFA_RECOVERY_CODES : recupera
    USERS o|--o{ AUDIT_LOGS : origina
    TENANTS o|--o{ AUDIT_LOGS : acota
    BRANCHES o|--o{ AUDIT_LOGS : ubica
    USERS ||--o{ NOTIFICATIONS : recibe
    TENANTS o|--o{ NOTIFICATIONS : acota
    PLATFORM_SETTINGS {
      string id PK
      string key UK
      json value
    }
    LOGIN_ATTEMPTS {
      string id PK
      string category
      string subject
      datetime created_at
    }
```

`PLATFORM_SETTINGS.key` es único y el identificador físico es un UUID, como en el resto del modelo. `LOGIN_ATTEMPTS.subject` contiene un digest que permite contar intentos sin guardar identificadores de entrada en claro. Los roles globales tienen un alcance de plataforma y la relación con tenants es opcional.

## Migraciones

- `0001` crea el esquema inicial y sus índices y restricciones.
- `0002` registra la aceptación de invitaciones y conserva la información de membresías previas.
- `0003` separa revocación, consumo y entrega en `user_invitations`. Los eventos de aceptación de auditoría permiten recuperar el estado de las invitaciones anteriores. La entrega histórica figura como desconocida.

Trabaja desde `backend`. Aplica `python -m alembic upgrade head` en el entorno virtual. Comprueba sincronización con `python -m alembic check`. Revisa las migraciones generadas en particular cuando incluyen tipos personalizados. Ejecuta los descensos únicamente en una base desechable o dentro de una ventana de mantenimiento con respaldo verificado.

## Migración a PostgreSQL

1. Levanta una instancia de pruebas, instala un controlador compatible como Psycopg y configura `DATABASE_URL=postgresql+psycopg://…` mediante secretos del entorno.
2. Aplica Alembic y valida tipos UTC, integridad y consultas de contexto.
3. Prepara una exportación e importación verificable en orden de dependencias. Conserva UUID, marcas UTC y relaciones. Define si se revocarán sesiones durante el corte.
4. Ejecuta pruebas de concurrencia con el nuevo motor, incluidos bloqueos, transiciones, revocación y rotación.
5. Haz un ensayo de restauración y compara conteos, claves e integridad antes de habilitar escrituras en el nuevo motor.

## Entidades operativas

```mermaid
erDiagram
    TENANTS ||--o{ SERVICE_CATEGORIES : organiza
    TENANTS ||--o{ SERVICES : ofrece
    TENANTS ||--o{ SERVICE_ADDONS : configura
    TENANTS ||--o{ SERVICE_PACKAGES : configura
    TENANTS ||--o{ EMPLOYEES : registra
    TENANTS ||--o{ CUSTOMERS : atiende
    CUSTOMERS ||--o{ CUSTOMER_ENTRIES : documenta
    TENANT_MEMBERSHIPS |o--o| EMPLOYEES : vincula
    BRANCHES ||--o{ RESOURCES : aloja
    TENANTS ||--o{ OPERATIONAL_POLICIES : define
    TENANTS ||--o{ MATERIAL_CATALOG : estima
    TENANTS ||--o{ COMMISSION_RULES : configura
    TENANTS ||--o{ MEDIA_FOLDERS : organiza
    PRIVATE_FILES ||--o| MEDIA_ASSETS : contiene
    TENANTS ||--o{ GALLERIES : publica
```

Las relaciones de raíz utilizan claves foráneas. Las variantes, componentes, turnos y asociaciones de configuración se modelan como listas JSON validadas dentro del registro principal. Antes de persistirlas, la API verifica las referencias y su pertenencia al tenant y a la sucursal.

## Entidades de inventario

`0016_inventory` incorpora `inventory_catalog_entries`, `inventory_items`, `inventory_warehouses`, `inventory_openings`, `inventory_lots`, `inventory_movements`, `inventory_documents`, `inventory_document_events`, `inventory_suppliers`, `inventory_payables`, `inventory_supplier_payments`, `inventory_reservations` e `inventory_fulfillments`.

```mermaid
erDiagram
    PRODUCTS ||--o| INVENTORY_ITEMS : amplia
    MATERIAL_CATALOG o|--o| INVENTORY_ITEMS : vincula
    BRANCHES ||--o{ INVENTORY_WAREHOUSES : contiene
    BRANCHES ||--o| INVENTORY_OPENINGS : confirma
    INVENTORY_ITEMS ||--o{ INVENTORY_LOTS : identifica
    INVENTORY_ITEMS ||--o{ INVENTORY_MOVEMENTS : registra
    INVENTORY_WAREHOUSES ||--o{ INVENTORY_MOVEMENTS : ubica
    INVENTORY_SUPPLIERS ||--o{ INVENTORY_DOCUMENTS : abastece
    INVENTORY_DOCUMENTS ||--o{ INVENTORY_DOCUMENT_EVENTS : conserva
    INVENTORY_DOCUMENT_EVENTS ||--o| INVENTORY_PAYABLES : origina
    INVENTORY_PAYABLES ||--o{ INVENTORY_SUPPLIER_PAYMENTS : aplica
    SALE_LINES o|--o| INVENTORY_RESERVATIONS : reserva
```
