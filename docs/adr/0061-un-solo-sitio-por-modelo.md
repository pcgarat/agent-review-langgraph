# ADR-0061 — El modelo de cada rol vive solo en su dial

- **Estado:** Aceptado
- **Fecha:** 2026-12-07

Spec: [055](../iniciativas/archivo/055-un-solo-sitio-por-modelo/spec.md) (D1, D2).
Sustituye, de [ADR-0015](0015-registro-declarativo-de-modelos.md), el `bindings`
del registro; de [ADR-0042](0042-motor-y-modelo-por-review.md) §3 y §4, el dial
vacío como herencia del YAML y los `bindings` del anuncio; de
[ADR-0046](0046-la-configuracion-de-despliegue-pasa-a-diales.md) §2, los
`bindings` como parte del dial documento.

## Contexto

El modelo de un rol se podía escribir en dos sitios: el `binding` del registro
y el dial `llm_model_<rol>`. El dial vacío heredaba del registro
(`resolve_bindings`) y el del panel ganaba en silencio. El registro no tenía
editor, así que un operador veía «hereda» sin poder cambiarlo.
[ADR-0045](0045-lo-publicado-manda-en-cada-tramo.md) prohíbe ese escritor doble.

## Decisión

1. **Un dato, un sitio.** Proveedores, modelos, capacidades y `params` siguen
   en `models_registry`. El modelo de cada rol solo existe en
   `llm_model_<rol>`. Vacío y `off` son rol sin modelo. `off` se conserva
   porque lo escriben los pines de una review y está en revisiones anteriores.
2. **La migración `0017` no cambia el modelo con el que corre nadie.** Copia
   cada `bindings[rol]` al dial vacío y después quita la clave, en una
   revisión y la misma transacción. Un dial con valor se conserva. Si el
   documento ya no trae `bindings`, no escribe. `MODELS_REGISTRY_SEED` no se
   edita: la `0006` está publicada. «Restaurar valores» del registro es
   `models_registry_factory()`, sin la clave. El de fábrica de
   `llm_model_correctness`, `llm_model_fixer` y `llm_model_verifier` pasa a
   ser el de esa siembra.
3. **Un documento con `bindings` no carga.** El mensaje nombra la migración
   `0017` y Nodos. Publicarlo responde 400. Un worker nuevo contra un
   documento viejo no arranca, y dice por qué.
4. **La review sigue montando una vista del registro.** `for_review` recibe
   el mapa de la foto del hilo, comparte la caché de puertos y vuelve a
   comprobar que el modelo existe, que es `chat` y que el verificador no
   comparte modelo con una persona. `model_for` lee ese mapa, no el documento.
   El registro base lo llena con los diales publicados. Reanudar no sigue un
   dial publicado después.

## Consecuencias

- El anuncio de motores deja de llevar `bindings`. El panel ya tiene los
  diales. Un dial vacío en la ficha es «sin modelo».
- `check_choice`, con el motor `llm`, exige al menos una persona. Antes solo
  lo hacía si el documento encendía alguna.
- La ficha de un modelo (056) puede decir qué roles lo usan enlazando a
  Nodos. No hay una segunda ficha que editar.

## Alternativas descartadas

- **Dejar `bindings` y añadirle editor.** Seguirían dos escritores. El que no
  se tocara mentiría.
- **Dos revisiones, una para copiar y otra para borrar.** Van en la misma
  transacción: la segunda no sobrevive a un fallo que la primera no
  sobreviva, y el número de revisión del documento sube sin necesidad.
- **Seguir llamando al método `with_bindings`.** El criterio era que `src/`
  no mencionara la palabra salvo el cargador y la migración.
