# ADR-0049 — Lo publicado no redirige un secreto ni borra diales que no ve

- **Estado:** Aceptado
- **Fecha:** 2026-12-05

## Contexto

Dos caminos distintos hacían que un valor publicado eligiera algo que no debía.

El registro de modelos aceptaba como `api_key` cualquier secreto de origen
`tercero`. Publicar un `base_url` ajeno con `${GITHUB_TOKEN}` o
`${TWG_BBC_TOKEN}` mandaba ese Bearer al host elegido. El `docker login` del
sandbox tomaba el host del primer segmento de `ci_image`, que también es un dial,
y le entregaba `SANDBOX_REGISTRY_TOKEN`.

Por otro lado, `POST /config` sustituye el jsonb entero. Un proceso del panel
anterior, que no conoce `models_registry`, `repo_profile`, `autonomy_policy` ni
`node_prompts`, publica su catálogo después de las migraciones `0005`–`0009` y
esas claves desaparecen. Las migraciones ya anotadas no las reponen. Parar `web`
y `worker` a la vez evita la carrera, pero no corrige un proceso que ya está
sirviendo el POST viejo.

## Decisión

1. `api_key` solo puede referenciar una clave de proveedor. Hoy es
   `LLM_API_KEY`. Publicar otra referencia responde `400`. Resolverla en el
   worker, si el documento ya estaba publicado, lanza y no pone el valor en
   `Authorization`.
2. El host del registro es `SANDBOX_REGISTRY_HOST`, variable de entorno, no un
   dial. `docker login` y la prueba de la credencial hablan solo con ese host.
   Si `ci_image` apunta a otro, el pull falla y el token no sale. Sin host
   configurado, tampoco.
3. Publicar fusiona: las claves que el formulario no envía se conservan y las
   que envía ganan. La migración `0010` instala el mismo criterio como disparador
   `BEFORE UPDATE` en `panel_config`, para que el proceso viejo, que no tiene
   este código, tampoco borre. El historial del proceso nuevo guarda el documento
   ya fusionado.

Si el borrado ya ocurrió antes de `0010`, se restaura la fila de
`panel_config_history` del actor `migracion-0008` (o la posterior que aún tenga
los diales documento) y se borran las revisiones de historial posteriores: si
no, el siguiente publish choca con la clave primaria. No se reabre `0004`.

## Consecuencias

- Un operador puede cambiar tag y digest de la imagen dentro del host
  configurado. No puede elegir otro registro.
- Añadir un proveedor con otra clave de entorno es añadirla a
  `PROVIDER_API_KEYS`, no aceptar cualquier secreto de tercero.
- Un panel nuevo sigue enviando el catálogo entero, así que la fusión no cambia
  lo que publica. Cambia lo que sobrevive a un escritor que no lo conoce.
- El disparador es superficial (`||` de jsonb). Una clave enviada sustituye el
  objeto completo.

## Alternativas descartadas

- **Solo parar `web` y `worker` a la vez.** Evita la carrera si se cumple. No
  protege un proceso que sigue en marcha ni un POST que ya se hizo.
- **Rechazar en el POST nuevo un documento incompleto y no tocar la base.** El
  proceso viejo no pasa por ese código: su `UPDATE` llega igual.
- **Sacar el host del `ci_image` de fábrica.** Sigue siendo un valor que el
  perfil publicado puede cambiar, que es el problema.
