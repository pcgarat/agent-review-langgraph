Última modificación: 2026-12-06 | Creado: 2026-11-06

# Los secretos viven en el repo, cifrados

> **Estado:** implementada (2026-12-01). Plan y checklist en [plan.md](plan.md) y
> [todo.md](todo.md); SV1–SV20 cerradas.
>
> **Implementada:** 2026-12-01. Vive en `scripts/env.py`, `secrets/dev.env` y
> `.sops.yaml`.
>
> **Entrega objetivo:** un clon limpio del repo, con la llave de age de la persona,
> arranca con `make up` sin pedir un solo valor a mano. Todas las variables de
> entorno de desarrollo están versionadas en `secrets/dev.env`; los valores
> secretos, cifrados. `git clone` + llave = `.env` materializado.
>
> **Revisión del 2026-12-01:** el borrador de noviembre cifraba por lista de
> secretos (D8) y arrastraba el compose de producción (Q5). Esta versión define el
> régimen de cifrado como defecto-cerrado **verificado por test** (§D8), saca el
> compose de producción de la iniciativa (§2, D12) y deja `prod` fuera de lo que se
> materializa ya (§D2). Q4 y Q7 quedaron cerradas el 2026-12-01: el CI no descifra y
> `.sops.yaml` se verifica, no se genera. Las enmiendas se marcan con el número de la
> decisión revisada.
>
> **Enmienda del 2026-12-01 (tras verificar con sops 3.11.0 y age 1.2.1):** el
> invariante 2 pasa a ser una partición completa de las claves del fichero, admite
> valor vacío y se ejecuta también al final de `make env-edit`; `NAN_API_KEY` se
> clasifica (D15); y §5 deja de ser una verificación pendiente y pasa a ser el
> resultado real, que corrige tres afirmaciones del borrador.

---

## 1. Objetivo

Hoy el repo no arranca solo. `.env` está fuera de git
([ADR-0013](../../../adr/0013-secretos-por-entorno-fail-closed.md)), `.env.example`
declara todas las variables con `change-me` y `make bootstrap` remata listando lo
que falta. Cada máquina, cada contenedor de CI y cada recuperación de un portátil
roto empieza con una sesión de copia-pega de tokens por un canal que nadie ha
definido, y dos máquinas pueden correr con valores distintos sin saberlo
(`PANEL_SESSION_SECRET` y `CLAUDE_RUNNER_TOKEN` los genera
`scripts/ensure_dev_secrets.py`, uno por host).

Se quiere lo contrario: **el repo es la fuente de verdad del entorno**. El inventario
y los valores viven versionados; los que son secretos, cifrados en reposo. Lo único
que queda fuera es la llave que descifra, una por persona.

## 2. No-objetivos

- **No se toca la aplicación.** `Settings` sigue leyendo variables de entorno
  ([ADR-0013](../../../adr/0013-secretos-por-entorno-fail-closed.md)): ni `settings.py`,
  ni `docker-compose.yml`, ni el `Dockerfile` cambian de contrato. Esto es
  infraestructura del repo, no del runtime.
- **No se sustituye el contrato fail-closed** ni el descriptor `Secret`
  ([ADR-0022](../../../adr/0022-contrato-de-secretos-declarado.md)). Al revés: el
  descriptor pasa a ser la referencia contra la que se comprueba lo cifrado (§4.3).
- **No hay gestor de secretos en red** (Infisical, Vault, Doppler). Un repo, un
  operador y dos entornos no lo piden todavía; la puerta queda abierta en el ADR.
- **No se reescribe la historia de git.** No hay `.env` en el historial (comprobado
  con `git log --all -- .env`), así que no hay nada que purgar.
- **No se crea `docker-compose.prod.yml` ni `secrets/prod.env`.** Ver D12 y D2: sin
  un valor real de producción que meter, lo único que se podría hacer es copiar los
  de desarrollo, que es exactamente el fallo R9 de esta spec.

## 3. Decisiones

