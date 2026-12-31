Última modificación: 2026-12-31 | Creado: 2026-12-27

# Tareas — El analista trabaja solo desde el escritorio (090)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea, con los documentos vivos que toque.

## Requisitos de una persona

- [x] **AN0** Proteger `main`: PR, CI en verde, también para administradores. Repuesta el
      2026-12-31, que había desaparecido, y con la rama al día obligatoria.
- [x] **AN1** *(humana)* Crear el token de GitHub del analista (solo este repo, `contents`
      y `pull_requests` en escritura). Se guarda cuando AN9 le dé su sitio.
      Probado el 2026-12-31: con él, la sesión `an-5211bc9b` subió su rama y abrió el PR #162.

Antes del bloque A, la 088 tiene que estar en `main`. Los cinco casos apartados son la
AF32 de la [088](../archivo/088-evaluador-que-afina-el-grafo/todo.md).

## Bloque A — prueba en contenedor

- [x] **AN2** Pasarela: clave de sesión, recuento y corte en el tope. Probar si
      `nan-gateway` sirve; si no, proxy propio. Test del corte.
- [x] **AN3** Imagen `analista` con Claude Code, `uv`, Node y `make`. Una sesión a mano
      corre `make ci` y un examen en vivo del verificador; anotar tiempo, llamadas y
      tokens.
      **Medido el 2026-12-28** con un guion en lugar del CLI, dentro del servicio y con el
      proveedor real: `make ci`, 130 s; el examen del verificador en `s-reembolso` con
      *k* = 3, 18 llamadas, 60 246 tokens y 83 s, los mismos que cuenta la pasarela; con el
      tope en 4, la quinta llamada recibe `402`. El 2026-12-31, la sesión real
      `an-5211bc9b` corrió `make ci` con el CLI, sin pedir permiso, y su informe lo da en
      verde; en seis minutos entregó una candidata. Esa sesión midió solo con
      grabaciones. La siguiente, `an-188584da`, hizo los exámenes en vivo de `correctness`:
      19 minutos, 163 llamadas y 2,3 millones de tokens, contados por la pasarela. Las dos
      guías que probó empeoraban y acabó en «sin mejora», con lo probado.
- [x] **AN4** ADR: el analista en su contenedor, la pasarela, el push fuera de Claude, el
      `juez` y los niveles de autonomía.

**Checkpoint A.** La sesión a mano funciona y la pasarela corta.

## Bloque B — sesión y PR

- [x] **AN5** Cola `reviews:analyses`, migración y almacén de sesiones. Una a la vez; lo que
      queda a medias pasa a `fallida`.
- [x] **AN6** Clon desde `main`, rama `analista/<sesión>` y mediciones exportadas, con la
      memoria de sesiones anteriores.
- [x] **AN7** Subproceso de Claude con todas las herramientas, entorno cerrado, tope de
      tiempo y cancelación. Test de que su entorno no lleva la clave del proveedor, el token
      de GitHub ni la dirección de la base.
- [x] **AN8** Skill `afinar-grafo`: lo común y una hoja por puerta (terminal y servicio).
- [x] **AN9** Comprobación de la rama (secretos por valor y rutas protegidas), push y PR.
      Secreto `ANALYST_GITHUB_TOKEN` en el contrato. Tests con GitHub simulado.

**Checkpoint B.** Una sesión real termina en un PR.

## Bloque C — escritorio

- [x] **AN10** API: lanzar con `confirm: true`, listar, ver, seguir en directo y cancelar.
      El lector recibe `403` en los comandos.
- [x] **AN11** «Mejorar con Claude» en una medición, y la pantalla Analista con pasos,
      gasto y resultado.
- [x] **AN12** Diales de modelo y de topes por sesión y por día, con los valores que salgan
      de AN3.

**Checkpoint C.** Una sesión entera sin consola.

## Bloque D — juez

