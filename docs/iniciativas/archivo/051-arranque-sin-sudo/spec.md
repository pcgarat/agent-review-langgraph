Última modificación: 2026-12-07 | Creado: 2026-12-07

# Arrancar sin sudo

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. El perfil AppArmor lo instala y lo carga
> `scripts/apparmor-claude-runner.sh` desde la imagen `image/apparmor/`
> ([ADR-0057](../../../adr/0057-apparmor-sin-sudo.md)); `stack.env` lo crea
> `src/agent_review/stack_file.py` (también desde `web`) y `make permisos` está en
> `scripts/up.py`. La PR #67 entró en `main` y SS12 se comprobó con `make up`.

Hoy `make up` pide `sudo` en una máquina recién clonada y cada vez que cambia
el perfil AppArmor de `claude-runner`: lo copia a `/etc/apparmor.d/` y lo carga
con `apparmor_parser` ([ADR-0040](../../../adr/0040-perfil-apparmor-del-runner.md)).
Hay otros dos casos en los que hace falta sudo:

- Si alguien ejecuta `docker compose up` sin `make up` antes, Docker crea
  `data/stack.env` como una carpeta de root, porque el montaje usa la sintaxis
  corta. Después `make up` falla y la carpeta solo se borra con sudo.
- Los contenedores corren como root, así que lo que escriben en `./var` es de
  root. En esta máquina, `var/tooling` lo es. `data/postgres` es del usuario
  70 de la imagen. Para borrarlos a mano hace falta sudo.

Quien está en el grupo `docker` ya puede hacer como root todo lo que hace ese
`sudo`, así que la contraseña no protege nada: solo corta el arranque.

## Objetivo

Clonar el repo y ejecutar `make up`, `make apparmor`, `make down` o
`make reset` no pide sudo en ningún momento. El perfil AppArmor se instala y se
carga desde un contenedor de un solo uso. `data/` y `data/stack.env` se crean
si faltan, también con un `docker compose up` sin `make up`, y nunca dan error.
Ninguna orden del Makefile deja en el repo un fichero o una carpeta de root que
haya que borrar con sudo, y lo que ya lo es se devuelve al usuario con
`make permisos`.

## No-objetivos

- Instalar Docker o añadir el usuario al grupo `docker`. Se hace una vez por
  máquina, fuera del repo, y es lo único que sigue pidiendo sudo.
- Docker rootless. No puede cargar un perfil en el kernel (le falta
  `CAP_MAC_ADMIN`). Ahí `make up` dice qué ejecutar con sudo y para, como hoy
  `--check`.
- Que los servicios del perfil `stack` corran con el UID del host. Cambia el
  `Dockerfile`, los permisos de `./var` y los volúmenes. Si hace falta, será
  otra iniciativa.
- Que `stack-status` o el escritorio carguen el perfil. Lo hace `make up`
  antes de levantar nada, y el perfil vuelve a cargarse al reiniciar el host
  porque queda en `/etc/apparmor.d/`.
- Cambiar el contenido del perfil o la decisión de usarlo (ADR-0040, puntos 1,
  2 y 4).

## Decisiones