| # | Decisión | Motivo |
|---|---|---|
| D1 | **SOPS + age**, no GPG, no `dotenvx`, no un runner que descifre | Cifrado **selectivo**: los valores no secretos siguen legibles en el PR, así que el fichero versionado **es** la plantilla (una sola fuente). Comentarios preservados. `age` es una llave por persona, sin subclaves ni revocación que gestionar. Sin nada corriendo en producción para descifrar: se materializa antes de `compose up` |
| D2 (revisada) | **Un fichero por entorno, `secrets/<entorno>.env`**, pero **hoy solo `secrets/dev.env`**. El mecanismo (registro `config/envs.yaml`) admite más entornos desde el primer día; `secrets/prod.env` nace en la iniciativa que cree el compose de producción | El borrador pedía `dev` y `prod` a la vez (Q1). Sin el compose de producción, `prod` no tiene consumidor y su fichero solo se podría rellenar copiando valores de `dev`: el riesgo R9 servido por diseño. El coste de añadir el segundo fichero después es un fichero y una fila |
| D3 | **El fichero no se llama `.env`** | `.env` está en `.gitignore`, lo crea `make bootstrap` y lo sobreescribe cualquiera. El versionado es `secrets/<entorno>.env`; `.env` sigue siendo el artefacto materializado, efímero y con `0600` |
| D4 (revisada) | **`scripts/env.py`** (Python) con `materialize`, `edit` y `check`, más `make env`, `make env-edit` y `make env-check` | El borrador proponía `scripts/env.sh`. El invariante 2 se deriva de `Settings.model_fields`, que es Python; en bash habría que invocar un `python -c` igualmente. El repo ya tiene scripts Python (`scripts/status.py`, `scripts/check_docs.py`) y este se puede probar con pytest. `materialize` descifra a `.env` con `0600` de forma atómica |
| D5 | **`scripts/ensure_dev_secrets.py` se retira.** `bootstrap-env.sh` se reduce a comprobar dependencias (`docker`, `uv`, `sops`, `age`) y la llave | Generar secretos locales deja de tener sentido: el secreto ya está en el repo cifrado y debe ser **el mismo** en todas las máquinas. Generarlo es justo el comportamiento que se quiere eliminar |
| D6 | **La llave privada de age no se versiona**: `~/.config/sops/age/reviews.key`, `0600`, apuntada por `SOPS_AGE_KEY_FILE` en el shell de cada persona | Una privada versionada no es cifrado, es un base64 caro. `scripts/env.py` falla con un mensaje que dice cómo generarla. En CI, si algún día hace falta, llave en un secret de GitHub Actions |
| D7 (revisada) | **`.sops.yaml` se versiona y se *verifica*, no se genera**: las claves públicas (`age1…`), la `creation_rule` para `secrets/[^/]+\.env$` y el `encrypted_regex` de los 21 nombres `Secret` los escribe una persona; `make env-check` comprueba que ese regex es `⊇` el conjunto derivado de `Settings` | Regenerarlo desde `Settings` lo haría imposible de desincronizar, pero convertiría un YAML de configuración en un artefacto generado: cada PR que añada un campo metería un diff en `.sops.yaml` que nadie lee, que es justo el ruido que el repo combate. La desincronización se evita mejor con un test que con un generador: el regex está a la vista en el PR y el CI dice si le falta un nombre |
| D8 (revisada) | **Defecto cerrado *verificado*, no defecto cerrado *expresado*.** `encrypted_regex` es la lista explícita de los **21 nombres declarados `Secret`** en `Settings`. La inversión frente al borrador no está en el regex —sops no expresa «todo menos estos»— sino en el **test** de §4.3: el regex debe contener **todos** los `Secret` del modelo, y cualquier campo nuevo entra en rojo hasta que la persona lo clasifique. Así el defecto es cerrado aunque la lista sea explícita: no se puede añadir un secreto sin que el CI lo note | El borrador cifraba por lista de secretos sin nada que la sujetara, y ahí sí un secreto nuevo se colaba en claro. Aquí lo que hace segura la lista no es su contenido, es que un test la deriva de `Settings` y falla si divergen. Medido hoy: 121 campos, **21 `Secret`**, 100 legibles |
| D9 | **`.env.example` se borra** (`git rm`) y todas sus referencias pasan a `secrets/dev.env` | Fuente única. Un fichero de plantilla generado o duplicado es la versión lenta de la desincronización |
| D10 | **La rotación es `make env-edit`** sobre el fichero cifrado | No hay procedimiento paralelo: se descifra en memoria, se edita, se recifra y se commitea el diff |
| D11 | **Lo que se diferencia entre entornos son los valores, no los nombres**: `ENVIRONMENT` y `VCS_PROVIDER` quedan **cifrados** en cada fichero | Un `secrets/prod.env` materializado en `dev` es el fallo más caro del diseño: publicaría reviews reales y escribiría en Postgres de producción creyendo que es local. Cifrar `ENVIRONMENT=production` convierte un accidente silencioso en un fail-closed del arranque, que el código ya sabe dar |
| D12 | **El compose de producción sale de esta iniciativa** | Es la pregunta Q5 del borrador y la que decidía «cuántas tareas tiene» esto: entre 2 y 10. No es infraestructura de secretos, es despliegue. Mezclarlas obliga a resolver dos problemas a la vez y retrasa lo que sí desbloquea el repo |
| D13 | **`secrets/` entra en `.dockerignore`** y el `materialize` escribe `.env` en la raíz, que ya está ignorado | El `Dockerfile` copia el contexto: sin esto, el ciphertext viaja dentro de la imagen sin que nada lo necesite. No es una fuga, es ruido que confunde («¿por qué hay un `secrets/` en el contenedor?») |
| D14 | **La lista de cifrado es «los `Secret` de `Settings` más excepciones nombradas»**: `POSTGRES_PASSWORD` (no es campo de la app, la usa `compose`), y `ENVIRONMENT` y `VCS_PROVIDER` (sí son campos, pero no `Secret`, y D11 los quiere cifrados igual). Viven en una constante de `scripts/env.py` con su motivo escrito al lado, no como `if` suelto en el test | El invariante 2 exige que cifrado y clasificación coincidan exactamente; las excepciones hacen que sigan coincidiendo sin relajar la comprobación. Medido hoy: 123 claves en `.env.example`, de las que 121 son campos y 2 no (`POSTGRES_PASSWORD`, `REVIEWS_URL`). `REVIEWS_URL` **no** se cifra: es una URL, no un secreto |
| D15 | **`NAN_API_KEY` se clasifica como secreta pero no se versiona**: su valor actual es la key quemada de P7, y cifrarla no la desexpone | `docker-compose.yml` la lee para `nan-gateway` y no es campo de `Settings`, así que el inventario derivado se quedaba corto: si alguien la añadiera al fichero, la partición de §4.3 la marcaría desconocida. Clasificarla como secreta hace segura su presencia futura sin versionar la quemada. Si está vacía, el gateway cae a `LLM_API_KEY`, que ya se versiona cifrado |