- [x] **AN21** *(humana)* Revisar las etiquetas de los casos apartados con el criterio de D5
      de la [092](../archivo/092-repetidos-no-son-falsos/spec.md) y volver a cargarlos, sin
      que el analista vea las etiquetas ni el cambio (su D8). Viene de HR14. Va antes de
      AN13: con etiquetas estrechas, los apartados dan por perdidos defectos encontrados.
      Revisadas por una persona el 2026-12-31.
- [x] **AN13** Medir los apartados en vivo para una candidata: fábrica y candidata, *k*
      pasadas y umbral de ruido.
- [x] **AN14** Servicio `juez`: harness de `main`, grafo de la rama en un hijo sin base ni
      git, salida solo agregada. Test de que una rama que toca el examen no se juzga.
- [x] **AN15** La tabla del `juez` en el PR, y la propuesta de configuración en el borrador.
      Desde el 2026-12-30, la del PR lleva solo los vistos (D7).

**Checkpoint D.** Un PR con su veredicto en vistos y apartados.

## Bloque E — automático

- [x] **AN16** Dial `analyst_autonomy` y la puerta de D9, con cinco apartados como mínimo.
      Un test por cada condición que falta.
- [x] **AN17** `aplica`: publicar la configuración con la sesión como autora, y «Deshacer».
- [x] **AN22** El `juez` mide sobre la configuración publicada (enmienda de D6 del
      2026-12-31), y el veredicto guarda la revisión. La puerta compara con ella.
- [x] **AN23** Todos los tokens se ponen desde el escritorio y enseñan sus cuatro últimos
      caracteres, solo a un operador: Arranque, Repositorio y Credenciales. Los bearers que
      genera el sistema también se pueden cambiar, con 16 caracteres como mínimo.
- [x] **AN18** `aplica-todo`: *auto-merge* con el CI en verde, nunca si cambian las
      dependencias. Activar *auto-merge* en el repo.
      **Hecho el código** (2026-12-31), con GitHub simulado: pide el *auto-merge* del commit
      medido y se niega si `main` no exige un check. *Allow auto-merge*,
      activado en el repo ese mismo día. No se ha visto aceptar un PR de verdad.
- [x] **AN19** Lanzamiento tras una medición que empeora y cada noche, con el tope diario.
      Corregido el 2026-12-31: ni el botón ni el lanzamiento solo parten de una medición sin
      casos del repo, que Claude no puede ver y hacía fallar la sesión.
- [x] **AN24** Correcciones de la revisión del 2026-12-31: el código que se acepta solo es una
      lista cerrada; no se pisa lo publicado durante la medida, ni se mide con la política de
      fábrica; el `scope` del caso manda en los dos lados; cancelar frena la publicación; lo
      publicado se guarda antes de pedir el *auto-merge*; una grabación candidata no lanza
      sesiones; el diálogo dice lo que se autoriza; un `$` llega entero a los servicios; los
      veredictos viejos se abren (migración 41).
- [x] **AN25** La medida del `juez` aguanta un proveedor saturado. En `an-5211bc9b`, un rato
      de `429` a los 45 s anuló la medida entera: el reintento salía al momento. La pasarela
      espera y repite el `429` sin contarlo dos veces, y el `juez` hace tres intentos por
      pasada, con un minuto entre ellos. **Queda por ver** una medida completa en real, y
      tiene que ser con esta rama ya en `main` y desplegada: el `juez` corre el hijo que saca
      de `main`, y el de antes de AN22 no lee la configuración publicada.

**Checkpoint E.** Una mejora se publica sola y se deshace. Probado el
2026-12-31 contra un Postgres desechable, con el veredicto simulado: con cinco apartados
publica, con cuatro no, y «Deshacer» devuelve el valor. Con una sesión real espera a una
medida completa del `juez`.

## Bloque F — cierre

- [ ] **AN20** Documentos vivos, ayuda, `CONTEXT.md` y las enmiendas de la 088 (no-objetivo,
      D14 y D15). Spec a `implementada`.
      Hechos los documentos y las enmiendas (2026-12-31). **Falta** pasar la spec a
      `implementada`, que espera a la sesión real y a las tareas humanas.
