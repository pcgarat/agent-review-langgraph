---
title: 4. Qué pieza tocar
order: 120
kind: guia
summary: Cómo pasar de lo que falla en una medición a la pieza que hay que cambiar.
---

Tienes una medición delante y has elegido un problema. Este capítulo te dice **qué pieza hay que tocar**. El orden completo del trabajo está en [la operativa normal](operativa-normal).

## Si se le escapan fallos

Busca el fallo en la columna «Qué falló y por qué» y lee su motivo:

| Motivo | Qué pasó | Qué pieza tocar | ¿Cuesta probarlo? |
|---|---|---|---|
| **No lo vio** | Tuvo el código delante y no dijo nada | La guía o el modelo de ese revisor | Sí |
| **No se llamó a su revisor** | El orquestador no eligió al revisor de esa especialidad | La guía del orquestador | Sí |
| **Su revisor no participó** | Las reglas de entrada dejaron fuera al revisor de esa especialidad | Las reglas que deciden qué revisores entran según los ficheros | Sí |
| **Señaló otro sitio** | Habló del problema, pero lo puso en otro fichero o lejos de la línea | La guía del revisor: que señale dónde está el error, no dónde se nota | Sí |
| **No podía verlo** | Hacía falta leer código que no tenía permiso para abrir | Dejarle leer otros ficheros | Sí |
| **Fichero sin revisar** | El fichero se quedó fuera por tamaño o presupuesto, o falló la llamada | El reparto del código («Lotes y coste» en Configuración) | Sí |
| **Lo descartó el verificador** | Un revisor lo encontró y el verificador dijo que era falso | La guía del verificador | Sí; gratis si solo cambias cuánto se verifica |
| **Lo descartó la política** | Se encontró, pero las reglas no lo dejan pasar | Las reglas de la política | No |
| **No cupo en lo publicado** | Se encontró, pero otros comentarios fueron por delante | El tamaño máximo del comentario, o quitar el ruido que ocupa su sitio | No |

Los tres últimos son problemas de **filtro**: el fallo se encontró y se perdió después. Los demás son de **búsqueda**. No los mezcles: por mucho que mejores a un revisor, un fallo que ya encontraba y descartó otro paso se seguirá perdiendo.

## Si comenta de más

Es el problema principal de la review hoy. Sigue este orden, de lo más barato a lo más caro:

1. **Mira quién mete el ruido.** En «Por revisor», ordena mentalmente por «Trampas» y por número de «Hallazgos». Suele concentrarse en pocos revisores.
2. **Prueba a quitar uno.** Es gratis. La prueba te dice si se pierde algún fallo sin él.
3. **Prueba a publicar menos.** También es gratis. Un comentario más corto deja fuera lo menos importante… y a veces un fallo de verdad.
4. **Mejora el verificador.** Su trabajo es justamente tumbar falsas alarmas. Si una trampa llega hasta «Publicado», es que no la tumbó. Cambiar su guía cuesta dinero, pero ataca la causa.
5. **Mejora la guía del revisor.** Explícale qué clase de cosa no debe señalar.

Mira también la columna **Repetidos** de la tabla de casos. Lo que hay ahí es verdad, así que el verificador no lo va a tumbar: casi siempre sobra porque varios revisores señalan el mismo fallo. Prueba los pasos 2 y 3, quitar uno o publicar menos.

> [!WARNING]
> No copies en una guía frases ni nombres de fichero de los casos de prueba. Aprobaría el examen porque le has dado la respuesta, no porque revise mejor. La herramienta que prueba las guías rechaza esas frases.

## Si gasta demasiado

En «Por revisor», mira la columna «Tokens». En la medición del 27 de diciembre de 2026, el verificador era el que más gastaba, con 873.000 tokens de unos 3,1 millones.

- **Verificar menos comentarios** es gratis de probar.
- **Quitar un revisor** que gasta y no aporta, también. Antes lee [la mejora que engaña](saber-si-mejora#la-mejora-que-engana).
- **Usar un modelo más barato** en un paso hay que pagarlo para probarlo.

## Un ejemplo de principio a fin

**Punto de partida.** La medición enseña muchas trampas y un consumo alto.

**Problema elegido.** En «Por revisor», el revisor **Adversarial**, que imagina formas de romper el código, cae en 7 trampas, y su columna «Fiabilidad» dice «Sin datos».

**Qué creo que pasa.** «Adversarial mete ruido y no aporta fallos que no encuentren los demás. Si lo quito, bajarán las trampas y el gasto sin perder fallos.»

**La prueba.** Quitar un revisor solo elimina respuestas que ya existen, así que es gratis:

```
make eval-barrido
```

**El resultado**, sumando los cinco casos en los que participa:

| | Con Adversarial | Sin Adversarial |
|---|---|---|
| Fallos encontrados | 22 de 22 | 22 de 22 |
| Trampas en las que cae, antes de filtrar | 12 | 10 |
| Trampas que se publican | 9 | 9 |
| Tokens | 3,47 millones | 3,04 millones |

Encuentra lo mismo, gasta un 13 % menos y cae en menos trampas, aunque las que llegan a publicarse son las mismas.

**La decisión.** Parece claro quitarlo, pero **todavía no se puede decidir**: ningún fallo de los casos es de la clase que busca Adversarial. El examen dice cuánto molesta, no cuánto vale. Lo correcto es [crear antes unos casos](crear-un-caso) con fallos de los suyos y repetir la prueba. El [capítulo 6](saber-si-mejora) explica cómo detectar estos engaños.

## Que lo haga Claude Code

Desde el escritorio, abre una medición y pulsa **Mejorar con Claude**: trabaja solo, con un tope de gasto, y ves cómo va en [la pantalla del analista](pantalla-analista).

También puedes hacerlo desde la consola, porque todo este método está escrito como instrucciones para Claude Code. Si lo abres en el repositorio y le pides «afina el grafo», sigue el mismo método: elige un paso, escribe la hipótesis, la prueba y abre una propuesta de cambio con la tabla de antes y después. No publica nada ni toca los casos: la decisión final es siempre de una persona.

> [!TECH]
> Las instrucciones son la skill `.agents/skills/afinar-grafo/`. Los números del ejemplo salen de la grabación completa, no de la medición normal: por eso no coinciden con los de «Por revisor».
