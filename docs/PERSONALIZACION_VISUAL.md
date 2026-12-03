# Personalización visual

En **Superadmin → Configuración → General** se editan el nombre de la plataforma, el nombre comercial, el logotipo principal, el favicon y la información de contacto. En **Apariencia** se eligen el logotipo y la imagen de acceso, los colores y los textos de bienvenida y eslogan. Los cambios se guardan en SQLite y las pantallas consultan la API al recargar. **Restaurar apariencia predeterminada** restablece imágenes, colores, favicon y textos visuales. Los datos comerciales y de contacto se conservan.

Usa URLs HTTPS públicas para los recursos de plataforma. El navegador carga las imágenes directamente y respeta su proporción. Mantén los contactos configurados como datos aptos para publicar, ya que aparecen en el acceso y en documentos internos. Los colores se aplican mediante `--primary` y `--accent`. Cuando un color es demasiado oscuro para el fondo actual, se usa su valor Dark Beauty correspondiente.

El negocio edita su identidad desde **Perfil** y **Personalización**. La carga de un logotipo PNG o JPEG en el sistema requiere permisos de configuración y, en planes contratados, `advanced_branding`. Los negocios heredados sin plan mantienen acceso a los ajustes. El nombre, los colores y el contacto se leen dentro del ámbito del negocio. El portal público de un negocio activo muestra sus datos. El logotipo de otro negocio y la configuración global no se modifican al actualizarlo.

Los correos comerciales incluyen la firma de plataforma. Los comprobantes internos incluyen el nombre comercial y los datos de contacto. Los recursos visuales externos se aplican a las pantallas web.
