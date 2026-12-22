<div align="center">
  <h1>📺 Vartanime</h1>
  <p><em>Nonton anime sub Indo lewat app — cepat, ringan, tanpa browser.</em></p>

  <p>
    <img src="https://img.shields.io/badge/python-3.10%2B-blue?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+">
    <img src="https://img.shields.io/badge/expo-SDK%2057-black?style=flat-square&logo=expo&logoColor=white" alt="Expo SDK 57">
    <img src="https://img.shields.io/badge/license-MIT-green?style=flat-square" alt="License MIT">
  </p>

  <p>
    <a href="#-kenapa-vartanime">Kenapa?</a> •
    <a href="#-cara-pakai-dev">Cara Pakai</a> •
    <a href="#-fitur">Fitur</a> •
    <a href="#-provider">Provider</a> •
    <a href="#-build">Build</a> •
    <a href="#-struktur-project">Struktur</a>
  </p>
</div>

<br>

---

## ✨ Kenapa Vartanime?

| 😫 Ribet di Browser | ✅ Vartanime |
|---|---|
| Buka browser, cari situs, hadapi iklan, ganti episode manual | Cari di app → pilih episode → langsung nonton |
| Download, buka player, hapus file sampah | Stream langsung di dalam app |
| Link Mega/PixelDrain pusing sendiri | Decrypt **otomatis** 🎬 |
| Butuh build tools cuma buat nonton | Backend **pure Python** + app **Expo** (Android/iOS/web) 🐍 |

---

## 🏗️ Arsitektur

- `app/` — app **Expo (React Native + web)**. Satu-satunya UI, buat mobile dan web.
- `vartanime/` — **backend Python**: scraper provider, resolver link, download helper, watch history (SQLite), dan HTTP JSON API di `127.0.0.1:8756` (server ini juga nyajiin build web `app/dist`).
- Di Android, backend dibundle in-process lewat Chaquopy (native UI <-> `http://127.0.0.1:8756`).
- Di Windows desktop, `vartanime/app.py` nyalain backend lokal yang sama lalu buka di window **pywebview** (WebView2 dicek + diinstall otomatis kalo belum ada) — dibuild jadi `Vartanime.exe` lewat PyInstaller.

---

## 🚀 Cara Pakai (dev)

Prasyarat: **Python 3.10+**, **Node 20+**, **uv** (opsional, ada `uv.lock`).

```bash
git clone https://github.com/Anuvartana/Vartanime
cd Vartanime

# 1. Backend (terminal 1)
uv sync                  # atau: pip install -e .
python -m vartanime      # API + web app di http://127.0.0.1:8756
```

```bash
# 2. App (terminal 2)
cd app
npm install
npx expo start           # a = emulator Android, w = web, scan QR = HP
```

- **Web desktop** — build dulu dengan `npx expo export --platform web`, terus buka `http://127.0.0.1:8756` (backend nyajiin `app/dist`).
- **HP fisik / Expo Go** — set `EXPO_PUBLIC_API_URL=http://<IP-LAN-host>:8756 npx expo start` (detail di [`app/README.md`](app/README.md)).
- **Android build** — `npx expo run:android` (dev build, butuh Metro jalan) atau EAS Build (release).

```bash
# 3. (opsional) Desktop GUI tanpa build EXE
uv run python -m vartanime.app --dev    # window pywebview + debug, port 8756
```

---

## 🧩 Fitur

- ✅ **Search & stream in-app** — cari anime, pilih episode, langsung putar (auto-play, tanpa picker server/resolusi)
- ✅ **Resolusi terakhir diingat** — episode berikutnya mulai dari resolusi yang terakhir berhasil diputar
- ✅ **Ganti resolusi di tengah playback** — posisi nonton tetap, server yang mati di-skip otomatis ke opsi lain
- ✅ **Riwayat nonton** — lanjutkan dari detik terakhir, badge episode selesai (SQLite lokal di `~/.vartanime/history.db`)
- ✅ **Multi-provider** — Otakudesu, Animasu, Oploverz, Nimegami aktif lewat plugin system 🔌 (Anoboy nonaktif sementara)
- ✅ **Auto decrypt/resolve** — PixelDrain, Mega (AES-128 CTR pure Python), GDrive/xtwap, Blogger/googlevideo, FileDon, BerkasDrive, YourUpload
- ✅ **Katalog & discovery** — trending/seasonal/ongoing/genre dari AniList, plus filter dewasa (adult disembunyiin, cover ecchi di-blur sampai hover)
- ✅ **Download & cache** — job download/play-cache lewat API lokal, progress bisa dipoll di `/api/jobs`
- ✅ **Backend lokal** — semua request ke `127.0.0.1:8756`, nggak butuh server luar
- ✅ **Satu UI, semua platform** — Android, iOS, web, dan desktop Windows (EXE/pywebview) dari satu codebase Expo 🐍
- ✅ **Tanpa build tools** — nggak perlu Visual C++

