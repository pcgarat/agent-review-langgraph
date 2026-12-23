"""Worker de evaluación (083): cola `reviews:evals` -> `run_eval` -> corrida.

Proceso aparte del worker de reviews: una medida larga del gold set no retrasa
la review de un PR. Corre un trabajo a la vez con la misma función que
`make eval` y deja la corrida en Postgres. Una grabación va a una candidata,
nunca al repositorio.
"""