*Enmienda del 2026-12-01 (revisión de código), a D14:* `DATABASE_URL` pasa a la
lista de excepciones cifradas. Es un campo no `Secret`, pero la URL lleva dentro la
contraseña de Postgres: si `POSTGRES_PASSWORD` cambiara y la URL se actualizara a
juego, la contraseña quedaría en claro con `make env-check` en verde. Además, `make
env-check` rechaza cualquier `secrets/*.env` que no esté en `config/envs.yaml`, y
`scripts/env.py` acepta la llave por `SOPS_AGE_KEY`/`SOPS_AGE_KEY_CMD` y respeta
`$XDG_CONFIG_HOME`, igual que sops.

## 4. Contrato

### 4.1 Estructura

```
.sops.yaml                 # claves públicas + creation_rule + encrypted_regex
config/envs.yaml           # registro: nombre, compose y propósito
secrets/dev.env            # versionado y cifrado en sitio
secrets/README.md          # cómo pedir la llave, cómo rotar, qué es un secreto
scripts/env.py             # materialize | edit | check
~/.config/sops/age/reviews.key   # FUERA del repo, 0600
.env                       # materializado, ignorado, 0600
```

Un entorno nuevo es una entrada en `config/envs.yaml` y un fichero nuevo en
`secrets/`, no una rama ni un `.env.example` paralelo.

### 4.2 Comandos

```
make env                  # materializa .env desde secrets/$ENV.env (ENV=dev por defecto)
make env ENV=<entorno>    # idem para un entorno registrado
make env-edit [ENV=...]   # sops edit secrets/$ENV.env  (usa $EDITOR)
make env-check            # invariantes de §4.3; NO necesita la llave
make up                   # = env + compose, siempre con ENV=dev
```