| # | Decisión | Por qué |
|---|---|---|
| D1 | `scripts/apparmor-claude-runner.sh` sigue comprobando desde el host, sin privilegios: si el host tiene AppArmor, si `/etc/apparmor.d/agent-review-claude-runner` coincide con el del repo y si el perfil está cargado. Solo si falta algo lanza el contenedor de D2. | La comprobación de hoy no necesita root. Así no se lanza un contenedor con privilegios en cada `make up`. |
| D2 | El contenedor ejecuta una orden fija: compila el perfil sin cargarlo (`apparmor_parser -Q -K`) y, si compila, lo instala en `/etc/apparmor.d/` con `install -m 644` y lo carga con `apparmor_parser -r`. Lleva `--cap-drop ALL --cap-add MAC_ADMIN --security-opt apparmor=unconfined`, con `/sys/kernel/security` y `/etc/apparmor.d` del host montados y el perfil del repo en solo lectura. No usa `--privileged`. | Hace lo mismo que los dos `sudo` de hoy, con un solo privilegio. Si compilar falla, `/etc/apparmor.d/` no cambia. |
| D3 | Una sola imagen, construida en local en el paso de imágenes de `make up`: `image/apparmor/Dockerfile`, `ubuntu:24.04` con el paquete `apparmor`. No se adapta a la versión del host. | Si se instalara `apparmor` en cada ejecución, haría falta red y tardaría unos 10 s cada vez. `apparmor_parser` compila contra lo que el kernel declara en `/sys/kernel/security/apparmor/features`, no contra la distribución. Una imagen por versión de Ubuntu no serviría a un host que no sea Ubuntu, y cada imagen habría que mantenerla. La compilación previa de D2 frena un perfil que esta imagen no entienda. *(Decidido el 2026-12-07.)* *Enmienda (2026-12-07, implementación):* la construye `scripts/apparmor-claude-runner.sh` solo cuando tiene que instalar, no el paso de imágenes, para que `make apparmor` funcione solo; Docker la guarda en caché. |
| D4 | `data/` y `var/` vienen con el repo, con un `.gitkeep` (`.gitignore`: `data/*`, `!data/.gitkeep`, y lo mismo con `var/`). `web` monta la carpeta `./data` en `/var/desk`, no el fichero. Al arrancar, si falta `stack.env`, `web` lo crea con los valores de fábrica y bearers nuevos (la misma `ensure_file` que `make up`), con permisos 0600 y como dueño el de la carpeta. `make up` sigue creando las dos carpetas y el fichero con el usuario del host si faltan. | La carpeta no da error y no hace falta `make up` para crearla. Con un montaje de fichero, si el fichero falta, Docker crea una carpeta de root en su lugar, y Compose solo permite elegir entre eso y un error. Como la carpeta ya existe y es del usuario, Docker no crea nada. *(Decidido el 2026-12-07: «que la cree, que no dé error».)* *Enmienda (2026-12-07, revisión):* el fichero que crea `web` lleva una línea de comentario de fábrica; mientras la tenga, `make up` le importa encima lo cifrado, así que el orden entre `docker compose up` y `make up` no deja el perfil con valores de fábrica. Guardar desde Arranque la quita. El `chown` al dueño de la carpeta lo hace `write_file` siempre que crea el fichero, también al guardar desde Arranque un fichero que alguien borró. |
| D5 | Lo que haya dentro de `./var` o `./data` y sea de root se borra o se devuelve con un contenedor, como ya hace `make reset`, y nunca con un `rm` desde el host. | Los servicios del perfil `stack` corren como root y escriben en `./var`. |
| D6 | Un ADR nuevo sustituye el punto 3 de ADR-0040 (el `sudo`). ADR-0040 pasa a «Aceptado (punto 3, sustituido por ADR-NNNN)». | Un ADR aceptado no se reescribe. |
| D7 | `make permisos` devuelve al dueño de la carpeta del repo, con `chown -R` desde un contenedor de un solo uso, lo que sea de root en `var/` y `data/`, salvo `data/postgres`, que tiene que seguir siendo del usuario 70. Dice qué ha cambiado. *(Decidido el 2026-12-07.)* | Ya hay ficheros así (`var/tooling`). Sin este objetivo, borrarlos o editarlos pide sudo. |

## Diseño

### Comprobación previa (2026-12-07)

Probado en este host: Ubuntu 24.04, `apparmor_parser` 4.0.1, Docker 29.9.1 y
Compose 2.32.4. Se usó una copia del perfil con otro nombre,
`agent-review-prueba-sin-sudo`, para no tocar el que usa `claude-runner`.

- Desde `ubuntu:24.04` con `apparmor_parser` 4.0.1, el perfil real compila
  con `-Q -K`.
- Con `--privileged`, y también solo con `MAC_ADMIN` y
  `apparmor=unconfined`, la copia se escribió en `/etc/apparmor.d/` y quedó
  cargada en el kernel del host. Se vio desde el host sin sudo, en
  `/sys/kernel/security/apparmor/policy/profiles`.
- `docker run --security-opt apparmor=agent-review-prueba-sin-sudo` arrancó
  en modo `enforce`.
- Al terminar, la copia se descargó (`-R`) y se borró desde otro contenedor.
  El perfil real no cambió: mismo identificador cargado y `claude-runner` en
  marcha.
- Con la imagen ya construida basta `MAC_ADMIN`: se cargó una copia con
  `--cap-drop ALL --cap-add MAC_ADMIN`, `no-new-privileges` y
  `--network none`, y un perfil roto salió con error sin tocar
  `/etc/apparmor.d/` *(comprobado el 2026-12-07, en la implementación)*.

