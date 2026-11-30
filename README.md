# ATM Milano Real-time Proxy

Proxy Python che usa `curl_cffi` con Chrome TLS impersonation per bypassare la protezione Akamai dell'API GiroMilano.

## Struttura

```
proxy/
├── proxy.py           # FastAPI app
├── requirements.txt   # Dipendenze Python
├── Dockerfile         # Multi-stage build
├── docker-compose.yml # Per deploy facile
└── README.md          # Questo file
```

## Deploy su VPS con Docker

### 1. Copia i file sul VPS

```bash
# Sul tuo PC locale
scp -r proxy/ utente@tuo-vps-ip:/home/utente/atm-proxy/

# Oppure clona il repo direttamente sul VPS
git clone <your-repo> /home/utente/atm-proxy
cd /home/utente/atm-proxy/proxy
```

### 2. Build e avvia

```bash
cd /home/utente/atm-proxy/proxy
docker compose up -d --build
```

### 3. Verifica

```bash
# Health check
curl http://localhost:8000/health

# Test endpoint (sostituisci 12892 con una fermata reale)
curl "http://localhost:8000/arrivi/12892"
```

Dovresti vedere JSON con `ok: true`, array `lines` con `wait` (es. "3 min"), e `bookletUrl`.

### 4. Esporre su porta 80/443 (opzionale, consigliato)

**Opzione A: Nginx reverse proxy (consigliato)**

```nginx
# /etc/nginx/sites-available/atm-proxy
server {
    listen 80;
    server_name atm-proxy.tuodominio.com;

    location / {
        proxy_pass http://localhost:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/atm-proxy /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

**Opzione B: Caddy (HTTPS automatico)**

```bash
# Installa Caddy
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt install caddy

# Caddyfile
echo "atm-proxy.tuodominio.com {
    reverse_proxy localhost:8000
}" | sudo tee /etc/caddy/Caddyfile

sudo systemctl reload caddy
```

### 5. Aggiorna l'app Figma Make

In `src/app/(frontend)/arrivi/[id]/route.ts`:

```typescript
const PROXY_URL = 'https://atm-proxy.tuodominio.com';  // o http://IP-VPS:8000

export async function GET(_req: Request, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params
  // ...
  const res = await fetch(`${PROXY_URL}/arrivi/${id}`, {
    cache: 'no-store',
    // niente headers speciali servono
  })
  // ...
}
```

## Comandi utili

```bash
# Logs
docker compose logs -f atm-proxy

# Restart
docker compose restart atm-proxy

# Update (pull nuove versioni)
docker compose pull && docker compose up -d --build

# Stop
docker compose down
```

## Perché funziona

| Componente | Ruolo |
|------------|-------|
| `curl_cffi` + `impersonate="chrome"` | Imita TLS fingerprint esatto di Chrome, bypassa Akamai |
| Endpoint `/tpl/stops/{id}/linesummary` | Quello usato da `aspettami-bot` e `atm-milano`, restituisce `WaitMessage` |
| VPS con IP residenziale/non-datacenter | Non in blacklist ATM |

## Note

- Il VPS deve avere **IP non bloccato** da ATM (IP residenziali, VPS italiani, o cloud non in blacklist funziona)
- Se vedi `blocked` nel JSON, l'IP del VPS è in blacklist → cambia provider/regione
- Il container gira come utente non-root (uid 1000) per sicurezza