---

## 📡 Provider

| Provider | Link Support | Status |
|---|---|---|
| **Otakudesu** | Blogger (googlevideo) | ✅ Aktif |
| **Anoboy** | — | ⏸️ Nonaktif sementara |
| **Animasu** | Blogger, Mega, YourUpload | ✅ Aktif |
| **Nimegami** | Mega, PixelDrain, FileDon, BerkasDrive, GDrive | ✅ Aktif |
| **Oploverz** | FileDon, Blogger | ✅ Aktif |

---

## 🛠️ Build

| Target | Cara | Output |
|---|---|---|
| 🌐 Web | `cd app && npx expo export --platform web` | `app/dist` (diserve backend) |
| 🖥️ Windows EXE | `uv sync` lalu `uv run python build_exe.py` | `dist/Vartanime.exe` (PyInstaller onefile + pywebview) |
| 🤖 Android APK | `cd app/android && ./gradlew :app:assembleRelease` | `app-release.apk` (standalone, bundle JS ikut ke-embed) |

> Catatan: versi di semua target disamain di **1.0.0** — `pyproject.toml`, `app/app.json`, `app/package.json`, `app/android/app/build.gradle`, dan `version_info.txt` (metadata EXE) harus kompak dalam satu commit kalo mau bump. Build Android lewat Chaquopy butuh **Python 3.13** buat `CHAQUOPY_PYTHON`.

---

## 🗂️ Struktur Project

```
Vartanime/
├── 📁 app/                    # Expo app (Android/iOS/web)
│   ├── App.tsx               # semua view: home/anime/player
│   ├── src/                  # api.ts, styles.ts, theme.ts, icons.tsx
│   └── android/              # project Android (Chaquopy bundle backend)
├── 📁 vartanime/             # Backend Python
│   ├── __main__.py           # `python -m vartanime` (API + web, port 8756)
│   ├── app.py                # GUI pywebview buat desktop EXE (--dev / --headless)
│   ├── server.py             # HTTP JSON API + static app/dist
│   ├── discovery.py          # katalog & discovery (AniList GraphQL)
│   ├── resolve.py            # cocokin judul anime → provider
│   ├── downloads.py          # helper download Mega / PixelDrain
│   ├── history.py            # watch history SQLite (resume, badge, continue)
│   ├── ui.py                 # log console polos
│   ├── 📁 ext/               # megaNZ.py, gdrive.py, pdrain.py, blogger.py, filedon.py, berkasdrive.py, yourupload.py
│   └── 📁 plugins/           # otakudesu.py, anoboy.py, animasu.py, nimegami.py, oploverz.py, _base.py
├── 📁 tests/                 # test_discovery.py, test_history.py (pytest)
├── 📄 build_exe.py           # build Vartanime.exe (PyInstaller)
├── 📄 version_info.txt       # metadata versi EXE
├── 📄 pyproject.toml         # Package config backend
├── 📄 README.md              # Ini dia 😄
└── 📄 README.en.md           # English
```

---

## 💬 Tentang Project

Dibuat dengan ❤️ buat **penikmat anime sub Indo** yang capek ribet buka browser, hadepin iklan, download file gede, dan compile C++ cuma buat nonton.

| Tautan | URL |
|---|---|
| 🐛 Lapor Bug | [github.com/Anuvartana/Vartanime/issues](https://github.com/Anuvartana/Vartanime/issues) |
| 💬 Diskusi | [github.com/Anuvartana/Vartanime/discussions](https://github.com/Anuvartana/Vartanime/discussions) |
| ⭐ Kontribusi | [CONTRIBUTING.md](CONTRIBUTING.md) |
| 📜 Lisensi | [MIT License](LICENSE) |

<br>

---

<div align="center">
  <sub>
    Dibaca pake <a href="README.en.md">English version 🇬🇧</a>
  </sub>
  <br><br>
  <img src="https://img.shields.io/badge/made%20with%20❤️%20and%20🐍-vartanime-blue?style=flat-square" alt="Made with love and Python">
</div>
