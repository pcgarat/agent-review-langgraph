---
title: Glosario de Evaluaciones
order: 200
kind: glosario
summary: Qué significa cada palabra de las pantallas de Evaluaciones, en una o dos frases.
---

Es una lista para consultar, no para leer seguida. Si quieres entender cómo encaja todo, empieza por [cómo funcionan las evaluaciones](como-funcionan). El primer párrafo de cada entrada es lo que sale al pasar el ratón por la pantalla.

## Lo básico

### Casos de prueba {#casos-de-prueba}

Los siete cambios de código con las respuestas ya escritas. Aquí los ves y lanzas mediciones.

Es el examen de la review: [cómo funciona](como-funcionan#la-idea-un-examen-con-las-respuestas-escritas).

### Caso {#caso}

Un cambio de código inventado del que ya sabemos qué está mal y qué no.

### Tamaño {#tamano}

S pequeño, M mediano, L grande. En los grandes hay más que leer: cuestan más y se escapan más cosas.

### Fallos y trampas {#fallos-y-trampas}

Fallos: errores reales que la review debe encontrar. Trampas: cosas que parecen un error y no lo son; ahí debe callarse.

Los apuntó una persona al escribir el caso. En el código son `expected` y `must_not_report`. Hay una tercera clase, lo aceptable: comentarios ciertos pero sin valor, que ni suman ni restan.

### Revisor {#revisor}

Cada uno busca una clase de problema. El verificador y el orquestador no buscan fallos: juzgan y eligen, y aquí solo cuentan por lo que gastan.

En el código, los revisores se llaman *personas*.

### Hallazgo {#hallazgo}

Cada problema que ha señalado este revisor, sea verdad o no. Muchos hallazgos con poca precisión es ruido.

Puede ser un acierto, un repetido, una falsa alarma o algo aceptable.

### Tokens {#tokens}

Los trozos de texto que lee y escribe el modelo. Es lo que se paga: compara esta columna para saber quién gasta más.

### Llamadas {#llamadas}

Cuántas veces se preguntó al modelo. Un cambio brusco indica que el grafo ha trabajado de otra manera.

## Medir

### Medir {#medir}

Pone nota a la review con lo que has elegido arriba. Usa los valores de fábrica: no nota lo que publiques en Configuración.

Está explicado en [lo que «Medir» mide de verdad](como-funcionan#lo-que-medir-mide-de-verdad).

### Forma de medir {#forma-de-medir}

De dónde salen las respuestas del modelo: de una grabación o preguntándole en el momento.

### Con grabación {#con-grabacion}

Gratis. Reutiliza respuestas guardadas del modelo y da siempre lo mismo, así que cualquier diferencia se debe a tu cambio.

En la consola es `make eval`. Es un *replay*. [Por qué casi todo es gratis](como-funcionan#por-que-casi-todo-es-gratis-las-grabaciones).

### Con el modelo real {#con-el-modelo-real}

Cuesta dinero. Pregunta al modelo en el momento, y si la repites puede salir otra nota: no decidas con una sola.

En la consola es `make eval LIVE=1`.

### Grabar de nuevo {#grabar-de-nuevo}

Cuesta dinero. Para cuando una grabación ha caducado o has cambiado un modelo. La nueva queda aparte hasta que decidas hacerla oficial.

[Cuándo grabar y cuándo no](operativa-normal#cuando-grabar).

### Entero o por grupos {#entero-o-por-grupos}

Compara si un revisor acierta más leyendo todo el cambio de una vez o repartido en grupos de ficheros relacionados.

Hoy los casos no tienen la grabación «por grupos», así que esa mitad sale «sin grabación». En la consola es `make eval-banco`.

### Reviews completas {#reviews-completas}

Cuesta dinero. Pasa los siete casos por la configuración publicada y te deja leer qué escribió cada revisor. No pone una nota comparable.

[Capítulo 9](ver-una-review-por-dentro).

### Terminar con error si hay errores graves {#terminar-con-error}

No cambia la nota. Solo hace que un proceso automático se entere de que ha ido mal; si estás mirando la pantalla, no la necesitas.

En la consola es `STRICT=1`.

### Estimación de gasto {#estimacion-de-gasto}

El mínimo de preguntas que se harán al modelo. El gasto real puede ser bastante mayor.

### Desde el escritorio {#origen-escritorio}

Se lanzó con el botón «Medir». Se midió el código que tiene instalado el sistema.

### Desde la consola {#origen-consola}

Se lanzó con un comando. Se midió la copia del código de quien lo ejecutó, que puede tener cambios sin instalar.

## Qué se mide

### Qué se mide {#que-se-mide}

Elige el grafo entero salvo que quieras estudiar solo a un revisor.

### Qué se midió {#que-se-midio}

Qué parte del grafo pasó el examen. Solo tiene sentido comparar dos notas si aquí dicen lo mismo.

### Grafo entero {#grafo-entero}

Todos los pasos de una review de verdad, con los valores de fábrica. Es la nota que importa.

En el código, `grafo`.

### Un solo revisor {#un-solo-revisor}

Solo el de Corrección, que busca errores de lógica. Útil para estudiarlo a él, no para saber cómo sale la review.

En el código, `correctness` o `fabrica`.

### Un revisor, por grupos {#un-revisor-por-grupos}

El de Corrección, recibiendo el cambio en grupos de ficheros. Se compara con la fila «Un solo revisor» del mismo caso.

En el código, `auto`.

### Grabación completa {#grabacion-completa}

Contestaron todos los revisores posibles y se verificó todo. Permite probar gratis qué pasaría quitando o añadiendo piezas.

Se crea con `make eval-completa`. [Variantes gratis](probar-un-cambio#variantes-gratis).

### Configuración en uso {#configuracion-en-uso}

Lo publicado en Configuración el día que se lanzó. No compares su nota con la de «Medir», que usa los valores de fábrica.

### Leer otros ficheros {#leer-otros-ficheros}

Deja que el revisor abra ficheros que no están en el cambio. Hay fallos que no se pueden ver sin hacerlo.

### Verificador {#verificador}

Un segundo modelo que intenta desmentir cada comentario. Sirve para quitar falsas alarmas, a costa de más llamadas.

## El resultado

### Resultado {#resultado}

El resumen de la medición en dos palabras.

### Aprobada {#resultado-aprobada}

Se midieron todos los casos y no hay errores graves. Buena para comparar con ella lo que venga después.

Puede quedar algún caso sin grabación, que no cuenta.

### Con errores graves {#resultado-con-errores-graves}

Hay nota, pero algún caso tiene un error que no se compensa con la media. Mira la columna «Errores graves».

Hoy es lo habitual: la review cae en trampas en cinco de los siete casos.

### No se pudo medir {#resultado-no-se-pudo-medir}

Al menos un caso se quedó sin nota, así que el total no vale. Casi siempre es una grabación caducada.

[Qué hacer](problemas-frecuentes#un-caso-sale-no-se-pudo-medir).

### Mejora {#resultado-mejora}

Por grupos sale mejor en algún caso y no empeora en ninguno.

### Empeora {#resultado-empeora}

Por grupos sale peor en algún caso. Basta uno, aunque otros mejoren.

### Sin diferencia clara {#resultado-sin-diferencia-clara}

Por grupos no gana ni pierde: sale igual, o mejora unas cosas y empeora otras.

### Solo diagnóstico {#resultado-solo-diagnostico}

Son reviews completas: sirven para leer qué pasó en cada caso, no para comparar notas.

### En curso {#resultado-en-curso}

Aún faltan casos por terminar. Vuelve a abrirla dentro de un rato.

### Fallos encontrados {#fallos-encontrados}

De los fallos que tenía el caso, cuántos vio el grafo antes de filtrar. No dice nada de cuánto comentó de más.

Es el *recall*. Si sale solo el porcentaje, el caso tiene fallos de otra herramienta que no entran en la cuenta.

### Precisión {#precision}

De lo que señaló, sin contar lo repetido, qué parte era un fallo de verdad. Un 20 % quiere decir que cuatro de cada cinco avisos son falsos.

### Repetidos {#repetidos}

Comentarios que vuelven a señalar un fallo ya encontrado. No son aciertos ni falsas alarmas, y no cambian la precisión.

Son verdad, pero alargan el comentario. Repetir una trampa no cuenta aquí: sigue siendo una falsa alarma. Las mediciones antiguas no los contaban y enseñan «—».

### Identificador {#identificador}

El nombre único de esta medición. Úsalo para citarla o buscarla.

### Commit {#commit}

La versión del repositorio que se midió. Desde el escritorio no se puede saber y pone «sin commit»: es normal.

### Versión del código {#version-del-codigo}

Una huella del programa medido. Si dos mediciones tienen la misma, midieron exactamente el mismo código.

### Ficha {#ficha}

Abre la review de este caso, con lo que dijo cada revisor. Solo la tienen las reviews completas.

## Errores graves

### Errores graves {#error-grave}

Lo que nunca se perdona, por buena que sea la media: perder un fallo P0, dar una falsa alarma grave o dejar código sin revisar.

En el código, *compuertas*.

### Fallo P0 sin encontrar {#error-p0-sin-encontrar}

Se le escapó un fallo de los más graves. Es lo primero que hay que arreglar.

### Falsa alarma grave {#error-falsa-alarma-grave}

Cayó en una trampa, o dio por muy grave (P0 o P1) algo que no es un problema. Quita credibilidad a los avisos buenos.

### Parte sin revisar {#error-parte-sin-revisar}

Falló una llamada al modelo y ese trozo no lo leyó nadie. No te fíes de la nota de este caso: repite la medida.

### Un caso no se pudo medir {#caso-no-se-pudo-medir}

No es un cero, es que no hay nota. Si ha caducado la grabación, hay que grabar el caso de nuevo.

[Todos los motivos](problemas-frecuentes#un-caso-sale-no-se-pudo-medir).

### Sin grabación {#sin-grabacion}

Nadie ha grabado este caso para lo que se pidió medir. No es un error ni cuenta en contra.

### Prueba de regresión {#prueba-de-regresion}

Comprobar que un cambio no estropea lo que funcionaba. Pasa solo si ningún caso tiene errores graves.

[Cómo hacerla](aplicar-el-cambio#paso-4-comprobar-que-no-has-roto-nada).

## Qué falló y por qué

### Qué falló y por qué {#motivo}

Cada fallo perdido y cada trampa en la que cayó, con el paso donde se torció. Es la pista para saber qué cambiar.

[De cada motivo a la pieza que hay que tocar](mejorar-el-grafo#si-se-le-escapan-fallos).

### Encontrado {#motivo-encontrado}

La review vio este fallo.

### Cayó en la trampa {#motivo-cayo-en-la-trampa}

Señaló como error algo que está bien. Mira en «Por revisor» quién lo hace más; el verificador debería haberlo parado.

[Si comenta de más](mejorar-el-grafo#si-comenta-de-mas).

### No lo vio {#motivo-no-lo-vio}

Tuvo el código delante y no dijo nada. Se arregla en la guía o en el modelo del revisor.

### No podía verlo {#motivo-no-podia-verlo}

Para verlo hacía falta leer código que no se le dio. No toques su guía: prueba a dejarle leer otros ficheros.

### Fichero sin revisar {#motivo-fichero-sin-revisar}

Ningún revisor leyó ese fichero, por tamaño, por presupuesto o porque falló la llamada. Mira «Lotes y coste» en Configuración.

### Su revisor no participó {#motivo-su-revisor-no-participo}

Las reglas de entrada dejaron fuera al revisor de esta especialidad por el tipo de ficheros del cambio.

### No se llamó a su revisor {#motivo-no-se-llamo-a-su-revisor}

El orquestador pensó que ese revisor no hacía falta. Se arregla en la guía del orquestador, no en la del revisor.

### Señaló otro sitio {#motivo-senalo-otro-sitio}

Habló del problema, pero en otro fichero o a más de cinco líneas de donde está. No cuenta como encontrado.

### Lo descartó el verificador {#motivo-lo-descarto-el-verificador}

Un revisor lo encontró y el verificador dijo que era falso. Se arregla en el verificador.

### Lo descartó la política {#motivo-lo-descarto-la-politica}

Se encontró, pero las reglas de publicación no lo dejaron pasar. Revisa la política en «Alcance y autonomía».

### No cupo en lo publicado {#motivo-no-cupo}

Se encontró, pero otros comentarios fueron por delante y no quedó sitio. Suele arreglarse quitando ruido.

## Por revisor

### Por revisor {#por-revisor}

Reparte aciertos, trampas y gasto entre los revisores, sumando todos los casos. Sirve para ver quién aporta y quién mete ruido.

### Antes de filtrar {#momento-antes-de-filtrar}

Todo lo que señalaron los revisores. Úsalo para juzgar si buscan bien.

En el código, `merged`.

### Tras la política {#momento-tras-la-politica}

Lo que queda después del verificador y de las reglas. Si aquí se pierde un fallo, lo quitó uno de esos dos.

En el código, `policy`.

### Publicado {#momento-publicado}

Lo que leería quien propuso el cambio. Es lo que de verdad importa.

En el código, `published`.

### Fallos que le tocan {#fallos-que-le-tocan}

Cuántos fallos de su especialidad hay en los casos. Con 0, el examen no puede decir si este revisor es bueno.

### Fiabilidad {#fiabilidad}

Si hay fallos bastantes para creerse los porcentajes de esta fila. Mírala antes que ellos.

### Datos suficientes {#fiabilidad-datos-suficientes}

Le tocan 5 fallos o más: el porcentaje significa algo.

### Pocos datos {#fiabilidad-pocos-datos}

Le tocan menos de 5 fallos. Uno más o menos mueve mucho el porcentaje: no decidas con él.

### Sin datos {#fiabilidad-sin-datos}

No le toca ningún fallo, así que no se sabe si acierta. Que salga vacío no significa que sobre.

[La mejora que engaña](saber-si-mejora#la-mejora-que-engana).

### Encontrados por el revisor {#encontrados-por-revisor}

De los fallos de su especialidad, los que vio él. Lo que encuentra de otras especialidades no se suma aquí.

### Trampas del revisor {#trampas-por-revisor}

Las trampas en las que cayó este revisor. Si varios caen en la misma, cuenta para todos.

### Repetidos del revisor {#repetidos-por-revisor}

Las veces que este revisor vuelve a señalar un fallo que ya había señalado él. Si lo repite otro revisor, no se suma aquí.

Por eso esta columna suma menos que los [repetidos](#repetidos) de la tabla de casos. Un «—» quiere decir que alguna medición es de antes de contarlos.

## Comparar

### Comparar con {#comparar-con}

Elige la medición de antes del cambio. El veredicto dirá si la que tienes abierta es mejor.

[Comparar dos mediciones](saber-si-mejora#comparar-dos-mediciones).

### Encontrados en esta {#encontrados-en-esta}

El porcentaje de fallos encontrados en la medición que tienes abierta.

### Encontrados en la otra {#encontrados-en-la-otra}

El porcentaje de fallos encontrados en la medición que has elegido.

### Veredicto {#veredicto}

Compara la fila con su referencia. No mira solo los fallos encontrados: también la precisión, las falsas alarmas P0 o P1 y los ficheros leídos.

En una medición normal está vacío: no hay con qué comparar hasta que usas «Comparar con…».

### Veredicto: mejora {#veredicto-mejora}

Algo ha mejorado y nada ha empeorado. Puede salir con los mismos fallos encontrados, si hay menos ruido.

### Veredicto: empeora {#veredicto-empeora}

Algo ha empeorado y nada lo compensa. Abre este caso en las dos mediciones y busca qué ha cambiado.

### Veredicto: sin diferencia clara {#veredicto-sin-diferencia-clara}

O está todo igual, o unas cosas suben y otras bajan. No se puede llamar mejora.

También sale si las dos mediciones se contaron [con criterios distintos](saber-si-mejora#criterios-distintos); entonces lo dice al lado.

### Veredicto: referencia {#veredicto-referencia}

Es la fila con la que se comparan las demás de este caso.

## Grabaciones

### Grabación {#elegir-grabacion}

Con qué respuestas guardadas medir. Elige una provisional solo para decidir si te la quedas.

### Fichero de grabación {#fichero-de-grabacion}

La grabación a la que sustituiría. `recorded_grafo.json` es la del grafo entero.

### Grabación oficial {#grabacion-oficial}

Las respuestas guardadas en el repositorio, que usa todo el mundo. Solo cambian con un commit.

### Grabación provisional {#grabacion-provisional}

Respuestas nuevas del modelo, pendientes de que alguien decida. No cuentan para nadie hasta que se hacen oficiales.

Los comandos la llaman *candidata*. [Cómo decidir](pantalla-grabacion-provisional#como-decidir).

### Grabación en verde {#grabacion-valida}

Corresponde al caso tal como está hoy. Si cambió una guía, eso solo se descubre al medir.

Un cambio de modelo no se descubre ni así: [cuándo grabar](operativa-normal#cuando-grabar).

### Grabación caducada {#grabacion-caducada}

El caso cambió después de grabarla: estas respuestas son de otra pregunta. Usa «Grabar de nuevo».

### Grabación ilegible {#grabacion-ilegible}

El fichero está roto y no se puede usar. Recupéralo del repositorio o graba el caso de nuevo.

### Con una grabación provisional {#medida-con-provisional}

Se usaron respuestas que aún no son oficiales. Pulsa para abrir esa grabación.

### Medir con esta grabación {#medir-con-esta}

Te dice qué nota sacaría el caso si la hicieras oficial. Hazlo siempre antes de decidir.

### Medición al grabarla {#medicion-al-grabarla}

La nota que salió mientras se grababa. Ábrela para ver qué falló.

### Aún no es oficial {#aun-no-es-oficial}

No afecta a nadie. Si no te convence, puedes dejarla así.

### Ya es oficial {#ya-es-oficial}

Se copió a su caso. Si se hizo por consola, puede faltar el commit.

### Fue oficial {#fue-oficial}

Se copió a su caso en algún momento, pero la oficial de hoy es otra: ya no coincide con el fichero. Se recupera con `git revert`.

### No se puede medir {#no-se-puede-medir}

La grabación no se reproduce con el código de hoy: no serviría como oficial. El motivo dice por qué; lo normal es que se grabara con un prompt viejo o que el fichero esté roto.

Si la ficha avisa de que `web` lleva otro código, haz `make up` antes de nada: puede que la grabación esté bien. Si no, graba otra.

### Provisional caducada {#provisional-caducada}

El caso cambió después de grabarla: ni se puede medir ni hacer oficial. Graba otra.

### Igual que la oficial {#igual-que-la-oficial}

Las dos tienen las mismas respuestas: hacerla oficial no cambiaría nada.

### Sin oficial con ese nombre {#sin-oficial-con-ese-nombre}

No sustituiría a ninguna: sería la primera de este tipo en el caso.

### Hacer oficial {#hacer-oficial}

Guarda estas respuestas en su caso y hace el commit de ese fichero en la rama actual. No lo sube al remoto.

[Cuándo hacerlo](operativa-normal#cuando-hacer-oficial-una-grabacion-provisional) y [cómo se hace](aplicar-el-cambio#hacerla-oficial).

### Subir la rama {#subir-rama}

Manda al remoto todos los commits de la rama actual que aún no están allí, no solo la última grabación. Antes te los enseña.

[Cómo se sube](aplicar-el-cambio#subir-la-rama).

### Diferencia con la oficial {#diferencia-con-la-oficial}

Verde, lo que añade esta; rojo, lo que desaparece. Que cambie el texto es normal: decide por la nota.

## El analista

### Analista {#analista}

Claude trabajando solo en mejorar la review. Aquí ves lo que ha intentado, lo que ha gastado y lo que propone.

[Cómo se usa](pantalla-analista).

### Mejorar con Claude {#mejorar-con-claude}

Cuesta dinero. Claude busca qué falla en esta medición, prueba cambios y, si mejora, abre un PR. De fábrica lo revisas tú; con más permiso, puede aplicarse solo.

[Cómo se lanza](pantalla-analista#lanzar-una-sesion).

### Sesión {#sesion-del-analista}

Un intento de mejora, de principio a fin. La lanza una persona o sale sola, según Configuración. Solo hay una en marcha a la vez.

### Paso a mejorar {#paso-a-mejorar}

La pieza de la review en la que se centra: un revisor, el orquestador, la verificación… Si no lo tienes claro, que lo elija Claude.

[Qué pieza tocar](mejorar-el-grafo).

### Tope de llamadas {#tope-de-llamadas}

Cuántas preguntas puede hacer al modelo mientras mide sus cambios. Al llegar, se corta aunque Claude quiera seguir.

### Tope de tiempo {#tope-de-tiempo}

Cuánto puede trabajar. Si se le acaba, se para.

### Gastado hoy {#gasto-de-hoy}

Las llamadas de todas las sesiones de hoy, con las del juez. Al llegar al tope del día no se puede lanzar otra hasta mañana.

### Pasos {#pasos-de-la-sesion}

Lo que dice Claude, lo que hace y lo que le contesta cada orden, del primero al último.

### Lo que ha probado {#lo-probado}

Cada idea y qué salió. Las que no funcionaron también valen: evitan repetirlas.

### Informe de Claude {#informe-del-analista}

Lo escribe Claude, con cifras que ha medido él. Léelo como una propuesta, no como una nota oficial.

### Juez {#juez}

Otro proceso que repite la medida de la propuesta sin fiarse de Claude. Usa el examen de siempre, casos que Claude no ha visto y lo que tienes publicado en Configuración.

[Cómo leer su tabla](pantalla-analista#el-juez).

### Gasto del juez {#gasto-del-juez}

Lo que ha preguntado al modelo para medir la propuesta. Va aparte del gasto de la sesión y también cuenta en el tope del día.

### Casos vistos {#casos-vistos}

Los casos de prueba de siempre. Claude los conoce, así que una mejora solo en ellos puede ser que se haya aprendido el examen.

### Casos apartados {#casos-apartados}

Casos que Claude no puede ver. De ellos solo se enseña la suma: nunca un nombre ni qué había que encontrar.

### Encontrados, según el juez {#juez-encontrados}

De los fallos que había en esos casos, cuántos se habrían publicado. Más es mejor.

### Precisión, según el juez {#juez-precision}

De lo que se habría publicado, qué parte era un fallo de verdad. Más es mejor.

### Trampas, según el juez {#juez-trampas}

Cuántas falsas alarmas conocidas se habrían publicado, de media en cada vuelta. Menos es mejor.

### Margen de azar {#margen-de-azar}

Lo que cambia la cifra de una vuelta a otra sin tocar nada, porque el modelo no contesta siempre igual.

### Faltan casos {#juez-faltan-casos}

Tiene pocos fallos con los que comparar, o no hay casos apartados. No dice que vaya peor: dice que no se sabe.

### El juez no pudo medir {#juez-no-se-pudo-medir}

Alguna vuelta falló dos veces, o no le alcanzaba el tope. El motivo sale debajo.

### Sin juzgar {#juez-sin-juzgar}

El juez no ha medido la propuesta. El motivo sale debajo: puede ser que toque el examen o que el juez no respondiera.

### Ajustes que propone {#propuesta-de-configuracion}

Los valores de Configuración que midió el juez. Llevarlos al borrador no publica nada: los revisas y los publicas tú.

[Cómo se usan](pantalla-analista#llevar-al-borrador).

### Lo que se ha aplicado solo {#lo-aplicado-solo}

Los ajustes que publicó la sesión sin esperar a nadie, porque Configuración se lo permite. Si no aplicó nada, dice qué ha faltado.

[Cuándo aplica algo y cómo se deshace](pantalla-analista#que-se-aplique-solo).

### Ficheros protegidos {#ficheros-protegidos}

Los casos, la forma de puntuar y las comprobaciones automáticas. Si se cambian, puede haber mejorado el examen y no la review.

[Qué hacer](pantalla-analista#rama-protegida).

### Sesión en cola {#sesion-en-cola}

Espera a que el analista esté libre. Aún no ha gastado nada.

### Sesión preparando {#sesion-preparando}

Hace una copia del código para trabajar sin tocar el original.

### Sesión trabajando {#sesion-trabajando}

Claude busca, cambia y mide. Es la parte larga y la que gasta.

### Sesión comprobando {#sesion-comprobando}

Se revisa que el cambio no lleve contraseñas ni claves antes de que salga de aquí.

### Lo mide el juez {#sesion-juzgando}

Claude ya ha terminado. El juez repite la medida con sus propios casos, y puede tardar horas.

### Abriendo el PR {#sesion-abriendo-el-pr}

Se sube el cambio a GitHub como propuesta.

### PR abierto {#sesion-pr-abierto}

Hay una propuesta en GitHub. Dentro se ve si el juez confirma la mejora. Falta que una persona la revise, salvo que la ficha diga que GitHub la aceptará sola.

### Sesión sin mejora {#sesion-sin-mejora}

Nada de lo que probó mejoraba lo suficiente. No es un error: no hay PR.

### Sesión fallida {#sesion-fallida}

Se cortó y no hay propuesta. Ábrela para ver el motivo. No se repite sola.

### Sesión cancelada {#sesion-cancelada}

Alguien la paró. Lo que ya había gastado cuenta en el tope del día.

## Mientras se mide

### En cola {#medicion-en-cola}

Espera turno: las mediciones se hacen de una en una.

### En marcha {#medicion-en-marcha}

Está midiendo. Puedes cerrar esta pestaña: la medición seguirá y saldrá en la lista.

### Terminada {#medicion-terminada}

Ya está guardada. Ábrela para ver la nota.

### Fallida {#medicion-fallida}

Se cortó y no hay nota. El recuadro rojo dice por qué, y «Salida» da el detalle.
