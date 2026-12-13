#!/bin/bash
# Publica (o actualiza) NeuroLife en neurolife.serenaesteve.com. Se puede lanzar las veces que haga falta:
# no toca los datos (/srv/neurolife/datos) y, al reiniciar, el mundo se reanuda desde donde estaba.
#   sudo bash despliegue/desplegar.sh
set -euo pipefail

DOMINIO=neurolife.serenaesteve.com
IP_SERVIDOR=82.165.244.40
PUERTO=8109
ORIGEN=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
DIR=$ORIGEN/despliegue

# 0. Usuario y carpetas
id neurolife >/dev/null 2>&1 || useradd --system --home /srv/neurolife --shell /usr/sbin/nologin neurolife
install -d -o root -g neurolife -m 750 /srv/neurolife
install -d -o neurolife -g neurolife -m 700 /srv/neurolife/datos /srv/neurolife/datos/estados

# 1. Variables de entorno (solo la primera vez: la clave de sesión no cambia entre despliegues)
ENV=/srv/neurolife/datos/neurolife.env
if [ ! -f "$ENV" ]; then
  umask 077
  cat > "$ENV" <<FIN
NEUROLIFE_HOST=127.0.0.1
NEUROLIFE_PUERTO=$PUERTO
NEUROLIFE_CLAVE_SECRETA=$(python3 -c "import secrets; print(secrets.token_hex(32))")
NEUROLIFE_REQUIERE_CUENTA=1
NEUROLIFE_HTTPS=1
NEUROLIFE_PROXY=1
NEUROLIFE_BD=sbd
NEUROLIFE_SBD_RUTA=/srv/neurolife/datos/neurolife.base
NEUROLIFE_ESTADOS=/srv/neurolife/datos/estados
NEUROLIFE_REANUDAR=1
NEUROLIFE_PAUSA_SIN_PUBLICO=60
NEUROLIFE_PROCESOS=2
FIN
  chown neurolife:neurolife "$ENV"
  chmod 600 "$ENV"
fi

# 2. El código: de root y solo lectura para el servicio
install -d -o root -g neurolife -m 750 /srv/neurolife/app
rsync -a --delete --chown=root:neurolife --chmod=D750,F640 --exclude __pycache__ --exclude resultados \
  "$ORIGEN/app.py" "$ORIGEN/config.py" "$ORIGEN/requirements.txt" "$ORIGEN/api" "$ORIGEN/database" \
  "$ORIGEN/engine" "$ORIGEN/neuroscience" "$ORIGEN/services" "$ORIGEN/experiments" "$ORIGEN/sbd" \
  "$ORIGEN/static" "$ORIGEN/templates" /srv/neurolife/app/

# 3. Entorno de Python
if [ ! -x /srv/neurolife/venv/bin/python ]; then
  python3 -m venv /srv/neurolife/venv
fi
/srv/neurolife/venv/bin/pip install -q --disable-pip-version-check -r /srv/neurolife/app/requirements.txt
chown -R root:neurolife /srv/neurolife/venv
chmod -R g+rX,o-rwx /srv/neurolife/venv

# 4. El servicio (al parar guarda el estado; al arrancar lo reanuda)
install -m 644 "$DIR/neurolife.service" /etc/systemd/system/neurolife.service
systemctl daemon-reload
systemctl enable neurolife.service >/dev/null 2>&1
systemctl restart neurolife.service
for i in $(seq 1 40); do curl -sf -m 2 "http://127.0.0.1:$PUERTO/salud" >/dev/null && break; sleep 0.5; done
systemctl is-active neurolife.service
echo "Servicio: $(curl -s -m 5 "http://127.0.0.1:$PUERTO/salud")"

# 5. Apache en el 80 (redirección y Let's Encrypt)
install -m 644 "$DIR/neurolife.conf" /etc/apache2/sites-available/neurolife.conf
a2ensite -q neurolife.conf

IP_DOMINIO=$(dig +short A "$DOMINIO" @1.1.1.1 | tail -1)
IPV6_DOMINIO=$(dig +short AAAA "$DOMINIO" @1.1.1.1 | tail -1)
if [ "$IP_DOMINIO" != "$IP_SERVIDOR" ] || [ -n "$IPV6_DOMINIO" ]; then
  apache2ctl -t 2>&1 | tail -1 && systemctl reload apache2
  echo "FALTA EL DNS: $DOMINIO apunta a ${IP_DOMINIO:-nada}${IPV6_DOMINIO:+ y a la IPv6 $IPV6_DOMINIO}; tiene que ser un A con $IP_SERVIDOR y sin AAAA."
  exit 0
fi
apache2ctl -t 2>&1 | tail -1
systemctl reload apache2
if [ ! -e "/etc/letsencrypt/live/$DOMINIO/fullchain.pem" ]; then
  certbot certonly --webroot -w /var/www/acme -d "$DOMINIO" --non-interactive --keep-until-expiring --deploy-hook "systemctl reload apache2"
fi

# 6. HTTPS
install -m 644 "$DIR/neurolife-ssl.conf" /etc/apache2/sites-available/neurolife-ssl.conf
a2ensite -q neurolife-ssl.conf
apache2ctl -t 2>&1 | tail -1
systemctl reload apache2
sleep 1
echo "Publicado: https://$DOMINIO → $(curl -s -o /dev/null -m 10 --resolve "$DOMINIO:443:$IP_SERVIDOR" -w '%{http_code}' "https://$DOMINIO/entrar")"