`make env` conserva lo que hoy hace `bootstrap-env.sh`: si `sops` o la llave no
están, falla nombrando lo que falta, nunca un valor. `make up` depende de `env`, no
de `ensure-dev-secrets`.

### 4.3 Invariantes

1. **Ningún valor de una variable declarada `Secret` aparece en claro** en el árbol
   versionado, en **ningún** `secrets/<entorno>.env`. El ciphertext empieza por
   `ENC[AES256_GCM,`.
2. **Partición completa de las claves del fichero, verificada sin la llave.** El
   test (`tests/test_env_secrets.py`) lee `secrets/<entorno>.env` como texto —los
   nombres no están cifrados— y exige tres cosas:
   1. **Toda** clave del fichero está clasificada: o es un campo no `Secret` de
      `Settings`, o es una de las excepciones legibles, o es secreta. Una clave
      desconocida pone el CI en rojo y obliga a clasificarla. Esto es lo que hace que
      D8 sea defecto cerrado: no se puede colar un secreto sin que algo lo note.
   2. Toda clave **secreta** tiene valor `ENC[` **o está vacía**. Vacío es un estado
      legítimo: sops no cifra valores vacíos (verificado, §5) y `is_missing` ya trata
      el vacío como «sin configurar», que es justo lo que un arranque fail-closed
      necesita.
   3. No hay `ENC[` en una clave clasificada como legible (cifrado innecesario, que es
      ruido en el diff).

   El conjunto secreto se deriva de `Settings.model_fields` (21 campos con `Secret`)
   más las excepciones de D14 y D15. Añadir un campo `Secret` sin clasificarlo pone el
   CI en rojo.
3. **Los comentarios y los valores no secretos se leen en el PR.** Si un diff de un
   `secrets/<entorno>.env` trae texto legible donde el nombre es secreto, es un
   secreto que se está escribiendo en claro.
4. **`.env` materializado es siempre `0600` y está ignorado.** Escribirlo pasa por
   fichero temporal + `os.replace`, para no dejar un `.env` a medias si falla el
   descifrado.
5. **Ningún `.env` de un entorno gobierna el compose de otro.** Lo dice
   `config/envs.yaml` y lo comprueba `make env-check` (§4.5); mientras solo exista
   `dev`, es una comprobación de una fila que deja el contrato escrito.
6. **`make ci` no descifra nunca.** Si un día lo necesita, es una señal de que algo
   del contrato se ha movido a un test.

### 4.4 Límite explícito: lo que no queda versionado

La llave privada de age. El repo es auto-contenido para *todo* menos para la llave, y
eso hay que decirlo en `secrets/README.md`, no descubrirlo al clonar. Perder la llave
no es perder los secretos si hay copia offline; no tener copia obliga a rotarlos
todos, porque el ciphertext sigue en la historia de git.

### 4.5 Registro de entornos

`sops` no sabe nada de «entornos»: el nombre del fichero es todo. El registro vive en
`config/envs.yaml`, junto a `config/autonomy.yaml` y `config/models.yaml`, y
`scripts/env.py` lo lee en vez de llevar una lista de nombres en el código:

```yaml
entornos:
  dev:
    fichero: secrets/dev.env
    compose: docker-compose.yml
    proposito: desarrollo local en el host
```

- **`compose` es el invariante de D11** y lo comprueba `make env-check`.

  *Enmienda del 2026-12-01 (revisión de código):* lo que `make env-check` comprueba
  es el registro: cada compose pertenece a un solo entorno, y dos entradas con el
  mismo compose ponen el CI en rojo (`compose_compartidos`). `make up` sigue usando el
  compose por defecto: que el Makefile elija el compose del registro según `ENV` llega
  con `prod` y su `docker-compose.prod.yml` (D12), que es cuando hay un segundo
  compose que elegir. Con un solo entorno, la garantía del registro es la que existe.
- El entorno `prod` se añade aquí y en `secrets/prod.env` en la iniciativa del
  compose de producción. `make up` sin `ENV` usa `dev`; cualquier otro entorno es
  siempre explícito y nunca el defecto.

### 4.6 Cifrado y añadir un secreto

