#!/bin/sh
# Cierra a Claude la red interna del contenedor `analista` (090). En ese netns
# conviven dos usuarios: root habla con Redis y Postgres, que no se defienden
# solos, y Claude tiene Bash. La regla va por usuario: a Claude le quedan la
# pasarela e Internet. Este proceso es el único con NET_ADMIN.
set -eu

# El uid de `claude` en la etapa `analista` del Dockerfile (test_compose lo compara).
# `juez-egress` lo cambia por el del hijo del juez.
CLAUDE_UID=${EGRESS_UID:-10001}
# Con `1` no queda nada más que la pasarela: ni Internet, ni DNS, ni loopback. Es lo que
# necesita el hijo del juez, que tiene delante el código de un caso apartado.
ONLY_GATEWAY=${EGRESS_ONLY_GATEWAY:-0}
HOST=analista-gateway
PORT=4100
# Rutas de Compose. Las variables solo existen para probar el script fuera
# del contenedor.
DIR=${ANALISTA_EGRESS_DIR:-/run/egress}
READY=$DIR/ready
RESOLV=${ANALISTA_EGRESS_RESOLV:-/etc/resolv.conf}
NETDEV=${ANALISTA_EGRESS_NETDEV:-/proc/net/dev}
IF_INET6=${ANALISTA_EGRESS_IF_INET6:-/proc/net/if_inet6}
# Corto: tras un reinicio del analista, es lo que tarda en volver a haber marca.
INTERVAL=15

# Lo que no es Internet: privadas, CGNAT, enlace local (169.254.169.254 incluida),
# pruebas, multicast y reservadas.
NETS4="0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 127.0.0.0/8 169.254.0.0/16 172.16.0.0/12
192.0.0.0/24 192.168.0.0/16 198.18.0.0/15 224.0.0.0/4 240.0.0.0/4"
# Y sus equivalentes. Las cuatro últimas llevan una IPv4 dentro: NAT64, 6to4 y la
# IPv4 mapeada darían un rodeo a las de arriba.
NETS6="::/128 ::1/128 fc00::/7 fe80::/10 fec0::/10 ff00::/8
64:ff9b::/96 64:ff9b:1::/48 2002::/16 ::ffff:0:0/96"

mkdir -p "$DIR"
# La marca de un arranque anterior no vale. Se borra antes de tocar nada: el
# analista no puede tomarla por la de este netns.
rm -f "$READY"

for tool in iptables iptables-restore ip6tables ip6tables-restore ip getent; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "falta $tool" >&2
    exit 1
  fi
done

# Direcciones de una familia (4 o 6) entre las que se le pasan.
only() {
  family=$1
  shift
  for ip in "$@"; do
    case $ip in
      *:*) [ "$family" = 6 ] && echo "$ip" ;;
      *) [ "$family" = 4 ] && echo "$ip" ;;
    esac
  done
  return 0
}

# Las subredes a las que este netns llega sin salto: la de Compose, con la puerta
# de enlace del host. Un demonio con otro `default-address-pools` puede darles un
# rango que no sea privado.
onlink() {
  ip "-$1" route show | awk '$1 ~ /\// && !/ via / { print $1 }'
}

# La cadena entera de una familia. El orden importa: primero lo que se permite.
rules() {
  family=$1
  shift
  if [ "$family" = 4 ]; then nets=$NETS4; else nets=$NETS6; fi
  echo "*filter"
  echo ":ANALISTA - [0:0]"
  for ip in $(only "$family" "$@"); do
    echo "-A ANALISTA -p tcp -d $ip --dport $PORT -j ACCEPT"
  done
  if [ "$ONLY_GATEWAY" = 1 ]; then
    echo "-A ANALISTA -j REJECT"
    echo "COMMIT"
    return 0
  fi
  # En Compose el resolver es 127.0.0.11 y va por loopback, que no entra aquí.
  # Solo cuenta si el demonio pone otro. Lo externo lo reenvía dockerd como root.
  # shellcheck disable=SC2046
  for ip in $(only "$family" $(awk '/^nameserver[ \t]/ { print $2 }' "$RESOLV")); do
    case $ip in 127.* | ::1) continue ;; esac
    echo "-A ANALISTA -p udp -d $ip --dport 53 -j ACCEPT"
    echo "-A ANALISTA -p tcp -d $ip --dport 53 -j ACCEPT"
  done
  for net in $nets $(onlink "$family"); do
    # REJECT y no DROP: a Claude le falla al momento, sin gastar un timeout.
    echo "-A ANALISTA -d $net -j REJECT"
  done
  echo "COMMIT"
}

# `--noflush` cambia la cadena de una vez y no toca nada más: ni al refrescar ni
# al reiniciar este sidecar hay un instante con Claude suelto. El texto se
# prepara antes: en una tubería, un fallo a medias se perdería.
apply() {
  text=$(rules 4 "$@")
  printf '%s\n' "$text" | iptables-restore --noflush
  if [ -e "$IF_INET6" ]; then
    text=$(rules 6 "$@")
    printf '%s\n' "$text" | ip6tables-restore --noflush
  fi
}

lock_base() {
  # Sin la pasarela todavía: primero se cierra y luego se resuelve.
  apply
  for cmd in iptables ip6tables; do
    if [ "$cmd" = ip6tables ] && [ ! -e "$IF_INET6" ]; then continue; fi
    # Solo lo de Claude entra en la cadena; lo de root sale como siempre. Al
    # reiniciar en el mismo netns el salto ya está: no se quita ni se repite.
    set -- OUTPUT ! -o lo -m owner --uid-owner "$CLAUDE_UID" -j ANALISTA
    # Por loopback se llega al DNS de Docker, que reenvía fuera: un nombre puede llevar datos.
    if [ "$ONLY_GATEWAY" = 1 ]; then
      set -- OUTPUT -m owner --uid-owner "$CLAUDE_UID" -j ANALISTA
    fi
    "$cmd" -C "$@" 2>/dev/null || "$cmd" -A "$@"
  done
}

allow_gateway() {
  v4=$(getent ahostsv4 "$HOST" 2>/dev/null | awk '{ print $1 }' | sort -u)
  # Con la pasarela a medio arrancar puede contestar solo una familia. Sin la v4 no
  # se da por resuelta: Claude se quedaría sin ella hasta el siguiente refresco.
  if [ -z "$v4" ]; then
    echo "no se resolvio $HOST" >&2
    return 1
  fi
  v6=$(getent ahostsv6 "$HOST" 2>/dev/null | awk '{ print $1 }' | sort -u)
  # shellcheck disable=SC2086
  apply $v4 $v6
}

netns_alive() {
  # Si el analista se reinicia, su netns nuevo no tiene estas reglas y este
  # proceso se queda en el viejo, ya sin interfaces. Salir deja que
  # `restart` lo vuelva a unir al netns vivo.
  awk 'NR > 2 { sub(":", "", $1); if ($1 != "lo") n++ } END { exit n == 0 }' "$NETDEV"
}

lock_base
# Sin la pasarela no hay marca: Claude no podría medir nada.
until allow_gateway; do
  if ! netns_alive; then
    echo "el netns del analista ya no existe" >&2
    exit 1
  fi
  sleep 5
done
# La marca nombra este netns. El analista solo lanza a Claude si es también el suyo.
readlink /proc/self/ns/net > "$READY"
chmod 644 "$READY"

while true; do
  sleep "$INTERVAL"
  if ! netns_alive; then
    echo "el netns del analista ya no existe" >&2
    rm -f "$READY"
    exit 1
  fi
  allow_gateway || echo "no se pudo refrescar $HOST" >&2
done
