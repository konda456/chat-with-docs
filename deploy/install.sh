#!/usr/bin/env bash
# Install or update chat-with-docs on an Ubuntu server (tested target: Ubuntu 24.04 on EC2).
# Run from the repo as the normal user (not root):  bash deploy/install.sh
# Safe to run again: after `git pull`, rerun it to rebuild and restart.
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
APP_USER="$(whoami)"
cd "$APP_DIR"
say() { printf '\n\033[36m==> %s\033[0m\n' "$*"; }

if [ "$APP_USER" = "root" ]; then echo "Run as your normal user (e.g. ubuntu), not root."; exit 1; fi

# 1. Swap: building Next.js and loading the embedding model need more than 2 GB RAM at peak.
if ! swapon --show | grep -q .; then
  say "Adding 2 GB swap"
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

# 2. System packages
say "Installing system packages"
sudo apt-get update -qq
sudo apt-get install -y -qq python3 python3-venv python3-pip nginx curl git >/dev/null
NODE_MAJOR="$(node -v 2>/dev/null | sed 's/^v//; s/\..*//' || echo 0)"
if [ "${NODE_MAJOR:-0}" -lt 20 ]; then
  say "Installing Node.js 22"
  curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - >/dev/null
  sudo apt-get install -y -qq nodejs >/dev/null
fi

# 3. App setup: .env (with a generated secret), Python venv + deps, migrations, frontend deps
say "Running app setup"
npm run setup

set_env() {  # set_env KEY VALUE  -> replace or append in .env
  if grep -q "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else echo "$1=$2" >> .env; fi
}
get_env() { grep "^$1=" .env | head -1 | cut -d= -f2-; }

set_env DJANGO_DEBUG false
if [ -z "$(get_env APP_URL)" ]; then
  TOKEN="$(curl -s -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' || true)"
  IP="$(curl -s -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4 || true)"
  if [ -z "$IP" ]; then read -rp "Public IP or domain of this server: " IP; fi
  set_env APP_URL "http://$IP"
fi
if [ -z "$(get_env GROQ_API_KEY)" ]; then
  read -rsp "Paste your Groq API key (input hidden): " KEY; echo
  set_env GROQ_API_KEY "$KEY"
fi
chmod 600 .env

say "Checking config"
(cd backend && .venv/bin/python manage.py check_env)

# 4. Production server + embedding model download (so the first upload is not slow)
say "Installing gunicorn and downloading the embedding model"
backend/.venv/bin/pip install -q --disable-pip-version-check gunicorn
(cd backend && DJANGO_SETTINGS_MODULE=config.settings .venv/bin/python -c \
  "import django; django.setup(); from rag.embeddings import get_embedder; get_embedder()")

# 5. Frontend build
say "Building the frontend"
(cd frontend && npm run build)

# 6. systemd services
say "Installing services"
NPM_BIN="$(command -v npm)"
sudo tee /etc/systemd/system/cwd-api.service >/dev/null <<EOF
[Unit]
Description=chat-with-docs API (Django + gunicorn)
After=network.target

[Service]
User=$APP_USER
WorkingDirectory=$APP_DIR/backend
ExecStart=$APP_DIR/backend/.venv/bin/gunicorn -c $APP_DIR/deploy/gunicorn.conf.py config.wsgi
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo tee /etc/systemd/system/cwd-web.service >/dev/null <<EOF
[Unit]
Description=chat-with-docs web (Next.js)
After=network.target cwd-api.service

[Service]
User=$APP_USER
WorkingDirectory=$APP_DIR/frontend
Environment=NODE_ENV=production
ExecStart=$NPM_BIN run start -- -H 127.0.0.1
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

# 7. nginx on port 80 -> Next.js (which proxies /api to Django).
# Written once only, so a rerun never undoes HTTPS changes made by certbot.
NGINX_SITE=/etc/nginx/sites-available/chat-with-docs
if [ ! -f "$NGINX_SITE" ]; then
say "Configuring nginx"
sudo tee "$NGINX_SITE" >/dev/null <<'EOF'
server {
    listen 80 default_server;
    listen [::]:80 default_server;
    server_name _;
    client_max_body_size 30m;

    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 150s;
    }
}
EOF
fi
sudo ln -sf "$NGINX_SITE" /etc/nginx/sites-enabled/chat-with-docs
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t -q

sudo systemctl daemon-reload
sudo systemctl enable -q cwd-api cwd-web nginx
sudo systemctl restart cwd-api cwd-web nginx

say "Waiting for the app to start"
for _ in $(seq 1 30); do
  if curl -fs -o /dev/null http://127.0.0.1/login; then
    say "Done. Open $(get_env APP_URL)"
    exit 0
  fi
  sleep 2
done
echo "The app did not answer yet. Check logs: journalctl -u cwd-api -u cwd-web -n 50"
exit 1
