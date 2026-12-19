<div align="center">
  <h1>📺 Vartanime</h1>
  <p><em>Watch anime with Indonesian subtitles from an app — fast, lightweight, no browser.</em></p>

  <p>
    <img src="https://img.shields.io/badge/python-3.10%2B-blue?logo=python&logoColor=white" alt="Python 3.10+">
    <img src="https://img.shields.io/badge/expo-SDK%2057-black?logo=expo&logoColor=white" alt="Expo SDK 57">
    <img src="https://img.shields.io/badge/license-MIT-green" alt="License MIT">
  </p>

  <p>
    <a href="#-why-vartanime">Why?</a> •
    <a href="#-getting-started-dev">Getting Started</a> •
    <a href="#-features">Features</a> •
    <a href="#-providers">Providers</a> •
    <a href="#-project-structure">Structure</a>
  </p>
</div>

---

## ✨ Why Vartanime?

| The browser hassle | ✅ Vartanime way |
|---|---|
| Open browser, search sites, dodge ads, find episodes | Search in-app → pick episode → play |
| Download video, open player, delete files | Stream right inside the app |
| Mega/PixelDrain decryption headache | Handled automatically — just watch |
| Need build tools just to watch | **Pure Python** backend + **Expo** app (Android/iOS/web) |

---

## 🏗️ Architecture

- `app/` — the **Expo (React Native + web)** app. The only UI, for mobile and web.
- `vartanime/` — **Python backend**: provider scrapers, link resolvers, download helpers and an HTTP JSON API on `127.0.0.1:8756` (also serves the web build `app/dist`).
- On Android the backend is bundled in-process via Chaquopy (native UI <-> `http://127.0.0.1:8756`).

---

## 🚀 Getting Started (dev)

Prerequisites: **Python 3.10+**, **Node 20+**, **uv** (optional, `uv.lock` included).

```bash
git clone https://github.com/Anuvartana/Vartanime
cd Vartanime

# 1. Backend (terminal 1)
uv sync                  # or: pip install -e .
python -m vartanime      # API + web app on http://127.0.0.1:8756
```

```bash
# 2. App (terminal 2)
cd app
npm install
npx expo start           # a = Android emulator, w = web, scan QR = phone
```

- **Desktop web** — build with `npx expo export --platform web` then open `http://127.0.0.1:8756` (the backend serves `app/dist`).
- **Physical device / Expo Go** — `EXPO_PUBLIC_API_URL=http://<LAN-IP>:8756 npx expo start` (details in [`app/README.md`](app/README.md)).
- **Android build** — `npx expo run:android` (dev build) or EAS Build (release).

---

## 🧩 Features

- ✅ **Search & stream in-app** — find anime, pick episodes, play instantly
- ✅ **Multi-provider** — Otakudesu + Anoboy via plugin system
- ✅ **Auto decrypt** — PixelDrain, Mega (pure Python AES-128 CTR), GDrive/xtwap resolver
- ✅ **Catalog & discovery** — trending/seasonal/ongoing/genre from AniList
- ✅ **Local backend** — everything talks to `127.0.0.1:8756`, no external server needed
- ✅ **One UI, every platform** — Android, iOS, web (Expo)
- ✅ **No build tools** — no Visual C++ needed

---

## 📡 Providers

| Provider | Link Support | Status |
|---|---|---|
| **Otakudesu** | PixelDrain, Mega | ✅ Active |
| **Anoboy** | PixelDrain | ✅ Active |

---

## 🗂️ Project Structure

```
Vartanime/
├── 📁 app/                    # Expo app (Android/iOS/web)
│   ├── App.tsx               # all views: home/anime/player
│   ├── src/                  # api.ts, styles.ts, theme.ts, icons.tsx
│   └── android/              # Android project (Chaquopy bundles backend)
├── 📁 vartanime/             # Python backend
│   ├── __main__.py           # `python -m vartanime` (API + web, port 8756)
│   ├── server.py             # HTTP JSON API + static app/dist
│   ├── discovery.py          # catalog & discovery (AniList GraphQL)
│   ├── resolve.py            # match anime titles → providers
│   ├── downloads.py          # Mega / PixelDrain download helpers
│   ├── ui.py                 # plain console logging
│   ├── 📁 ext/               # megaNZ.py, gdrive.py, pdrain.py
│   └── 📁 plugins/           # otakudesu.py, anoboy.py, _base.py
├── 📄 pyproject.toml         # Backend package config
├── 📄 README.md              # Indonesian docs
└── 📄 README.en.md           # This file
```

---

## 📖 Indonesia

> [Dokumentasi Bahasa Indonesia tersedia di sini.](README.md)

---

<div align="center">
  <p>Made with ❤️ for Indonesian anime fans.</p>
  <p>
    <a href="https://github.com/Anuvartana/Vartanime/issues">Report an issue</a> •
    <a href="https://github.com/Anuvartana/Vartanime/discussions">Discussions</a>
  </p>
</div>
