# ADR-0082 — Hacer oficial una candidata desde el escritorio escribe, commitea y el push es aparte

- **Estado:** Aceptado
- **Fecha:** 2026-12-27

Enmienda el punto 4 de [ADR-0078](0078-el-gold-set-se-opera-desde-el-escritorio.md)
y el montaje de solo lectura del repo en `stack-status`
([ADR-0051](0051-el-panel-no-monta-el-socket.md),
[ADR-0056](0056-el-escritorio-arranca-el-resto.md)). El 0078 sigue aceptado
en lo demás: un solo `run_eval()`, la cola `reviews:evals` y la candidata
en Postgres hasta que alguien la hace oficial.

## Contexto

Hasta ahora el escritorio grababa una candidata y no podía meterla en el
caso. `make eval-promover` escribía el `recorded*.json` y una persona
revisaba el diff y hacía el commit. El 0078 descartó grabar desde el
contenedor porque haría falta montar el repo con escritura y la grabación
no pasaría por un commit.

Quien opera el gold set desde el escritorio tenía que salir a la consola
para el último paso. El commit, si se hace desde el panel, tiene que
seguir siendo un commit de git: un fichero, un mensaje, la rama actual.

## Decisión

1. **Hacer oficial desde el escritorio escribe y commitea.** `web` llama a
   `eval_jobs.promote()`, que escribe el `recorded*.json` y marca
   `promoted_at`. Después pide a `stack-status` el commit de **ese** path.
   El mensaje es `chore(eval): hacer oficial la grabación de <caso> (<id>)`.
   No hay push en ese paso. `make eval-promover` sigue escribiendo y no
   commitea.
2. **`web` escribe solo el gold.** Monta `./tests/eval` en solo lectura y
   `./tests/eval/gold` en escritura. `worker` y `eval-worker` no cambian.
   El fichero nuevo queda del dueño de la carpeta.
3. **El commit y el push los hace `stack-status`.** Es el proceso que ya
   ve el repo. Monta `.git` y el gold en escritura; el resto del árbol
   sigue en solo lectura. Solo acepta una ruta
   `tests/eval/gold/<caso>/recorded*.json`. `web` no monta `.git`.
4. **El push es otro botón.** Enseña rama, remoto, todos los commits por
   delante del upstream y pide confirmación. `git push` sin `--force`. Si
   la rama va por detrás o ha divergido, se niega. Las credenciales son el
   agente SSH del host, montado solo en `stack-status`. Sin agente, no
   sube. El commit no necesita el agente. El destino es siempre la rama del
   mismo nombre en `origin`, con refspec explícito, y sube el commit que
   enseñó la vista previa: si la rama o el commit han cambiado, se niega.
5. **La API exige `confirm: true`.** Hacer oficial cambia la base de las
   medidas siguientes; el push publica commits. El diálogo del escritorio
   no basta: otro cliente tampoco escribe ni sube sin confirmar.
6. **Git corre como el dueño del repo** (precisado el 2026-12-27, en la
   review del PR). `stack-status` es root sin permiso de escritura en
   ficheros ajenos: baja al UID y al GID del dueño de la carpeta en cada
   orden de git. Para eso suma `SETUID`, `SETGID` y `KILL`; este último,
   para parar un git que tarda demasiado.

## Consecuencias

- Una grabación hecha oficial desde el escritorio entra en el repo con un
  commit. Sigue haciendo falta el push para que salga de la máquina.
- `stack-status` puede modificar `.git` y el gold. La guarda sigue siendo
  el código: un path, un commit, un push de la rama actual.
- Sin el bind del repo, sin identidad de git, con un merge, rebase,
  cherry-pick, revert o conflicto a medias, con el índice bloqueado o si
  `commit.gpgsign` está activo y ahí no se puede firmar, hacer oficial se
  niega antes de escribir.
- Si la base falla al marcar la candidata, el fichero vuelve a ser el de
  antes.
- Si se corta la espera de un commit o de un push, la respuesta dice que no
  se sabe si se hizo.
- Si el fichero se escribe y el commit falla, la candidata queda oficial
  en disco y en Postgres; hay que terminar el commit a mano.

## Alternativas descartadas

- **Dar `DAC_OVERRIDE` a `stack-status`.** Git escribiría como root: quedarían
  objetos y refs de root en `.git` que romperían el git del host.
- **Commitear sin firma si el repo pide firmar.** Se saltaría en silencio una
  regla que alguien puso.
- **Seguir con `make eval-promover` como único camino.** Deja el último
  paso del gold set fuera del escritorio, que era el objetivo de la 083
  salvo ese corte.
- **Que `web` haga el commit.** Tendría que montar `.git`. El panel no
  monta el repo entero.
- **Montar `~/.ssh` o usar `GITHUB_TOKEN`.** Copia la clave o reutiliza un
  secreto de las reviews. El agente basta en local y no copia la privada.
- **Push en el mismo clic que hacer oficial.** Subiría la rama sin que
  nadie viera qué commits salen.
- **Commitear todo el árbol sucio.** Un cambio ajeno a la grabación
  entraría en el commit del gold set.
