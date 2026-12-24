<div align="center">

# PrintsBee

**Runs a small 3D-print shop: stock, prints, costs, ideas and orders in one place.**

[What it does](#what-it-does) · [How it works](#how-it-works) · [Quick start](#quick-start) · [60-second tour](.github/assets/tour.mp4)

<img src=".github/assets/demo.webp" alt="PrintsBee with sample data: a finished 76.8 g print is deducted from the loaded spool, an idea is costed, and a delivered order becomes a sale" width="880">

<sub>Recorded with sample data.</sub>

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/stack-dark.svg">
  <img src=".github/assets/stack-light.svg" alt="Built with Python, FastAPI, Svelte, TypeScript, SQLite, Docker, Telegram and Bambu Lab" width="700">
</picture>

</div>

PrintsBee is built for a home business with one Bambu Lab A1. When a print finishes, it takes the grams off the spool in the printer, works out what is about to run out, and tells you on Telegram. It also costs new product ideas and keeps the order book.

## What it does

| | |
|---|---|
| **Deducts filament by itself** | Reads the printer's history from Bambu's cloud and takes each finished print off the loaded spool. |
| **Knows when to reorder** | Forecasts how many days each colour will last from the last 30 days of printing, and warns before it runs out. |
| **Costs a product** | Filament, electricity, failed prints and packaging go into a cost per piece and a suggested price. It also says whether the loaded spool is enough. |
| **Collects ideas** | Paste a link, send a screenshot on Telegram, or let the daily scout find popular products on YouTube. |
| **Keeps the order book** | Open orders, due dates, sales, profit and what is unpaid. |
| **Tracks plans** | Whatever you are working on, from idea to finished product: To do, Doing and Done, with a checklist, notes and a due date. |
| **Labels spools** | Design and print QR labels, then scan one to open its spool. |

## How it works

```mermaid
flowchart LR
  A1[Bambu Lab A1] --> cloud[Bambu cloud]
  cloud -->|print history| bridge[Bridge]
  bridge -->|grams used| app[Inventory app and API]
  app --> ui[Web dashboard]
  app -->|stock| bot[Telegram bot]
  bridge -->|prints| bot
  bot -->|ideas and orders| ui
  bot <--> tg[Telegram group]
```

One Docker container runs three services. If the bridge or the bot crashes, only that service restarts.

| Folder | What it is |
|---|---|
| `bridge/` | Polls the print history, decides what to deduct, and serves the Prints page |
| `bot/` | Telegram alerts and commands, stock forecast, costing, ideas, orders, plans and the scout |
| `printsbee/` | Inventory API (FastAPI, SQLite) and web app (SvelteKit) |
| `printsbeedb/` | The filament catalog: 10,000+ filaments, editable |

**It never guesses with your stock.** A print is left for you to review, not deducted, when:

- it failed or was cancelled, because the cloud reports the full sliced weight and not what was used;
- there isn't exactly one spool marked as loaded;
- the material printed doesn't match the loaded spool.

Prints from before the first run are never deducted, and `DRY_RUN=true` is the default: it shows what would be deducted without changing anything.

## Quick start

You need Docker Desktop or OrbStack.

```bash
git clone https://github.com/Sanyam0205/PrintsBee.git
cd PrintsBee
cp .env.example .env          # set TZ and your printer's serial number
docker compose up -d --build  # http://localhost:7912
```

1. Add your spools, and set the **location** of the one in the printer to `A1`.
2. Connect Bambu: copy the `token` cookie from your signed-in browser, then run `mkdir -p data/bridge && pbpaste > data/bridge/bambu_token`.
3. Watch it with `docker compose logs -f shop`. Leave `DRY_RUN=true` for a few prints. When the numbers look right, set it to `false` and run `docker compose up -d`.

If prints don't show up, compare Bambu's field names with `bridge/bambu_cloud.py`:

```bash
docker compose exec -w /app/bridge -e STATE_DIR=/data/bridge shop /usr/local/bin/python3 probe.py
```

### Telegram (optional)

1. Create a bot with @BotFather, then run `mkdir -p data/bot && pbpaste > data/bot/telegram_token`.
2. Add it to your group, start the stack and send `/help`.
3. Copy the chat id from `docker compose logs shop` into `TELEGRAM_CHAT_ID` in `.env`, and run `docker compose up -d` again.

| Command | What it shows |
|---|---|
| `/stock`, `/low` | All filament, or only what is running low |
| `/prints` | Recent prints |
| `/orders`, `/due` | Filament on the way; open customer orders |
| `/shortlist` | Ideas you picked |
| `/scout desk organisers` | Popular products in a niche |

### Saving ideas

- Paste a product or video link on the Ideas tab, or send it to the group (turn the bot's privacy mode off). If the site hides the time and weight, add them: `<link> Cable holder 2h 40g`.
- Send a screenshot, and the bot asks whether to save it, its name and the file link.
- For sites the bot cannot read, set up the **Save to shop** button on the Ideas tab.
- The scout needs a YouTube key in `data/bot/youtube_key`. Instagram is optional: `data/bot/instagram_token` plus `IG_USER_ID`.

### On your phone

On the same Wi-Fi, open `http://<computer's IP>:7912`. There is no login, so keep it on your home network. Scanning QR codes with the camera needs HTTPS or localhost.

### Moving it

Copy the folder, including `data/`, to a Raspberry Pi or an old PC, install Docker and run `docker compose up -d`.

## Limits

- Bambu's cloud API is unofficial and may change.
- It supports one printer with one loaded spool.
- Version 0.1.0. Automatic deduction is still being checked against real prints, so it ships in dry-run mode.

## Credits and licence

The inventory app in `printsbee/` started as a fork of an open-source spool manager and is under the MIT licence in [`printsbee/LICENSE`](printsbee/LICENSE). The bridge, Telegram bot, forecast, costing, ideas and orders were added for this project.
