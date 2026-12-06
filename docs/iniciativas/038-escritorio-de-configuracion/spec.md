Última modificación: 2026-12-06 | Creado: 2026-12-04

# Escritorio de configuración

> **Estado:** aprobada

La petición del 2026-12-04 pide un cliente nuevo, con pinta de aplicación de
escritorio, que publique los mismos parámetros que el panel y deje el panel
actual intacto. Este corte hace eso. Pasar el `.env` entero a la ficha queda
fuera a propósito: un secreto en pantalla y un puerto que el proceso no relee
no son configuración, son un formulario que miente.

## Objetivo

Un operador abre `escritorio/`, entra con la misma sesión del panel y publica
los diales que ya conoce `POST /config`. Cada parámetro tiene un nombre en
castellano, su control y, a la derecha, qué hace. La ventana tiene dos zonas:
Configuración y Panel de control.

## No-objetivos

- No se toca `frontend/` ni se importa su código. El proceso `web` sigue
  sirviendo esa SPA.
- No se escriben secretos, URLs, binarios ni puertos. [ADR-0031](../../adr/0031-configuracion-desde-el-panel.md)
  ya descartó volcar el `.env`, y [ADR-0013](../../adr/0013-secretos-por-entorno-fail-closed.md)
  deja los secretos fuera del panel. Enmienda del 2026-12-05:
  [047](../047-credenciales-que-caducan/spec.md) escribe la sesión de Claude y
  el token de twg fuera de Publicar. El resto sigue fuera.
- El panel de control de este corte no lista la cola ni lanza reviews. Enseña
  la revisión publicada y deja el sitio para eso.
- No se sustituye el catálogo de Python. Si el servidor añade un dial, la ficha
  lo pinta aunque esta versión no sepa nombrarlo.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | Cliente aparte en `escritorio/` (Vite, React 19, Ant Design 6, Dockview 8). Habla con `GET /api/config` y `POST /config`. | El panel actual sigue siendo el que sirve `web`. Reutilizar su API no es reutilizar su código. |
| D2 | La ficha es una rejilla: nombre, control, explicación. La explicación no va en un tooltip. | Tiene que leerse sin pasar el ratón, también en estrecho, donde la columna baja debajo del control y sigue visible. |
| D3 | Seis secciones, una a la vez. La búsqueda ignora la sección. Los modelos del otro motor se ocultan hasta que se buscan. | Treinta campos a la vez no se escanean. Esconderlos del todo haría que una búsqueda no los encontrara. |
| D4 | Publicar manda el formulario entero menos los bloqueados, con los valores de arranque pintados. Un `409` se recarga. | Es el contrato que ya tiene el servidor. Un diff a medias lo rechazaría. |
| D5 | El panel de control es la otra zona de la barra, no una segunda aplicación. Maximiza su panel para no dejar al lado las secciones de configuración. | Dos columnas que no se hablan parecen rotas. |
| D6 | Los ajustes que solo lee el proceso al arrancar no entran en esta ficha. | Publicarlos no cambiaría el proceso en marcha. El siguiente corte, si hace falta, los convierte en diales de uno en uno, con efecto real. |

## Diseño

La barra de título lleva el nombre, las dos zonas, Ver (disposición y tema) y
Salir. Debajo, Dockview. Abajo, una barra de estado con la conexión, la
revisión, lo pendiente y el rol.

Configuración abre la ficha a la derecha y, a la izquierda, tres pestañas:
Revisión, Grafo y Despliegue. No se cierran. Revisión decide cómo es una
revisión: Motor, Nodos, Registro de modelos, Alcance y autonomía, Vida de una
revisión y Claude. Grafo se queda con la mecánica del motor de revisores:
Lotes y coste, Lectura, Verificador, Parches y Reintentos. Despliegue junta
cada servicio (Servidores, Entorno, Repositorio, Panel, Teams, Runner, Sandbox,
Ingesta y Credenciales) con su interruptor, sus números y sus secretos.
Lo que se puede publicar vive en Postgres (migración `0012`); un secreto o
una ruta que fija el arranque sigue en el entorno y no se edita. Enmienda del
2026-12-05: antes era una sola pestaña «Secciones» y la tercera pestaña estaba
vacía; una disposición guardada con esa versión se descarta. El mismo día,
Integraciones pasa a la primera pestaña, «La revisión» entra en Motor, el
reintento de un paso pasa a Reintentos y el parche pasa a su propia sección.
Operación desaparece del menú. Enmienda del 2026-12-06: las pestañas pasan a
llamarse Revisión, Grafo y Despliegue. Cada interruptor se sienta con su
servicio, la vida de una revisión sale de Motor, el grafo de Claude deja de
enseñar la mecánica de los revisores y los tres diales documento tienen
sección. La disposición guardada pasa a la versión 4. El mismo día, lo que
está sin publicar se lista en un panel a la derecha, con Descartar, Publicar
y un Deshacer por cambio. Ese panel no se guarda en la disposición. El botón
derecho sobre una sección abre «Abrir en pestaña nueva» en el grupo de
Configuración, sin sustituir las pestañas que ya se ven.

