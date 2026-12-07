Última modificación: 2026-12-07 | Creado: 2026-12-07

# Plan: un solo sitio para el modelo de cada rol

El *qué y por qué* vive en [`spec.md`](spec.md); las tareas, en [`todo.md`](todo.md).

## Overview

Un corte, en este orden: el contrato del registro deja de aceptar `bindings`,
el registro de una review pasa a `for_review`, los lectores (anuncio, deriva,
sondeo) hablan de diales, la migración `0017` copia y borra, y los documentos
vivos cuentan el sistema que queda. La 056 no se toca.

`0017` entra entre la `0016` y la `0018`. No se reutiliza ningún número.

## Decisiones de implementación

- **`resolve_roles` no valida.** Devuelve el mapa de los diales. Que el modelo
  exista, que sea `chat` y que el verificador sea independiente lo comprueba
  `for_review` al montar y `check_choice` al publicar. «Queda al menos una
  persona» solo corre en `check_choice`, y solo con el motor `llm`: un hilo
  con el interruptor apagado monta todos los roles a `None` a propósito.

- **El mapa vive en la instancia, no en `ModelsConfig`.** `from_settings`
  llena el registro base con `resolve_roles(role_dials(settings))`. No falla
  si el modelo no está en el registro: eso lo hace `probe` al arrancar, con
  un problema fatal, y `for_review` al montar. La clave de
  `RegistryProvider` incluye los diales de rol además del documento y el
  margen. Si no, un cambio de dial reutilizaría el mapa viejo.

- **Un hilo anterior a 036 usa el último `bindings` del historial.** Ya no hay
  YAML del que heredar, y un dial que ya tenía valor no era el modelo de ese
  hilo: la `0017` lo deja quieto. Si el historial ya no trae la clave, se usan
  los diales publicados. La foto de un hilo posterior a 036 sigue mandando
  (ADR-0042).

- **Una sola revisión.** `bindings_to_dials` copia y luego borra. Si el
  documento no trae la clave, la migración no escribe. `MODELS_REGISTRY_SEED`
  no se edita. `models_registry_factory()` le quita `bindings` después de
  aplicar la tabla de la `0016`.

- **El mensaje es el mismo al publicar y al arrancar.** Nombra la migración
  `0017` y Nodos. Quien despliega el worker nuevo sin haber migrado no pasa
  de `load_models_config`.

- **El desplegable deja de heredar.** En la SPA, la opción vacía dice «sin
  modelo». En el escritorio, un dial vacío cierra la ficha y el selector no
  pinta el modelo del anuncio. El anuncio ya no lleva `bindings`.

- **Los fixtures del *gold set* no se editan.** Son el código de un PR viejo,
  no el registro con el que corre el *replay*.

## Riesgos

- Cambiar el default de tres diales mueve `model_for` en cualquier `Settings()`
  de test que no fije el dial. Los registros de prueba que solo declaran
  `modelo-a` tienen que fijar el dial a ese modelo, o `for_review` rechaza el
  de fábrica.
- `scripts/status.py` lee `config.bindings`. No está en el criterio de `src/`,
  pero revienta si no se cambia. Lista los diales.
