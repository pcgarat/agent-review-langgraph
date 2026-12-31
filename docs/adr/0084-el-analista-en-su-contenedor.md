# ADR-0084 — El analista trabaja en su contenedor y no tiene la última palabra

- **Estado:** Aceptado
- **Fecha:** 2026-12-28

Recoge D1–D5, D8 y D9 de la
[090](../iniciativas/archivo/090-analista-desde-el-escritorio/spec.md). Cambia para la puerta
del servicio dos cosas de la [088](../iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md):
su no-objetivo de un analista dentro del producto y su D14, sin tope de gasto. No
cambia [ADR-0033](0033-skill-fuera-del-nucleo.md): `claude-runner` sigue
encerrado, porque lee código ajeno.

## Contexto

Para afinar el grafo sin una persona delante, Claude Code necesita `Bash`, escritura,
red y el modelo del grafo. Con eso puede leer cualquier secreto de su entorno, y lo
que sube va a un repo público. También puede ajustar el cambio al examen con el que
se le mide.

Redis no tiene clave y Postgres lleva una por defecto. Un proceso dentro de la red del
stack llega a los dos, y a los puertos del host.

## Decisión

1. **El contenedor es el límite.** El servicio `analista` lleva el entorno de
   desarrollo completo y un clon propio en su volumen. No monta el repo del host ni el
   socket de Docker. Claude corre sin pedir permiso, con un usuario sin privilegios.
   El proceso que tiene el token de GitHub es otro usuario.
2. **La red se cierra por usuario.** Un sidecar corta a ese usuario las redes privadas
   y deja pasar solo la pasarela e Internet. Sin su marca no se lanza a Claude.
3. **Una pasarela propia pone la clave, cuenta y corta.** Claude recibe una clave de
   sesión. La llamada se cuenta antes de salir hacia el proveedor. Si la pasarela se
   reinicia, las claves dejan de valer.
4. **Fuera solo sale una rama, y la saca otro proceso.** Quien tiene el token nunca
   ejecuta git dentro del clon: los hooks y la configuración son de Claude y correrían
   con el token a mano. La rama pasa en un *bundle* a un repositorio aparte, donde se
   comprueba. Con un secreto en cualquier commit, no sale.
5. **Lo que decide la medida está protegido.** Una rama que toca el gold set, el
   harness, el matcher, la skill o los workflows no se juzga: la revisa una persona.
6. **Juzga otro.** El `juez` mide la rama con el harness de `main` y con casos que
   Claude no ha visto. A Claude solo le llega si se aceptó o no.
   *Matiz del 2026-12-28:* el veredicto no decide si hay PR. Se abre siempre y lo lleva
   dentro, también cuando el `juez` no confirma la mejora o no contesta.
   *Matiz del 2026-12-30:* las cifras de los casos apartados no van en el PR, que es
   público y Claude puede leer; se ven en el escritorio.
   *Matiz del 2026-12-31:* mide los dos lados sobre la configuración publicada, no sobre
   la de fábrica. Lo que hay que saber es si la propuesta mejora lo que está funcionando.
   A cambio, publicar un ajuste que lee el grafo obliga a pagar otra vez las pasadas de
   referencia.
7. **La autonomía es un dial con tres niveles,** `propone`, `aplica` y `aplica-todo`.
   De fábrica, `propone`. Aplicar algo sin una persona exige la puerta de D9.
   *Matiz del 2026-12-31*, al construirla: «la base sin cambios» son cuatro cosas. `main`
   no ha cambiado el grafo ni el examen, lo medido es la versión desplegada, nadie ha
   publicado después otro valor en lo que lee el grafo, y la propuesta no mezcla código y
   ajustes, que solo se midieron juntos. Además, nada que dé permisos o fije los topes del
   propio analista se aplica solo, y el *auto-merge* se pide solo si GitHub dice que
   `main` exige un check. El código que puede aceptarse solo es una lista cerrada de los
   módulos que corren en la medida. Deja fuera `graph/build.py` y `policy/`, que llevan la
   aprobación, los arreglos y la publicación: el `juez` no los ejercita.

## Consecuencias

- La clave del proveedor y el token no dependen de que Claude obedezca.
- La sesión de Claude sí está a su alcance, porque la usa para funcionar. La
  comprobación de la rama la busca por su valor. Con red abierta, eso no impide que
  salga por otro camino.
- El stack suma la imagen del analista, que es grande, la pasarela y el sidecar.
- La cuenta de la pasarela vive en memoria, así que solo puede haber una réplica. El
  gasto definitivo lo guarda la sesión en Postgres.
- Un cambio en los workflows de CI hay que hacerlo a mano.

## Alternativas descartadas

- **Reutilizar `nan-gateway`.** LiteLLM `v1.106.6` no crea claves sin una base de
  datos: `/key/generate` responde «DB not connected». Sus topes por clave son de
  gasto, ritmo o concurrencia, no de llamadas.
- **La jaula de `claude-runner`.** Sin escritura no puede cambiar nada, y con ella no
  arranca `make ci`.
- **Una red de Docker aparte.** Corta Redis y Postgres, pero no los puertos del host,
  y el proceso que lee la cola tendría que irse a otro contenedor.
- **Que Claude haga el push.** Tendría un token de escritura de un repo público.
- **Fiarse de las cifras de Claude.** Con siete casos visibles y muchos intentos,
  alguna variante sale mejor por azar.
