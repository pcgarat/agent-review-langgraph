# Binarios locales para la imagen (ver Dockerfile).
#
# La imagen descarga una version fija de twg y comprueba su SHA256 al construir:
# no hace falta copiar nada aqui. Un `bin/twg` sustituye a esa descarga, solo para
# probar otra version:
#   cp ~/.local/bin/twg bin/twg && docker compose build
#
# El binario no se versiona.
