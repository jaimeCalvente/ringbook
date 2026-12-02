# Contrato de encargo del tratamiento (art. 28 RGPD), plantilla

**BORRADOR para revisión por un abogado.** Solo hechos. Las cuestiones abiertas se marcan con [ABIERTO].

## 1. Partes

- Responsable: [negocio, forma jurídica, dirección, representante] [ABIERTO]
- Encargado: [operador del servicio Ringbook, forma jurídica, dirección] [ABIERTO: qué empresa opera el servicio para el negocio]
- Contactos de protección de datos de ambas partes [ABIERTO]

## 2. Objeto y duración

El encargado opera Ringbook para el responsable: recibe grabaciones de las llamadas profesionales del responsable, las convierte en texto, las clasifica por tipo, extrae de ellas datos de reserva, comprueba esos datos con lo dicho y crea reservas o deja la llamada en la bandeja del personal del responsable. El contrato dura mientras se preste el servicio [ABIERTO: plazo y preaviso].

## 3. Naturaleza y finalidad del tratamiento

- Recepción de llamadas desviadas a un número de Twilio, grabación solo tras el consentimiento de quien llama (pulsar una tecla), buzón de voz si nadie contesta.
- Almacenamiento cifrado, transcripción, clasificación, extracción de datos de reserva, comprobación de pruebas, reserva en el libro de trabajos integrado o en un destino webhook, avisos al personal (bandeja, correo, opcionalmente SMS y chat), SMS opcionales a quien llama (desactivados por defecto).
- Supresión según los plazos de conservación, y acceso y supresión para un número de teléfono.

## 4. Tipos de datos personales e interesados

- Quien llama: número de teléfono, voz, transcripción, nombre, dirección, cita, datos sobre la solicitud, idioma de la llamada. En el perfil de clínica dental, también datos de salud (art. 9 RGPD), véase la evaluación de impacto.
- Empleados del responsable que atienden: su voz y lo que dicen, y su nombre si lo pronuncian.
- Usuarios de Ringbook del personal: nombre, usuario, hash de contraseña, rol, idioma, entradas del registro de auditoría.

## 5. Instrucciones

El responsable instruye al encargado mediante el perfil del negocio (modo de grabación, plazos de conservación, enrutado de modelos, destino de las reservas) y los ajustes del servidor. La página de ajustes muestra lo que está vigente. Otras instrucciones por escrito [ABIERTO: contacto y forma].

## 6. Confidencialidad

Las personas que tratan los datos están obligadas a la confidencialidad [ABIERTO: compromiso]. Sobre el secreto profesional (§203 StGB, abogados y médicos) véase la evaluación de impacto, apartado de categorías especiales.

## 7. Seguridad

Las medidas técnicas y organizativas están en `03-tom.md` (generado a partir del software y de los perfiles) y forman parte de este contrato. Las medidas que el software no puede conocer figuran allí como [ABIERTO].

## 8. Subencargados

Los subencargados figuran en `02-subprocessors.md`. [ABIERTO: autorización general con aviso de cambios o autorización específica; plazo]. El encargado impone a cada subencargado las mismas obligaciones.

## 9. Apoyo en los derechos de los interesados

Ringbook exporta en JSON todo lo que guarda de un número de teléfono y lo borra a petición (Ajustes, Privacidad), véase `08-dsar-procedure.md`. El encargado traslada sin demora al responsable las solicitudes que reciba [ABIERTO: plazo].

## 10. Apoyo en los arts. 32 a 36

El encargado apoya en seguridad, notificación de violaciones, evaluaciones de impacto y consulta a la autoridad. Notificación de una violación al responsable: [ABIERTO: plazo en horas].

## 11. Supresión y devolución

Los datos se borran según los plazos del perfil (tabla en `03-tom.md`). Las copias de seguridad se conservan durante su plazo y contienen hasta entonces datos ya borrados. Al terminar el contrato el responsable puede exportar sus datos; el encargado borra el resto [ABIERTO: plazo; tratamiento de las copias].

## 12. Pruebas y auditorías

El registro de auditoría y la página de ajustes muestran quién miró qué y qué está vigente. El responsable puede auditar al encargado [ABIERTO: preaviso, frecuencia, costes].

## 13. Transferencias a terceros países

El tratamiento tiene lugar en la UE (alojamiento [ABIERTO: proveedor y país]; cuenta de Twilio en la región de Irlanda). Un servidor de modelos de voz o de lenguaje se usa solo si la `allowlist` del perfil lo nombra (véase `02-subprocessors.md`) [ABIERTO: país de cada servidor y base de la transferencia, si está fuera de la UE/EEE].

## 14. Responsabilidad y costes

[ABIERTO]
