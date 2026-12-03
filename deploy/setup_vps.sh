#!/usr/bin/env bash
# Bravo Sauna botini Ubuntu/Debian VPS ga o'rnatadi va 24/7 ishlatadi.
#   - Python muhit + kutubxonalar
#   - Caddy: avtomatik bepul HTTPS (Let's Encrypt). Domen bo'lmasa IP dan sslip.io domen yasaladi.
#   - systemd xizmati: server qayta yoqilsa ham, bot yiqilsa ham o'zi qayta ishga tushadi.
#
# Ishlatish (serverda, root sifatida):
#   bash /opt/bravo/deploy/setup_vps.sh                # domen avtomatik: 1-2-3-4.sslip.io
#   DOMAIN=bron.bravosauna.uz bash /opt/bravo/deploy/setup_vps.sh   # o'z domeningiz bo'lsa
set -euo pipefail

APP=/opt/bravo
DATA=/var/lib/bravo
[ -f "$APP/bot.py" ] || { echo "Bot fayllari $APP da topilmadi"; exit 1; }

echo "== 1/5 Paketlar"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-venv python3-pip curl gnupg debian-keyring debian-archive-keyring apt-transport-https

echo "== 2/5 Caddy (HTTPS)"
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -y && apt-get install -y caddy
fi

IP=$(curl -4 -s https://api.ipify.org)
DOMAIN="${DOMAIN:-$(echo "$IP" | tr . -).sslip.io}"
echo "   Domen: $DOMAIN"
cat > /etc/caddy/Caddyfile <<EOF
$DOMAIN {
    encode gzip
    reverse_proxy 127.0.0.1:8080
}
EOF
systemctl enable caddy
systemctl restart caddy

echo "== 3/5 Python muhit"
id -u bravo >/dev/null 2>&1 || useradd --system --home "$DATA" --shell /usr/sbin/nologin bravo
mkdir -p "$DATA"
# Agar eski bazani birga yuborgan bo'lsangiz — ko'chiramiz (faqat birinchi marta)
[ -f "$APP/bookings.db" ] && [ ! -f "$DATA/bookings.db" ] && cp "$APP/bookings.db" "$DATA/bookings.db"
chown -R bravo:bravo "$DATA"
python3 -m venv "$APP/venv"
"$APP/venv/bin/pip" install -q --upgrade pip
"$APP/venv/bin/pip" install -q -r "$APP/requirements.txt"

echo "== 4/5 systemd xizmati"
cat > /etc/systemd/system/bravo-bot.service <<EOF
[Unit]
Description=Bravo Sauna Telegram bot
After=network-online.target
Wants=network-online.target

[Service]
User=bravo
WorkingDirectory=$APP
Environment=PYTHONUNBUFFERED=1
Environment=PYTHONIOENCODING=utf-8
Environment=WEBAPP_URL=https://$DOMAIN
Environment=WEB_HOST=127.0.0.1
Environment=PORT=8080
Environment=DATA_DIR=$DATA
ExecStart=$APP/venv/bin/python $APP/bot.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable bravo-bot
systemctl restart bravo-bot

echo "== 5/5 Tekshiruv"
sleep 6
systemctl --no-pager --lines=8 status bravo-bot || true
echo
echo "Tayyor! Bron sahifasi: https://$DOMAIN"
echo "Loglarni ko'rish:   journalctl -u bravo-bot -f"
echo "Qayta ishga tushirish: systemctl restart bravo-bot"
