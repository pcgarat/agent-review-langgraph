# Puerta de la terminal

Una persona te lo pide en su consola, con el stack a mano. Lo común está en
[SKILL.md](SKILL.md).

- Trabaja en una rama o un worktree suyo. Abres tú el PR, con el informe en el
  cuerpo.
- Puedes partir también de las trazas de una review real o de las pistas de
  `make eval-maestro`, sobre un PR que elija la persona. Lo visto en un PR
  real es una pista: el cambio se mide en el gold set, y el PR no se vuelve a
  correr con la candidata.
- No hay tope de gasto por sesión.
- Los apartados se miden con `make eval-apartados`, la única medida suya
  permitida. En la tabla del informe van sus líneas `vistos:` y `apartados:` y
  el `veredicto:`; manda el peor de los dos grupos. Sin esa tabla no se abre el
  PR. Si no se pudo correr, se dice.

## Órdenes que piden el stack

Review entera de los vistos y de los apartados. Solo agregados y el
veredicto, el peor de los dos. Pide el stack. No toma `CANDIDATA=`: mide
el grafo de producción del árbol. Un cambio de código en la rama sí entra;
un YAML de candidata se mide en vistos con el examen.

```bash
make eval-apartados
```

Grabación completa, si falta y una persona pide pagarla. Avisa del mínimo
de llamadas, deja una candidata `gr-…` en Postgres. Hacerla oficial escribe
en `tests/eval/gold/` y no se hace sin que la persona lo pida. El escritorio
también commitea ese fichero; la consola no:

```bash
make eval-completa CASE=s-reembolso
make eval-promover CANDIDATA=gr-…
```

Pistas de un PR real que elija una persona. No llama al modelo. Pide el
stack:

```bash
make eval-maestro REPO=owner/nombre PR=42
make eval-maestro REPO=owner/nombre PR=42 COMMIT=1a2b3c
make eval-maestro REPO=owner/nombre PR=42 JSON=1
```

`make eval-apartar` carga apartados: es trabajo de una persona, no del
analista.
