# Nota sobre el Reglamento de IA (Reglamento (UE) 2024/1689)

**BORRADOR para revisión por un abogado.** Solo hechos. Las cuestiones abiertas se marcan con [ABIERTO].

## Qué es Ringbook y qué no

- Ringbook **no** mantiene una conversación con quien llama y no se hace pasar por una persona. Una persona contesta la llamada. Lo que oyen quienes llaman de Ringbook son textos fijos que escribe el negocio en su perfil (aviso de consentimiento, aviso de que no se graba, aviso de buzón de voz), leídos por la voz de síntesis de Twilio, y opcionalmente un SMS (enlace de reserva, agradecimiento tras un mensaje de voz), desactivado por defecto.
- Cada uno de esos textos dice que es un mensaje automático, en alemán, inglés y español. Una prueba falla si un perfil incluido tiene un texto para quien llama sin esa indicación.
- La IA se usa después de la llamada, sobre la grabación: reconocimiento de voz y un modelo de lenguaje que clasifica la llamada y propone datos de reserva. La salida del modelo no se muestra como un hecho: el código comprueba cada valor con lo dicho y una reserva solo se hace si pasan todas las comprobaciones; si no, decide el personal. No hay reconocimiento de emociones, ni identificación biométrica (la voz no se usa para identificar a nadie), ni puntuación de quien llama ni de los empleados.

## Cuestiones

- Art. 50.1 (informar de que se interactúa con un sistema de IA): no aplicable, porque Ringbook no interactúa conversando; [ABIERTO: confirmar, y si la voz sintética que lee textos fijos cambia algo] (art. 50, apartados 2 y 4).
- Clasificación del sistema y del papel del negocio como responsable del despliegue; no se pretende ningún uso del anexo III [ABIERTO: confirmar por perfil, en particular para llamadas de empleados].
- Art. 4 (alfabetización en IA) para el personal del negocio [ABIERTO: formación].
- Obligaciones propias de los proveedores de modelos de voz y de lenguaje si se permite un servidor en la nube (enrutado `allowlist`, `02-subprocessors.md`) [ABIERTO].

## Los textos

Los textos exactos de cada perfil, en cada idioma, están citados en `05-recording-notice.md`.
