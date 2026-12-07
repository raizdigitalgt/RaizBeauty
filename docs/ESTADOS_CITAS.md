# Estados de citas

~~~mermaid
stateDiagram-v2
    PENDING_CONFIRMATION --> CONFIRMED
    PENDING_DEPOSIT --> CONFIRMED
    PENDING_CONFIRMATION --> CANCELLED
    PENDING_DEPOSIT --> CANCELLED
    CONFIRMED --> CHECKED_IN
    CONFIRMED --> CANCELLED
    CONFIRMED --> NO_SHOW
    CHECKED_IN --> IN_PROGRESS
    IN_PROGRESS --> COMPLETED
~~~

Un servicio puede estar pendiente, en espera, en curso, completado o cancelado. Los pasos guardan sus horas reales cuando pasan a ejecución y finalización. La cita se completa cuando sus servicios están cerrados. La reprogramación es un evento y actualiza la versión. Una atención inmediata admite entrada en CHECKED_IN si las condiciones comerciales de la cita se cumplen.
