# Deploying Wishlist

## Self-hosting

One command, no clone (Compose 2.34+):

```bash
docker compose -f oci://ghcr.io/armanckeser/wishlist-stack:latest up -d
```

Then open `http://<server>:8080` and sign up; the first account is yours. Migrations, the session key and
the Web Push keys are set up on first start (`backend/app/boot.py`), so nothing runs by hand.

Other ways in:

- **One container:** `docker run -d -p 8080:8080 -v wishlist-data:/data ghcr.io/armanckeser/wishlist:aio`
  (Postgres and Wishlist together; back up the `/data` volume).
- **App stores:** Cosmos, Umbrel, CasaOS/ZimaOS, Runtipi, Unraid and Portainer, through
  [selfhost-apps](https://github.com/armanckeser/selfhost-apps).
- **A checkout:** `docker compose -f docker-compose.selfhost.yml up -d`.

Settings, all optional, as environment variables next to the stack (a `.env` file in the directory you run
`docker compose` from):

| Variable | Default | |
| --- | --- | --- |
| `PORT` | `8080` | The host port. |
| `DB_PASSWORD` | `wishlist` | Set before the first start; Postgres is never published. |
| `FRONTEND_HOST` | `http://localhost:8080` | The address you open Wishlist at; email links point there. |
| `FIRST_SUPERUSER`, `FIRST_SUPERUSER_PASSWORD` | | An admin account created on first start. |
| `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAILS_FROM_EMAIL` | | Email for password resets. |
| `SEVENTEENTRACK_SECURITY_KEY` | | Package tracking through 17track. |
| `FLARESOLVERR_URL` | | A FlareSolverr-compatible browser for stores with a JavaScript challenge. |

Put it behind HTTPS for push notifications and for installing it to a phone's home screen.

## Security

- **Ports:** Wishlist publishes one port (`PORT`, default 8080). Postgres stays on the stack's internal network.
- **Sign-up is open.** Anyone who can reach the address can create an account; friends need one to see a list you share. If the app faces the internet, put Wishlist behind your reverse proxy's auth, a VPN such as Tailscale, or an IP allowlist, and set `FIRST_SUPERUSER` so the admin account exists before anyone else signs up.
- **The server fetches the links you paste.** Wishlist downloads each product page to read the name, photo and price, and checks saved items again every day. The fetcher does not block private addresses, so any account can make the server request a page on your LAN. Another reason to keep sign-up limited to people you trust.
- **Other outside requests:** when a store blocks the direct fetch, the server asks Google's cache for the page, which sends Google the product link. Browsers load the app's fonts from Google Fonts.
- **Outside services, only if you set them:** FlareSolverr (`FLARESOLVERR_URL`) loads pages for stores with a JavaScript challenge; 17track (`SEVENTEENTRACK_SECURITY_KEY`) gets the tracking numbers you add; Sentry (`SENTRY_DSN`) gets error reports. None is on by default.
- **Secrets:** the session key and Web Push keys are generated on first start and stored in the database (`instance_secret` table). Set `SECRET_KEY` and the VAPID variables yourself to keep them out of the database. Change `DB_PASSWORD` before the first start.
- **Sessions** last 8 days. Use HTTPS: push notifications and installing to a phone need HTTPS, and logins should never cross the network in plain text.
- **Your data** is in the Postgres volume (the `/data` volume for the one-container image). Back up the database with `pg_dump`, as in [The Pi](#the-pi) below.

Report a vulnerability: [SECURITY.md](SECURITY.md).

## Releases

Publish a GitHub release vX.Y.Z → `.github/workflows/release.yml` builds the amd64 + arm64 image
(`ghcr.io/armanckeser/wishlist:X.Y.Z`, plus `:X.Y.Z-aio`) and publishes `docker-compose.selfhost.yml` as the
OCI artifact `wishlist-stack`. Store packages pick the new version up from the release.

## The Pi

The Pi runs that same artifact plus `deploy/override.yml`: the container names Cosmos routes to
(`wishlist-app`, `wishlist-db`), its labels, the network the FlareSolverr container is on, the existing
volume `wishlist-db-data`, and the keys it had before the app generated its own. `~/wishlist` on the Pi
holds only `override.yml` and `.env` (template: `deploy/.env.example`).

```bash
scp deploy/override.yml <pi>:wishlist/override.yml     # only when it changed
ssh <pi> "cd ~/wishlist && \
  docker compose -f oci://ghcr.io/armanckeser/wishlist-stack:X.Y.Z -f override.yml up -d -y"
```

`cd ~/wishlist` matters (Compose reads `.env` from the current directory), `-y` is required over ssh, and
dropping `-f override.yml` starts the stack on a new, empty volume. Roll back by naming an older artifact
tag. Cosmos routes the Wishlist hostname to `http://wishlist-app:8080`.

Back up before a release with migrations:

```bash
ssh <pi> "docker exec wishlist-db pg_dump -U wishlist -d wishlist | gzip > ~/wishlist-backups/wishlist-\$(date +%Y%m%d-%H%M%S).sql.gz"
```