### Flujo de `make up` (paso AppArmor)

```mermaid
flowchart TD
  A[¿El host tiene AppArmor?] -- no --> Z[Nada que hacer]
  A -- sí --> B[¿Fichero igual al del repo y perfil cargado?]
  B -- sí --> Z
  B -- no --> C{¿Docker con MAC_ADMIN?}
  C -- sí --> D["Contenedor: compila → install → apparmor_parser -r"]
  D -- falla --> E[Error con las dos órdenes de sudo equivalentes]
  C -- rootless --> E
  D -- ok --> Z
```

`make apparmor` hace lo mismo. `scripts/apparmor-claude-runner.sh --check`
no cambia. El aviso de `bootstrap-env.sh` deja de decir «pide sudo».

### Lo que cambia en la documentación

- `docs/operacion.md` §1: AppArmor sin sudo, el requisito del grupo `docker`,
  `make permisos` y que `data/` y `var/` vienen con el repo.
- `docs/operacion.md` §2 y `docs/arquitectura.md` §5: `web` monta `./data` y
  crea `stack.env` si falta.
- [ADR-0056](../../../adr/0056-el-escritorio-arranca-el-resto.md): una precisión
  con fecha sobre quién crea el fichero.
- `docs/desarrollo.md` §4: el invariante «ninguna orden del Makefile deja
  ficheros de root en el repo».
- ADR nuevo (D6) y estado de ADR-0040.

## Riesgos

- **Versión del parser.** Una imagen 24.04 en un host con otra versión de
  AppArmor compila con un parser distinto del que carga el perfil al
  arrancar. Lo atenúan dos cosas: primero se compila sin cargar (D2), y
  `apparmor_parser` lee las capacidades del kernel en
  `/sys/kernel/security/apparmor/features`. Si falla, el error da las
  órdenes de sudo como alternativa.
- **Un contenedor que escribe en `/etc` del host.** La orden es fija y solo
  monta `/etc/apparmor.d`. Quien puede cambiar el script ya puede ejecutar
  cualquier cosa con Docker.
- **Rootless o un Docker remoto.** El contenedor no puede cargar el perfil. Se
  detecta por el error y se para con las instrucciones (no-objetivo).
- **`web` ve todo `data/`**, incluido `data/postgres`. No gana nada que no
  tenga ya: tiene `DATABASE_URL` y puede leer la base entera.
- **Alguien borra `data/` a mano y lanza `docker compose up` sin `make up`.**
  Docker la crea como root. `make up` lo detecta, avisa y propone
  `make permisos`.
- **Un clon anterior a la 051 con `var/` de root** *(añadido el 2026-12-07,
  revisión).* Git no puede escribir `var/.gitkeep` y el `git pull` falla a
  medias, antes de que exista `make permisos`. Se documenta el paso previo en
  [operación §1](../../../operacion.md#1-arranque): devolver `var/` desde un
  contenedor. No versionar el `.gitkeep` rompería el criterio de un clon nuevo
  con `docker compose up` (`stack-status` monta el repo en solo lectura y no
  puede crear `var/`).

## Criterios de hecho

- En un host con AppArmor y sin el perfil instalado, `make up` lo instala y
  lo carga sin pedir contraseña, y `claude-runner` arranca con
  `agent-review-claude-runner (enforce)`.
- Cambiar `config/apparmor/agent-review-claude-runner` y ejecutar `make up` o
  `make apparmor` vuelve a cargarlo sin sudo.
- Un perfil que no compila deja `/etc/apparmor.d/` como estaba y `make up`
  sale con error.
- Recién clonado, `docker compose up` sin `make up` arranca `web` y deja
  `data/stack.env` creado, de tu usuario y con permisos 0600.
- `make permisos` deja `var/` y `data/` sin nada de root, salvo
  `data/postgres`, que sigue siendo del usuario 70.
- Después de `make up`, `make reset` y `make down`, `find . -user root` en el
  repo no encuentra nada que haya creado el Makefile.
- No queda ningún `sudo` en `scripts/` ni en el `Makefile`, salvo en el
  mensaje de rootless.
- `make docs-check` y `make ci` pasan.

## Preguntas abiertas

Ninguna. Respondidas el 2026-12-07:

1. Lo que ya es de root en `./var`: se añade `make permisos` (D7).
2. Versión de la imagen: una sola, `ubuntu:24.04` (D3).
