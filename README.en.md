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
    <a href="#-build">Build</a> •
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
- `vartanime/` — **Python backend**: provider scrapers, link resolvers, download helpers, watch history (SQLite) and an HTTP JSON API on `127.0.0.1:8756` (also serves the web build `app/dist`).
- On Android the backend is bundled in-process via Chaquopy (native UI <-> `http://127.0.0.1:8756`).
- On Windows desktop, `vartanime/app.py` starts the same local backend and opens it in a **pywebview** window (WebView2 is checked and auto-installed if missing) — built into `Vartanime.exe` with PyInstaller.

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
- **Android build** — `npx expo run:android` (dev build, needs Metro running) or EAS Build (release).

```bash
# 3. (optional) Desktop GUI without building the EXE
uv run python -m vartanime.app --dev    # pywebview window + debug, port 8756
```

---

## 🧩 Features

- ✅ **Search & stream in-app** — find anime, pick episodes, play instantly (auto-play, no server/resolution picker)
- ✅ **Last-used resolution remembered** — the next episode starts at the last resolution that played successfully
- ✅ **Mid-play resolution switch** — playback position is preserved, dead servers are skipped automatically
- ✅ **Watch history** — resume from the last second, completed-episode badges (local SQLite at `~/.vartanime/history.db`)
- ✅ **Multi-provider** — Otakudesu, Animasu, Oploverz, Nimegami active via plugin system (Anoboy temporarily inactive)
- ✅ **Auto decrypt/resolve** — PixelDrain, Mega (pure Python AES-128 CTR), GDrive/xtwap, Blogger/googlevideo, FileDon, BerkasDrive, YourUpload
- ✅ **Catalog & discovery** — trending/seasonal/ongoing/genre from AniList, plus adult filtering (adult hidden, ecchi covers blurred until hover)
- ✅ **Download & cache** — download/play-cache jobs over the local API, progress pollable at `/api/jobs`
- ✅ **Local backend** — everything talks to `127.0.0.1:8756`, no external server needed
- ✅ **One UI, every platform** — Android, iOS, web, and Windows desktop (EXE/pywebview) from one Expo codebase
- ✅ **No build tools** — no Visual C++ needed

---

## 📡 Providers

| Provider | Link Support | Status |
|---|---|---|
| **Otakudesu** | Blogger (googlevideo) | ✅ Active |
| **Anoboy** | — | ⏸️ Temporarily inactive |
| **Animasu** | Blogger, Mega, YourUpload | ✅ Active |
| **Nimegami** | Mega, PixelDrain, FileDon, BerkasDrive, GDrive | ✅ Active |
| **Oploverz** | FileDon, Blogger | ✅ Active |

---

## 🛠️ Build

| Target | How | Output |
|---|---|---|
| 🌐 Web | `cd app && npx expo export --platform web` | `app/dist` (served by the backend) |
| 🖥️ Windows EXE | `uv sync` then `uv run python build_exe.py` | `dist/Vartanime.exe` (PyInstaller onefile + pywebview) |
| 🤖 Android APK | `cd app/android && ./gradlew :app:assembleRelease` | `app-release.apk` (standalone, JS bundle embedded) |

> Note: the version is aligned at **1.0.1** across every target — `pyproject.toml`, `app/app.json`, `app/package.json`, `app/android/app/build.gradle`, and `version_info.txt` (EXE metadata) must move together in one commit when bumping. Android builds via Chaquopy need **Python 3.13** for `CHAQUOPY_PYTHON`.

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
│   ├── app.py                # pywebview GUI for the desktop EXE (--dev / --headless)
│   ├── server.py             # HTTP JSON API + static app/dist
│   ├── discovery.py          # catalog & discovery (AniList GraphQL)
│   ├── resolve.py            # match anime titles → providers
│   ├── downloads.py          # Mega / PixelDrain download helpers
│   ├── history.py            # SQLite watch history (resume, badges, continue)
│   ├── ui.py                 # plain console logging
│   ├── 📁 ext/               # megaNZ.py, gdrive.py, pdrain.py, blogger.py, filedon.py, berkasdrive.py, yourupload.py
│   └── 📁 plugins/           # otakudesu.py, anoboy.py, animasu.py, nimegami.py, oploverz.py, _base.py
├── 📁 tests/                 # test_discovery.py, test_history.py (pytest)
├── 📄 build_exe.py           # builds Vartanime.exe (PyInstaller)
├── 📄 version_info.txt       # EXE version metadata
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
