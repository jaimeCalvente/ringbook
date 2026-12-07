# Medidas técnicas y organizativas (art. 32 RGPD)

**BORRADOR para revisión por un abogado. Solo hechos; las cuestiones abiertas se marcan con [ABIERTO].**

_Generado con `python -m ringbook.tom --write` a partir del código y de los perfiles; no editar a mano._

## 1. Acceso y autorización (confidencialidad)

- Dos roles: `staff` (bandeja, llamadas, reservas) y `admin` (además ajustes, solicitudes de privacidad y registro de auditoría). Cada función de administración comprueba el rol en el servidor.
- Contraseñas: al menos 10 caracteres, guardadas como hash scrypt (n=16384, r=8, p=1) con sal aleatoria.
- Bloqueo: tras 5 contraseñas incorrectas seguidas el usuario se bloquea 15 minutos (también los nombres desconocidos); además, como máximo 10 intentos de acceso por dirección en 5 minutos.
- Sesiones: cookie firmada (HttpOnly, SameSite=Strict, Secure fuera del modo demo), válida 10 horas, token CSRF en cada cambio. Un cambio de contraseña o desactivar o borrar una cuenta cierra todas sus sesiones en la siguiente solicitud.
- Abrir transcripciones, reproducir grabaciones y mostrar números, y cada cambio, reserva, exportación y borrado, quedan en el registro de auditoría (id de llamada, nombres de campo, recuentos; nunca texto de transcripciones ni números).
- Acceso físico a locales y servidores, acceso de administrador al servidor: [ABIERTO]

## 2. Transferencia y transmisión

- El servicio solo es accesible por TLS (Caddy con certificado de Let's Encrypt); las respuestas llevan HSTS. Las cabeceras de reenvío solo se aceptan de las direcciones de proxy configuradas.
- Las solicitudes entrantes de Twilio se comprueban con su firma y la URL pública; las subidas de centralitas y los webhooks llevan firma HMAC-SHA256 con marca de tiempo (tolerancia 5 minutos, cada firma vale una vez).
- El tamaño de las solicitudes está limitado (64 KB para JSON, 50 MB para subidas); las cabeceras Host se comprueban contra una lista; las solicitudes entre sitios se rechazan.
- Las grabaciones solo se descargan de la dirección de API de Twilio y después se borran en Twilio (por defecto).

## 3. Cifrado y seudonimización

- Las grabaciones, transcripciones, clasificaciones, datos extraídos, resúmenes, números de llamada y el nombre, teléfono, dirección, detalles y notas del libro de trabajos se cifran con Fernet (AES-128-CBC con HMAC-SHA256). Las claves proceden del entorno del servidor, nunca de un archivo en la carpeta de datos; fuera del modo demo el servicio no arranca sin ellas.
- Las claves se rotan con `python -m ringbook.crypto rotate`; la nueva va primero y la antigua se conserva hasta que caduquen las copias hechas con ella.
- Los números usados para encontrar los registros de una persona se guardan como HMAC-SHA256 con clave propia (búsqueda, registro de auditoría); SQLite sobrescribe el contenido borrado (`secure_delete`).
- Los registros enmascaran los números de teléfono. Los avisos (correo, SMS, chat) llevan el motivo y un enlace, nunca texto de transcripciones ni el número de quien llama.

## 4. Minimización y supresión

- Un valor solo se acepta si las palabras citadas están en la transcripción y concuerdan con el valor (comprobado en el código, no por el modelo); todo lo demás va al personal.
- Spam y llamadas muy cortas: la grabación y la transcripción se borran de inmediato; solo se conservan la hora, la duración y el número.
- Una ejecución cada hora borra las grabaciones, luego las transcripciones con sus citas y después los registros de llamadas y las reservas del libro de trabajos según los plazos del perfil (tabla abajo). Las copias de seguridad se conservan 30 días.
- Acceso y supresión para un número de teléfono: Ajustes, Privacidad (véase 08-dsar-procedure.md).

## 5. Disponibilidad, resiliencia y recuperación

- Cada llamada se procesa en pasos persistentes (reintento tras un fallo, un bloqueo contra el doble procesamiento); las llamadas sin respuesta llegan siempre a la bandeja.
- Copia de seguridad cifrada cada noche (restic) en un almacenamiento de la UE, comprobación de integridad, manifiesto con recuentos y simulacro de restauración documentado; el endpoint de salud informa de la antigüedad de la última copia y del último simulacro.
- Ubicación y certificaciones del proveedor de alojamiento, tiempo objetivo de recuperación: [ABIERTO]

## 6. Instrucciones y pruebas

- Las instrucciones del responsable son el perfil (modo de grabación, plazos, enrutado de modelos, destino de las reservas) y las variables de entorno; la página de ajustes muestra lo que está vigente.
- Pruebas automáticas y una evaluación con 144 llamadas sintéticas en tres idiomas se ejecutan en cada cambio; la evaluación simulada no puede hacer ninguna reserva falsa.
- Formación del personal, compromisos de confidencialidad, acuerdo con los representantes de los trabajadores: [ABIERTO]

## 7. Configuración de los perfiles incluidos

### Plazos de conservación

| Perfil | Grabaciones | Transcripciones | Registros de llamadas | Libro de trabajos |
| --- | --- | --- | --- | --- |
| Kühn Hausgeräteservice | 72 horas | 30 días | 180 días | 365 días |
| Clínica Dental Marqués Soler | 24 horas | 7 días | 90 días | 180 días |
| Whitlock Hair | 48 horas | 14 días | 90 días | 365 días |
| Kanzlei Albers Voss | 24 horas | 14 días | 60 días | 365 días |
| Hollweg Verpackungsmaschinen | 72 horas | 30 días | 365 días | 730 días |

### Procesamiento por modelos de voz y de lenguaje

| Perfil | Procesamiento por modelos | Servidores que pueden recibir datos de llamadas |
| --- | --- | --- |
| Kühn Hausgeräteservice | solo local (loopback y direcciones privadas) | ninguno |
| Clínica Dental Marqués Soler | solo local (loopback y direcciones privadas) | ninguno |
| Whitlock Hair | lista de servidores | `api.mistral.ai` |
| Kanzlei Albers Voss | solo local (loopback y direcciones privadas) | ninguno |
| Hollweg Verpackungsmaschinen | solo local (loopback y direcciones privadas) | ninguno |
