# couples-imessage-wrapped 💌

**Spotify Wrapped, but for your texts with one person.**

Run one command, type in someone's phone number, and it turns your last year of
iMessages with them into a beautiful, full-screen, auto-playing story — total
messages, "I love you" count, your busiest day, longest one-sided rambles, top
emojis, the phrases only you two say, a heart-shaped word cloud, and more.

It was originally built as a one-year-anniversary gift. Now it's a tool anyone
on a Mac can run.

> **Your data never leaves your computer.** Everything is read locally from your
> Mac's Messages database and aggregated into a single `web/data.js` file (which
> is gitignored). No servers, no uploads, no tracking.

---

## Requirements

- A **Mac** (this reads the local Messages/iMessage database).
- **Python 3** (already on macOS, or `brew install python`).
- **Full Disk Access** for your terminal — see below.

## Quick start

```bash
git clone https://github.com/<you>/couples-imessage-wrapped.git
cd couples-imessage-wrapped
python3 wrapped.py
```

You'll be asked for:
- the **phone number** of the person (e.g. `+15551234567`),
- **your name** and **their name** (shown in the slideshow).

It reads your messages, writes `web/data.js`, and opens the slideshow in your
browser. That's it.

Prefer flags / no browser?

```bash
python3 wrapped.py --phone "+15551234567" --me "Mary" --her "Joe" --days 365 --no-serve
```

| Flag | Default | What it does |
|------|---------|--------------|
| `--phone` | _(prompted)_ | Their phone number (any format) |
| `--me` / `--her` | `You` / `Them` | Names shown on the slides |
| `--days` | `365` | How far back to include |
| `--db` | `~/Library/Messages/chat.db` | Path to a Messages database |
| `--no-serve` | off | Just write `data.js`, don't open the browser |
| `--port` | `8000` | Local preview server port |

## ⚠️ Full Disk Access (one-time macOS setup)

macOS protects the Messages database. If the script says it can't read it:

1. **System Settings → Privacy & Security → Full Disk Access**
2. Toggle **on** your terminal app (Terminal, iTerm2, VS Code, etc.)
3. **Quit and reopen** the terminal, then run `python3 wrapped.py` again.

## Viewing & sharing

- The script starts a local server and opens the slideshow automatically.
- **Tap / click** the right two-thirds of the screen for next, left third for
  back. Arrow keys work too. It auto-advances on its own.
- Want to share it as a gift? Deploy the `web/` folder to any static host
  (Netlify, Vercel, GitHub Pages). For example with Netlify:
  ```bash
  npx netlify-cli deploy --dir web --prod
  ```
  **Heads up:** deploying publishes your real `data.js`, so the URL is public —
  send it only to the person it's for, or add your own password protection.

## What it measures

Total messages (per person), "I love you" count, message volume by hour of day,
your single busiest day, the longest streak one of you texted without a reply,
average reply time (ignoring rapid-fire back-and-forth), average characters per
text, a laugh count (`haha`/`lol`/`lmao`/😭😭😭/💀💀💀), photos & videos sent +
their total size, top 5 emojis, top phrases, and a 120-word heart word cloud.

Tapback reactions (Loved/Liked/Laughed/etc.) are excluded so the numbers reflect
messages you actually typed.

## How it works

- `wrapped.py` opens `chat.db` **read-only**, finds the handle(s) for the phone
  number, filters to the last `--days`, and computes everything in one pass.
- It writes `web/data.js` as `const STATS = { … }`.
- `web/index.html` is a single self-contained file (no frameworks) that renders
  the story from `STATS`. On a fresh clone, before you run the script, it shows
  **fictional sample data** (Mary & Joe) so you can see what it looks like.

## Privacy

- Reads are **local and read-only**; messages are never uploaded.
- `web/data.js`, `stats.json`, and any `*.db` are **gitignored** so you can't
  accidentally commit your conversations.
- The only personal thing in a generated `data.js` is aggregate stats + the two
  names you typed — nothing is published unless *you* choose to deploy it.

## License

MIT — do whatever you like. Made with ❤.
