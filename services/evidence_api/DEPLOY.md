# Deploying the evidence API

The service performs no code execution, writes nothing at runtime and needs no
git or build toolchain, so it deploys as a single read-only container.

## Local / LAN (running now)

```bash
docker build -f services/evidence_api/Dockerfile -t evidence-api:local .
docker run -d --name evidence-api --restart unless-stopped --read-only \
  --memory 512m --cpus 1.0 -p 8092:8080 evidence-api:local
curl -s http://127.0.0.1:8092/health
```

Reachable on the LAN at `http://<host-ip>:8092`. `--restart unless-stopped`
survives reboots; `--read-only`, the unprivileged uid and the memory/CPU caps
mean a request cannot leave anything behind or take the host with it.

## Public URL — three routes, none of them automatic

The host sits behind NAT: its address is private and the visible IP belongs to
the router. Something has to bridge that, and each option needs one human step
that cannot be scripted away:

1. **Tunnel (fastest, no router access).** `ngrok` is installed but
   unauthenticated. Create a free account, then:
   ```bash
   ngrok config add-authtoken <token>
   ngrok http 8092
   ```
   Gives a public HTTPS URL immediately. The free tier's URL changes on restart,
   so it is right for a demo and wrong for anything anyone bookmarks.

2. **Cloudflare Tunnel (stable hostname, still free).** Needs a Cloudflare
   account and a domain; `cloudflared tunnel run` then binds a permanent name to
   `localhost:8092` without opening a port on the router.

3. **Port forward (no third party).** Forward an external port to
   `192.168.0.103:8092` on the router and put a reverse proxy with TLS in front.
   This exposes a home machine directly — acceptable only with the rate limits
   and TLS termination that the container itself does not provide.

## What the service still does not do

No accounts, no persistence, no queue. Every request is answered synchronously
from the request body alone; nothing is stored between calls. That is a
deliberate v1 boundary, not an oversight — see `GET /limits`, which states the
same thing to callers.
