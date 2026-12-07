# Subencargados del tratamiento

**BORRADOR para revisión por un abogado.** Solo hechos. Las cuestiones abiertas se marcan con [ABIERTO].

| Subencargado | Finalidad | Datos | Ubicación y notas |
| --- | --- | --- | --- |
| Twilio (Twilio Ireland Limited) | Número de teléfono, desvío, grabación, buzón de voz, SMS si se activan | Número de quien llama, audio mientras dura la llamada, la grabación hasta que Ringbook la descarga y la borra (por defecto), contenido de los SMS | Cuenta en la región de Irlanda (`RINGBOOK_TWILIO_API_BASE`). [ABIERTO: adenda de encargo de Twilio y mecanismo de transferencia] |
| Proveedor de alojamiento | Servidor donde corre Ringbook y que guarda la base de datos y el audio cifrados | Todos los datos en forma cifrada; las claves están en el entorno del servidor | [ABIERTO: proveedor, país del centro de datos, contrato] |
| Almacenamiento de copias | Copia cifrada nocturna de base de datos y audio (restic), 30 días | Solo datos cifrados; las claves de la aplicación no se guardan allí | [ABIERTO: proveedor (por ejemplo una Hetzner Storage Box), país, contrato] |
| Proveedor de correo (SMTP) | Avisos al personal | Texto del aviso con enlace, nunca texto de transcripciones ni el número de quien llama | [ABIERTO: proveedor o servidor de correo propio del negocio] |
| Proveedor de modelos de voz y de lenguaje | Transcripción y clasificación, solo si el perfil enruta a un servidor nombrado | Audio de la llamada (voz) y texto de la transcripción (modelo de lenguaje) | Solo con enrutado `allowlist`; véase la tabla. Con `local_only` ningún dato de llamadas sale del servidor |
| Servicio de direcciones (OpenCage GmbH, Berlín), opcional | Comprueba que una dirección oída en la grabación existe (`RINGBOOK_GEOCODER_PROVIDER=opencage`) | Solo el texto de la dirección, nunca el nombre ni el número del cliente; se envía con `no_record=1` | Servidores en la UE (Alemania, Finlandia) según OpenCage; consultas borradas a los seis meses según OpenCage. [ABIERTO: contrato de encargo, confirmar plazo de borrado y `no_record`] |

## Enrutado de modelos por perfil

<!-- generated:routing -->
| Perfil | Procesamiento por modelos | Servidores que pueden recibir datos de llamadas |
| --- | --- | --- |
| Kühn Hausgeräteservice | solo local (loopback y direcciones privadas) | ninguno |
| Clínica Dental Marqués Soler | solo local (loopback y direcciones privadas) | ninguno |
| Whitlock Hair | lista de servidores | `api.mistral.ai` |
| Kanzlei Albers Voss | solo local (loopback y direcciones privadas) | ninguno |
| Hollweg Verpackungsmaschinen | solo local (loopback y direcciones privadas) | ninguno |
<!-- /generated:routing -->

Un servidor de la tabla recibe datos de llamadas solo si el entorno también lo permite (`RINGBOOK_PRIVACY_MODE`, `RINGBOOK_ALLOWED_MODEL_HOSTS`); prevalece lo más estricto entre perfil y entorno. La página de ajustes lista cada servidor que recibe datos de llamadas. Para cada servidor citado: [ABIERTO: empresa, país, contrato, base de la transferencia, si el proveedor usa los datos para entrenar].

## Cambios

[ABIERTO: cómo y cuándo se informa al responsable de un nuevo subencargado]