Servidores no es un formulario. Lista cada contenedor del stack: el estado y,
a la derecha, qué hace ([045](../045-estado-de-los-contenedores/spec.md),
[ADR-0051](../../adr/0051-el-panel-no-monta-el-socket.md)). El operador puede
reiniciar los procesos que vuelven solos
([046](../046-reinicio-de-un-servicio/spec.md)).

La disposición (qué paneles están abiertos, su tamaño, el orden y cuál
está activo) se guarda en `localStorage` con versión; si no encaja, vuelve a la
de por defecto. El guardado espera un instante para no escribir en cada píxel
del arrastre, y se vuelca al salir, al cerrar la pestaña o al ocultarla. La
sección de la ficha (Motor, Nodos, …) se recuerda aparte. Cada panel tiene su
propio error boundary.

El borrador vive en el cliente mientras la ficha está abierta y no se guarda al
salir: al volver se ve lo publicado. Restaurar vuelve un campo al valor de arranque.
Mientras haya algo distinto de lo publicado, un panel a la derecha lista cada
cambio con el valor publicado y el nuevo, y un Deshacer que vuelve solo ese
campo. Descartar tira el borrador entero y Publicar es la única acción primaria
(`Ctrl`/`Cmd`+`S`); los dos botones están en ese panel. Un lector ve la ficha y
no puede editarla.

El botón derecho sobre el título de una sección ofrece «Abrir en pestaña nueva».
La sección se abre como otra pestaña del grupo de Configuración y la ficha que
sigue al menú conserva lo que ya mostraba. Si esa sección ya está en una
pestaña, se muestra esa en vez de abrir otra.

`?ejemplo=1`, o el enlace de la pantalla de entrada, pinta un documento falso y
no llama al servidor. Sirve para ver la ficha con el servicio parado.

### Qué no se trae del entorno

| Se queda en el arranque | Motivo |
|---|---|
| Cualquier `Secret` | La sesión no puede ser un almacén de tokens. |
| URLs, puertos, binarios, Redis, Postgres, claves de colas | El proceso ya arrancado no los relee. Cambiarlos es otro despliegue. |
| `config/autonomy.yaml`, `config/models.yaml`, el perfil | Siguen siendo ficheros de despliegue ([ADR-0031](../../adr/0031-configuracion-desde-el-panel.md)). El techo de autonomía solo puede bajar el YAML. |

Un campo que más adelante se marque `Dial` aparece solo en la ficha. El nombre
en castellano se añade en `escritorio/src/config/catalog.ts`; sin esa entrada
se ve la clave y una explicación genérica, y el formulario sigue completo.

## Riesgos

- Dos clientes pueden publicar a la vez. El `409` lo dice y pide recargar.
- Un layout guardado de una versión vieja se descarta si nombra un panel que ya
  no existe.
- El ejemplo puede confundirse con el servidor. La barra de estado dice
  «Ejemplo, sin servidor» y publicar avisa que no ha salido de la página.

## Criterios de hecho

- Los 32 diales de hoy tienen nombre, control acorde al tipo y explicación a la
  derecha en una ventana ancha.
- Publicar contra un `web` levantado usa el mismo contrato que el panel.
- Claro y oscuro salen de los tokens de Ant Design; Dockview los hereda.
- `make escritorio-check` pasa.

## Preguntas abiertas

1. ¿El `web` debe servir este cliente en otra ruta, o se queda como herramienta
   de desarrollo hasta que sustituya al panel? Este corte no lo sirve.
2. ¿Qué ajustes de arranque, que no son secretos, merecen ser diales de verdad
   (el worker los lee en la foto de la review)? No se decide aquí de golpe.