Lo que sops ofrece es una lista de nombres que se cifran (`encrypted_regex`). Lo que
no ofrece es «cifra todo menos estos», así que el defecto cerrado vive en el test,
no en el regex. Peor: **`sops edit` añade una clave nueva en claro si no está en el
regex** (verificado, §5), así que el camino sancionado de edición también puede
escribir un secreto legible. Por eso `make env-edit` ejecuta el `check` **después**
de editar y falla nombrando la clave que quedó sin clasificar; el commit se impide en
la máquina, no en el PR.

El procedimiento al añadir un campo `Secret` a `Settings`:

1. El test de §4.3 se pone en rojo: el nombre está en `Settings` y no está clasificado.
2. La persona lo añade a `encrypted_regex` de `.sops.yaml` (`make env-check` es el
   que nombra el campo que falta, no hay que adivinar).
3. `make env-reencrypt` recifra con la lista nueva. La edición normal sigue siendo
   `make env-edit`.

   *Enmienda del 2026-12-01 (revisión de código):* el borrador decía
   `sops encrypt -i`, que se niega sobre un fichero ya cifrado (§5.4). Además, `sops
   edit` cifra con el `encrypted_regex` **guardado en el fichero**, no con el de
   `.sops.yaml`: sin recifrar, la clave nueva se escribiría en claro. Por eso
   `make env-check` compara los dos regex y `make env-edit` no abre el editor si
   difieren.

Ninguna de esas tres cosas necesita la llave para el paso 1 y 2, y por eso están en
`make ci`.

## 5. Verificación hecha (2026-12-01)

Reproducida en esta máquina con `sops 3.11.0` y `age 1.2.1` (binarios estáticos en
`~/.local/bin`, sin privilegios), sobre una copia de `.env.example` en un directorio
temporal con una llave de usar y tirar. **Cuatro cosas contradicen el borrador de
noviembre:**

1. **sops no cifra valores vacíos.** De los 24 nombres del regex, dos
   (`CLAUDE_GIT_TOKEN`, `CLAUDE_GATEWAY_TOKEN`) llegaron vacíos y se quedaron vacíos y
   legibles. No es una fuga, pero el invariante 2 no puede exigir `ENC[` sin más: hay
   que admitir el vacío (§4.3.2.2).
2. **`sops edit` añade en claro una clave que no está en el regex.** Es el escenario
   que D8 quiere cerrar, y ocurre por el camino sancionado. De ahí el `check` dentro de
   `make env-edit` (§4.6).
3. **El *round-trip* no es byte a byte: sops elimina las líneas en blanco.** Los
   comentarios (206 de 206), el orden, los espacios (`SPACES=hola mundo`) y el `#`
   dentro del valor (`HASH=a#b`) sí sobreviven. La afirmación del borrador era falsa.
4. **Editar un fichero cifrado a mano no da el error que decía el borrador**, sino
   `MAC mismatch`, y es un fallo cerrado (exit 51). `sops encrypt -i` sobre un fichero
   ya cifrado se niega con un mensaje explícito.

Además, la auditoría del inventario destapó un hueco que la spec no contemplaba:
**`NAN_API_KEY` no es campo de `Settings` y lo lee `docker-compose.yml`** para el
servicio `nan-gateway`. El inventario no se deriva solo de `Settings`; ver D15.

## 6. Riesgos

| # | Riesgo | Mitigación |
|---|---|---|
| R1 | Se pierde la llave privada y nadie puede descifrar | Copia offline documentada en `secrets/README.md`; si no hay copia, rotar los secretos (son pocos y la rotación ya está en `operacion.md` §3) |
| R2 | Una clave nueva se queda legible y entra en claro en un commit | D8: el test deriva la lista de `Settings` y falla ante cualquier `Secret` sin clasificar. La lista deja de ser el punto débil porque hay algo que la sujeta |
| R3 | Quien revisa un PR de secretos no ve el valor | Es el comportamiento correcto. El valor se revisa en local con `make env-edit`; el PR revisa *qué* cambia |
| R4 | Un secreto compartido entre todas las máquinas (antes era por host) | Es lo pedido, pero cambia la rotación: un valor, un momento. Se anota en `operacion.md` §3 |
| R5 | `sops`/`age` son dependencias nuevas del host | `scripts/env.py` las comprueba al arrancar y `operacion.md` §1 las lista; son binarios estáticos, sin runtime |
| R6 | Si el repo se hace público algún día, los secretos ya están en la historia | No lo hace más seguro un `.env` local: hoy los tokens se copian a mano por canales sin definir. Anotarlo en el ADR |
| R7 | Un `secrets/prod.env` materializado en local acaba publicando reviews reales | D11: `ENVIRONMENT` viaja cifrado y el arranque en producción es fail-closed (ADR-0013). Diferido con D2: `prod` no existe todavía |
| R8 | Quien descifra `dev` podrá descifrar `prod` cuando exista | Se declara en §4.4. Separar destinatarios (`key_groups`) se decide al crear `secrets/prod.env`, no antes: hoy no hay nada que separar |
| R9 | Un valor de un entorno se copia al otro en silencio | `secrets/prod.env` se crea con valores reales, no por copia (D2). El diff del PR enseña el cifrado cambiado con su entorno en la ruta |

