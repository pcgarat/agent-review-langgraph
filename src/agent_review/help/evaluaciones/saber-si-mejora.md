---
title: 6. Saber si mejora
order: 140
kind: guia
summary: Comparar dos mediciones y detectar las cuatro formas de engañarse.
---

Un número que sube no siempre es una mejora. Este capítulo te enseña a comparar y a desconfiar.

## Comparar dos mediciones

1. Abre la medición **nueva**, la de después del cambio.
2. Baja hasta **Comparar con…** y elige la de antes.
3. Lee la columna **Veredicto**, caso por caso.

Las dos tienen que haber medido lo mismo: los mismos casos y la misma opción en «Qué se mide». Si no, esas filas salen sin veredicto y te dicen por qué.

### Criterios distintos {#criterios-distintos}

Si al lado de «Sin diferencia clara» pone «se midieron con criterios distintos», las dos notas no se contaron igual. Pasa con las mediciones antiguas, las que enseñan «—» en «Repetidos»: entonces un comentario repetido contaba como falsa alarma. La precisión de ahora sale más alta sin que la review haya mejorado.

Lo que hay que hacer es volver a medir lo de antes: con grabación es gratis.

### Qué cuenta como mejora

Se miran cuatro cosas: los fallos encontrados, la precisión, cuántos ficheros se llegaron a revisar y cuántas falsas alarmas P0 o P1 hubo.

| Lo que pasa | Veredicto |
|---|---|
| Algo mejora y nada empeora | **Mejora** |
| Algo empeora y nada mejora | **Empeora** |
| Todo igual, o unas cosas suben y otras bajan | **Sin diferencia clara** |

La regla es exigente a propósito. Encontrar un fallo más a cambio de diez comentarios inútiles sale «Sin diferencia clara», no «Mejora».

> [!NOTE]
> Los **repetidos** no entran en el veredicto. Un cambio puede salir «Mejora» y repetirse más que antes: mira esa columna en las dos mediciones.

### Qué decides

- **Alguna mejora y ningún caso empeora:** buen candidato. Repasa los cuatro engaños de abajo.
- **Algún caso empeora:** ábrelo en las dos mediciones y busca qué fallo o trampa ha cambiado de motivo.
- **Todo sin diferencia clara:** el cambio no hace nada útil, o cambia unas cosas por otras. Tendrías que decidir a sabiendas qué prefieres.

## Los cuatro engaños

### 1. El azar

El modelo no contesta dos veces igual. Si mides con el modelo real antes y después, parte de la diferencia es suerte. Por eso el [examen de un paso](probar-un-cambio#examen-de-un-paso) repite tres veces cada lado y dice «no concluyente» si la diferencia es menor que esa variación.

**Cómo evitarlo:** no decidas con una sola medición con el modelo real. Las mediciones con grabación no tienen este problema, porque siempre dan lo mismo.

### 2. Los pocos datos

«Seguridad ha pasado del 50 % al 100 %» suena muy bien, hasta que ves que solo había dos fallos de seguridad. Es uno más.

**Cómo evitarlo:** mira la columna «Fiabilidad». Con menos de 5 fallos, no saques conclusiones del porcentaje.

### 3. La mejora que engaña {#la-mejora-que-engana}

Quitas un revisor, encuentra lo mismo y gasta menos. Parece perfecto. Pero si en los casos no hay **ningún** fallo de su especialidad, no podía aportar nada: le has puesto un examen de otra asignatura. Es como despedir al electricista porque no arregló ningún grifo.

**Cómo evitarlo:** antes de quitar algo, comprueba que el examen le daba la oportunidad de lucirse. Si «Fallos que le tocan» dice 0, primero hay que [crear casos](crear-un-caso) con fallos de los suyos.

### 4. Aprenderse el examen

Si ajustas las guías mirando siempre los mismos siete casos, acabarás con un sistema muy bueno en esos siete casos y no necesariamente en los demás. Le pasa a cualquiera que estudia solo con exámenes de otros años.

**Cómo evitarlo:** para eso están los **casos apartados**, que se guardan fuera del repositorio y no ve quien hace los ajustes. Se miden con:

```
make eval-apartados
```

Es gratis y necesita el sistema en marcha. Da una línea para los siete casos de siempre (`vistos`), otra para los apartados y un `veredicto`, que es el peor de los dos. A propósito, no dice qué falló en los apartados: si lo dijera, dejarían de servir.

Si con tu cambio los vistos mejoran y los apartados no, te has aprendido el examen.

Mide el código de tu copia del repositorio, no un fichero de propuesta. Y usa grabaciones: si el cambio altera lo que se pregunta al modelo, dirá `no medible` hasta que se renueven.

## Más caro no es mejor

Casi cualquier cosa mejora si gastas más: más revisores, más verificaciones, un modelo más grande. Eso no es una mejora gratis, es un precio. Dilo siempre junto: «encuentra un fallo más y cuesta un 30 % más». Así quien decide sabe qué está comprando.

Un ejemplo al revés, sacado de las variantes gratis del 27 de diciembre de 2026. Con sitio para 4 bloques en el comentario en lugar de 8:

| | 8 bloques | 4 bloques |
|---|---|---|
| Fallos que llegan a publicarse | 24 de 24 | 21 de 24 |
| Trampas que se publican | 9 | 4 |

Menos de la mitad de trampas a cambio de tres fallos. No hay una respuesta correcta en los datos: es una decisión sobre qué molesta más. Los números sirven para tomarla sabiendo lo que se pierde.

## Antes de dar algo por bueno

- [ ] Medí antes de cambiar nada.
- [ ] Cambié una sola cosa.
- [ ] Ningún caso empeora, o sé explicar por qué lo acepto.
- [ ] La diferencia es mayor que el azar.
- [ ] Hay fallos suficientes de esa especialidad.
- [ ] Los casos apartados tampoco empeoran.
- [ ] Sé cuánto más o cuánto menos cuesta.
