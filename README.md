# Print shop stack (local first)

Printsbee fork (inventory, Prints tab), bridge (Bambu cloud -> Printsbee) and Telegram bot in one container. Runs in Docker on this Mac now;
the same files move to a Pi / old PC in the final phase.

## Run locally
1. Install Docker Desktop (or OrbStack) on the Mac.
2. `cp .env.example .env` and set TZ and your A1 serial.
3. `docker compose up -d --build`  -> Printsbee at http://localhost:7912
4. Add your spools in Printsbee. Set a spool's **location** to `A1` = "loaded in the printer".
   (Drag it between locations on the Printsbee dashboard, or scan its QR label.)
5. Bambu login: copy the `token` cookie from the browser (DevTools) and run `pbpaste > data/bridge/bambu_token`.
6. Check real data: `docker compose exec -w /app/bridge -e STATE_DIR=/data/bridge shop /usr/local/bin/python3 probe.py`
   Compare field names/status codes with `bridge/bambu_cloud.py` and `FINISHED` in `bridge.py`.
7. Watch logs with `docker compose logs -f shop` (each line starts with `printsbee`, `bridge` or `bot`). Leave `DRY_RUN=true` for a few prints,
   then set it to `false` and `docker compose up -d`.

## Telegram alerts (optional)
Create a bot with @BotFather, then `mkdir -p data/bot && pbpaste > data/bot/telegram_token`. Add it to your group, start the stack, send `/help`, and copy the chat id from `docker compose logs shop` into `TELEGRAM_CHAT_ID` in `.env`. Run `docker compose up -d` again.

## Ideas
Paste any product or video link on the Ideas tab or dashboard, or just send it in the Telegram group (bot privacy mode off). Add time and weight if the site hides them: `<link> Cable holder 2h 40g`. Send a screenshot (of a reel, a shop, anything) and the bot asks whether to save it, its name and the file link. For sites the bot cannot read, set up the Save to shop button on the Ideas tab. For a niche search send `/scout desk organisers` or `@yourbot desk organisers`. A scout adds popular ideas daily (`/scout` runs it now, `/scout desk organisers` searches a niche); keys go in `data/bot/youtube_key` and `instagram_token`.

On the Ideas tab, **Edit** changes the name, notes, weight and print time. **Delete** removes one card; **Delete all** removes what the current filter shows.

## Orders
Record customer orders and sales on the Orders tab. `/due` in Telegram lists open orders.

## Deploy later (Pi / old PC)
Copy this folder (including `data/`), install Docker, `docker compose up -d`. Nothing else changes.

## Known gaps
- Bambu cloud API is unofficial; endpoint and fields need confirming with `probe.py`.
- Failed prints are logged as `needs_review` (the cloud gives full sliced weight, not real use).
- The scout needs API keys for YouTube and Instagram; Sites that refuse the bot are saved by link; type the time and weight after it.

Catalog files live in `printsbeedb/`.

## Phone access
Same Wi-Fi as the Mac: open `http://<Mac LAN IP>:7912` (find it with `ipconfig getifaddr en0`). Compose publishes 7912 on all interfaces. Reserve the Mac's IP in the router so the address stays put. If the phone cannot connect, allow incoming connections for Docker in the macOS firewall. Plain HTTP: camera QR scan, NFC and "install app" only work on HTTPS or localhost. LAN only, no login.
