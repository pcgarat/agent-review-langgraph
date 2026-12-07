# ADR-0041 — El sistema arranca entero, con las credenciales probadas

- **Estado:** Aceptado (el arranque de todo el Compose, sustituido por [ADR-0056](0056-el-escritorio-arranca-el-resto.md))
- **Fecha:** 2026-12-03

Spec: [037](../iniciativas/archivo/037-arranque-en-una-orden/spec.md). Sustituye el
*opt-in* por perfil de [ADR-0020](0020-panel-como-servicio-aparte.md), la
consecuencia de [ADR-0028](0028-cli-claude-fuera-del-worker.md) sobre
`docker compose up` sin perfil y el «servicio del perfil `claude`» de
[ADR-0037](0037-la-skill-con-un-backend-ajeno.md) §2. Amplía el descriptor de
[ADR-0022](0022-contrato-de-secretos-declarado.md) con un quinto campo.

## Contexto

Arrancar el sistema pedía saber qué perfil de Compose levantar (`panel`,
`claude`, los dos o ninguno) y en qué orden ejecutar `make bootstrap`,
`make apparmor` y `make claude`. `make help` listaba 38 objetivos.
Con el motor elegido desde el panel
([036](../iniciativas/archivo/036-motor-elegido-desde-el-panel/spec.md)), el panel y
`claude-runner` dejan de ser extras: un perfil olvidado deja un motor sin
servicio, y el fallo aparece en la primera review, no al arrancar.

Las credenciales fallaban igual de tarde. Un token de VCS caducado o una clave
del clúster rotada se descubrían en la DLQ. La sesión de Claude Code caducaba a
ciegas a las 12 h, aunque el token siguiera valiendo, y un token revocado no se
detectaba hasta que el CLI fallaba sin un motivo clasificado.

## Decisión

1. **Compose no tiene perfiles.** `docker compose up` levanta todos los
   servicios, incluidos el panel, `claude-runner` y el gateway del clúster. Lo
   que un motor no usa se queda parado, sin coste.
2. **`make up` es la única orden de arranque** (`scripts/up.py up`). Prepara el
   entorno, comprueba las credenciales, materializa `.env`, carga el perfil
   AppArmor si falta, levanta todo con `--build`, espera a que los servicios
   estén sanos, comprueba la sesión de Claude Code y termina con la URL del panel.
   `make help` muestra seis órdenes (`up`, `down`, `status`, `logs`, `test` y
   `ci`). `make help-all` muestra el resto.
3. **Cada `Secret` declara su origen**: `tercero` (lo emite otro sistema: VCS,
   LLM, Teams, clúster, registro) o `interno` (lo comparten nuestros servicios).
   Es obligatorio y no tiene valor por defecto. `make up` genera los internos
   que faltan y prueba los de terceros contra su emisor. Un tercero que falta o
   falla se pide en la terminal, sin eco. El valor nuevo se prueba y se guarda
   cifrado en `secrets/dev.env` ([ADR-0039](0039-secretos-versionados-con-sops.md)).
   Sin terminal, `make up` no pregunta: lista lo que falla y sale con 1.
4. **La sesión de Claude Code no caduca a ciegas.** `CLAUDE_SESSION_TTL_S` vale
   `0` por defecto: la sesión vale hasta que el token falla. La validez se
   comprueba con una llamada real al CLI (`POST /session/check`: un turno, sin
   herramientas). Lo hacen `make up`, el panel al guardar un token, que no lo
   guarda si no pasa, y `claude-runner` cuando una ejecución cae sin motivo
   clasificado. En ese último caso, si el token no vale, el runner borra la
   sesión y responde `409`. El worker aparca el job como `session` sin gastar
   un intento.
5. **El panel solo puede comprobar.** Recibe `CLAUDE_CHECK_TOKEN`, un bearer que
   `claude-runner` acepta en `/session/check` y en ningún otro endpoint, como
   `SANDBOX_CONSOLE_TOKEN` en la consola del sandbox.

## Consecuencias

- Un arranque sano levanta los dos motores. El que no se usa no gasta nada; solo
  ocupa memoria y una imagen más que construir.
- El descriptor `Secret` tiene cinco campos. ADR-0022 pedía revisar la decisión
  antes de un quinto. `origin` no es un caso especial del contrato de arranque:
  `secrets_for` no lo lee. Es la fuente de qué se prueba y qué se genera, que de
  otro modo sería una segunda lista en un script, el fallo que ADR-0022 evita.
- Un host con AppArmor necesita el perfil de
  [ADR-0040](0040-perfil-apparmor-del-runner.md) siempre, no solo para el motor
  `claude`. `make up` lo instala y pide `sudo` solo si falta o cambió.
- Una clave LLM rechazada ya no impide arrancar el worker: el sondeo de
  `validate_models` la avisa y el motor `llm` queda sin servicio hasta que se
  renueve.
- Un token de Claude revocado cuesta una llamada de comprobación tras la caída,
  no un intento del job ni una DLQ.
- Las credenciales que `make up` guarda cambian `secrets/dev.env`. El cambio hay
  que commitearlo; `make up` lo recuerda en el resumen.

## Alternativas descartadas

- **Mantener los perfiles y elegir motor en `.env`.** Vuelve a una decisión al
  arrancar que 036 lleva al panel. Cambiar de motor exigiría recrear servicios.
- **Probar las credenciales en cada servicio al arrancar.** Cada proceso fallaría
  por su cuenta, sin terminal donde pedir el valor nuevo, y el worker volvería a
  abortar por una clave del motor que no se usa.
- **Guardar las credenciales pedidas en un fichero local aparte.** Sería otro
  sitio que puede contradecir a `secrets/dev.env`, que es la fuente del entorno
  (ADR-0039).
- **Mantener la caducidad de 12 h.** Obliga a pegar un token que sigue valiendo y
  no detecta uno revocado antes de las 12 h.
- **Dar al panel el bearer del runner para comprobar.** Ese bearer también abre
  `POST /run`. El panel no necesita lanzar ejecuciones.
- **Una lista de qué se prueba en `scripts/up.py`.** Se desincroniza de
  `Settings` en cuanto aparece un secreto nuevo. Con `origin` obligatorio, un
  campo sin origen no se puede declarar.
