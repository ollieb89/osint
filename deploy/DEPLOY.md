# Production Deployment — `https://osint.pivotcrew.io`

This guide runs **OSINT Command Center v4.5** on a Docker + Traefik VPS behind an `oauth2-proxy` Google login wall (`https://osint.pivotcrew.io`).

> **OPSEC reminder:** Never commit `.env`, `.env.prod`, `deploy/allowed-emails.txt`, or real server IPs to Git.

## 1. Create a Personal Google OAuth Web Client (Free, No Pivotcrew Billing)

Under your personal Google account (separate from any Pivotcrew GCP billing/projects):

1. Open Google Cloud Console → create or select a personal project.
2. Go to **APIs & Services → OAuth consent screen**:
   - User Type: **External** (Publishing status: **Testing** — free, no verification needed).
   - Add your personal email (`you@gmail.com`) under **Test users**.
3. Go to **APIs & Services → Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Web application**
   - Name: `OSINT Command Center`
   - Authorized JavaScript origins: `https://osint.pivotcrew.io`
   - Authorized redirect URI: `https://osint.pivotcrew.io/oauth2/callback`
4. Copy the generated **Client ID** and **Client Secret**.

## 2. DNS Record

Point `osint.pivotcrew.io` (`A` record, TTL `300`) to `<VPS_IP>`, and confirm propagation before starting Traefik TLS issuance:

```bash
dig +short A osint.pivotcrew.io @1.1.1.1
```

## 3. Configure Secrets & Allowlist on the VPS

In `/docker/osint`:

```bash
cp .env.prod.example .env.prod
chmod 600 .env.prod

cp deploy/allowed-emails.txt.example deploy/allowed-emails.txt
chmod 644 deploy/allowed-emails.txt   # readable by oauth2-proxy (non-root UID 65532)
```

Fill in `.env.prod` (`POSTGRES_PASSWORD`, `OAUTH2_PROXY_CLIENT_ID`, `OAUTH2_PROXY_CLIENT_SECRET`, and a generated `OAUTH2_PROXY_COOKIE_SECRET`) and put your allowed Gmail address in `deploy/allowed-emails.txt`.

## 4. Validate & Start

```bash
cd /docker/osint
docker compose -f docker-compose.prod.yml --env-file .env.prod config -q
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
```

## 5. Verify Login Wall

```bash
# Anonymous / must redirect or block (never return dashboard HTML)
curl -sI https://osint.pivotcrew.io/

# Anonymous /api/* must return 401
curl -s -o /dev/null -w "%{http_code}\n" https://osint.pivotcrew.io/api/events
```

Open `https://osint.pivotcrew.io` in a browser:
- Logging in with the allowlisted personal Gmail loads the v4.5 dashboard.
- Logging in with any other Google account returns `403 Forbidden`.

## 6. Optional: Automatic Read-Only Google Drive Folder Sync

To index every Google Doc, PDF, Sheet, Slide, DOCX, Markdown, and TXT file from a Drive folder (plus subfolders as categories) into PostgreSQL with full-text search:

1. In your personal Google Cloud project, enable **Google Drive API**.
2. Go to **IAM & Admin → Service Accounts → Create Service Account** (e.g. `osint-drive-reader`), then **Keys → Add Key → Create new key (JSON)**.
3. In Google Drive, share **only** your OSINT folder as **Viewer** with the Service Account's `...@...iam.gserviceaccount.com` email.
4. On the VPS:
   ```bash
   mkdir -p /docker/osint/secrets && chmod 700 /docker/osint/secrets
   # Upload the downloaded JSON key to /docker/osint/secrets/drive-sa.json
   chmod 600 /docker/osint/secrets/drive-sa.json
   # Set GDRIVE_FOLDER_ID=<folder_id> and GDRIVE_SERVICE_ACCOUNT_FILE=/run/secrets/drive-sa.json in /docker/osint/.env.prod
   cd /docker/osint && docker compose -f docker-compose.prod.yml --env-file .env.prod up -d api
   ```