## 7. Criterios de hecho

- [x] `git clone` en un directorio limpio + llave + `make up` levanta el stack sin
      pedir ningún valor.
- [x] Los invariantes 1, 2, 4 y 6 están en `make ci` en verde y sin la llave.
- [x] `.env.example` ya no existe y ninguna referencia apunta a él (`make docs-check`).
- [x] `scripts/ensure_dev_secrets.py` y su test ya no existen; `make
      ensure-dev-secrets` tampoco.
- [x] `config/envs.yaml` existe con `dev`, y `make env-check` rechaza materializar un
      entorno con el compose de otro.
- [x] `secrets/` está en `.dockerignore` y el `secrets/dev.env` versionado **no**
      contiene en claro ninguna de las claves declaradas `Secret`.
- [x] `operacion.md` §3 describe el flujo nuevo (materializar, editar, rotar) y §1 las
      dependencias; `desarrollo.md` §2 dice qué zona de tests cubre los invariantes.
- [x] Un ADR nuevo registra la decisión (SOPS + age, regex derivado de `Settings` y
      verificado en CI, llave fuera) y el `Sustituido por` que toque en ADR-0013
      §Consecuencias, que daba por hecho un gestor de secretos «cuando haya varios
      entornos u operadores».

## 8. Preguntas abiertas

Resueltas:

- ~~**Q1.** ¿Un solo `secrets/dev.env` o ya `dev` + `prod`?~~ → **Un fichero por
  entorno, pero solo `dev` ahora** (D2 revisada, 2026-12-01). `prod` necesita el
  compose de producción (D12) y valores reales (R9).
- ~~**Q2.** ¿Dónde vive la llave privada?~~ → `~/.config/sops/age/reviews.key`, fuera
  del repo, `SOPS_AGE_KEY_FILE` en el shell (D6).
- ~~**Q3.** ¿Se migra en esta iniciativa la rotación pendiente **P7**?~~ → **Se migra
  el valor actual y la rotación queda como tarea abierta de
  015**, sin cerrar P7. Queda escrito en el
  ADR y en `secrets/README.md` que ese valor está **quemado**: cifrarlo no lo
  desexpone.
- ~~**Q5.** ¿`docker-compose.prod.yml`: dev con `ENVIRONMENT=production` o el compose
  real?~~ → **Fuera de esta iniciativa** (D12). Se decide en la suya, junto con
  `secrets/prod.env`.
- ~~**Q6.** ¿Destinatarios de age distintos para `prod`?~~ → **Se decide al crear
  `secrets/prod.env`** (R8). Hoy no hay nada que separar.
- ~~**Q4.** ¿Se le da a CI la llave para los *smokes* de nivel 2?~~ → **No.** El CI
  no levanta el stack (`ci.yml` corre `uv sync`, ruff, mypy, `pytest -m 'not live'`,
  docs y panel), así que la llave no tendría consumidor. Si algún día el CI hace el
  smoke, la llave va a un secret de GitHub Actions, nunca al repo; y el paso sería
  un job aparte, porque `make ci` no debe descifrar (§4.3.6).
- ~~**Q7.** ¿El `check` **regenera** `.sops.yaml` desde `Settings`, o solo lo
  verifica?~~ → **Lo verifica** (D7 revisada, §4.6). El regex se sostiene con un test
  de superconjunto, no con un generador: el diff de `.sops.yaml` se lee en el PR y el
  CI nombra el campo que falta. Se gana la garantía sin convertir configuración en
  artefacto derivado.

No queda ninguna abierta. La spec está lista para aprobación.
