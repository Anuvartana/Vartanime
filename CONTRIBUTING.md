# Kontribusi ke Vartanime

Hai, makasih udah mau berkontribusi ke **Vartanime**! 🎉

Vartanime itu app **Expo** (Android/iOS/web) dengan backend **Python**. Dokumen ini ngebantu kamu mulai ngoding dengan lancar.

---

## Daftar Isi

- [Kode Etik](#kode-etik)
- [Cara Laporkan Bug](#cara-laporkan-bug)
- [Cara Ajukan Fitur](#cara-ajukan-fitur)
- [Setup Development](#setup-development)
- [Struktur Project](#struktur-project)
- [Coding Standards](#coding-standards)
- [Git Workflow & Commit](#git-workflow--commit)
- [Prosedur Pull Request](#prosedur-pull-request)
- [Testing](#testing)
- [Tips & Pitfalls](#tips--pitfalls)

---

## Kode Etik

Project ini mengikuti [Contributor Covenant Code of Conduct](https://www.contributor-covenant.org/). Dengan berpartisipasi, kamu diharapkan menjunjung kode etik ini. Laporkan perilaku yang tidak pantas ke maintainer.

---

## Cara Laporkan Bug

Nemuin bug? Bikin issue di [GitHub Issues](https://github.com/Anuvartana/Vartanime/issues).

**Informasi yang perlu disertakan:**

1. **Judul** yang jelas dan deskriptif
2. **Langkah reproduksi** — langkah demi langkah
3. **Expected behavior** — apa yang seharusnya terjadi
4. **Actual behavior** — apa yang benar-benar terjadi
5. **Screenshot / log error** — kalau ada
6. **Environment:**
   - OS dan versi
   - Python (`python --version`)
   - Node (`node --version`)
   - Platform app: Android / iOS / web
   - Versi Vartanime (`git log --oneline -1`)

---

## Cara Ajukan Fitur

Punya ide keren? Buka [Discussions](https://github.com/Anuvartana/Vartanime/discussions) dulu — diskusikan sebelum bikin PR biar nggak sia-sia.

**Fitur yang bakal dipertimbangkan:**
- Provider baru (scraper situs streaming lain)
- Fitur yang bikin UX app makin enak
- Optimasi performa backend / ukuran app
- Dukungan platform lain

---

## Setup Development

### Prasyarat

- **Python 3.10+**
- **Node 20+**
- **Git**
- **uv** (opsional, ada `uv.lock`)
- Android Studio + emulator (kalau mau build ke Android)

### Langkah

```bash
# 1. Clone repository
git clone https://github.com/Anuvartana/Vartanime
cd Vartanime

# 2. Backend
uv sync                  # atau: pip install -e .
python -m vartanime      # API + web di http://127.0.0.1:8756

# 3. App (terminal terpisah)
cd app
npm install
npx expo start
```

### Verifikasi

```bash
# Semua modul backend bisa di-import
python -c "from vartanime import server, discovery, resolve, downloads; print('OK')"

# API hidup
curl http://127.0.0.1:8756/api/jobs

# Typecheck app
cd app && npm run typecheck
```

---

## Struktur Project

```
Vartanime/
├── app/                     # Expo app (Android/iOS/web)
│   ├── App.tsx              # semua view: home/anime/player
│   ├── src/                 # api.ts, styles.ts, theme.ts, icons.tsx
│   └── android/             # project Android (Chaquopy bundle backend)
├── vartanime/               # Backend Python
│   ├── __main__.py          # `python -m vartanime`
│   ├── server.py            # HTTP JSON API + static app/dist
│   ├── discovery.py         # katalog & discovery (AniList)
│   ├── resolve.py           # cocokin judul anime → provider
│   ├── downloads.py         # helper download Mega / PixelDrain
│   ├── ui.py                # log console polos
│   ├── ext/                 # megaNZ.py, gdrive.py, pdrain.py
│   └── plugins/             # otakudesu.py, anoboy.py, _base.py
├── pyproject.toml
├── README.md
├── README.en.md
└── SECURITY.md
```

### Penjelasan Modul

| Modul | Fungsi |
|---|---|
| `vartanime/server.py` | HTTP JSON API (`/api/*`) + serve build web `app/dist` |
| `vartanime/__main__.py` | Launcher backend: `python -m vartanime` (port 8756) |
| `vartanime/discovery.py` | Katalog musiman, search, genre via AniList GraphQL |
| `vartanime/resolve.py` | Matching judul AniList → judul provider |
| `vartanime/downloads.py` | Download Mega / PixelDrain untuk app |
| `vartanime/ext/` | Decrypt + resolver link (Mega AES-128 CTR, GDrive, PixelDrain) |
| `vartanime/plugins/` | Scraper provider (Otakudesu, Anoboy) |

---

## Coding Standards

### Python

- **Python 3.10+**
- **Ikuti [PEP 8](https://peps.python.org/pep-0008/)** — kecuali yang nggak praktis
- **2 spasi** di backend (konsisten dengan kode yang ada)
- **Error handling** — jangan `except: pass`; log via `ui.print_error` / raise exception yang jelas
- **Import order**: stdlib → third-party → local
- **Jangan** commit file temp (`__pycache__/`, `.venv/`, `node_modules/`, `app/dist/`)

### TypeScript / React Native

- Typecheck: `npm run typecheck` (tsc --noEmit)
- UI cuma satu sumber: `app/App.tsx` + `app/src/` — jangan bikin entry UI baru

---

## Git Workflow & Commit

### Branching

- `main` — branch stabil
- `dev` / `<fitur>` — branch pengembangan, PR ke `main`

### Commit Message

Pake **conventional commits** (bahasa Inggris, subject aja):

```
<type>: <deskripsi singkat>
```

| Type | Kapan |
|---|---|
| `feat` | Fitur baru (provider baru, endpoint baru) |
| `fix` | Perbaikan bug |
| `refactor` | Refactor tanpa ubah behavior |
| `docs` | Update dokumentasi |
| `perf` | Optimasi performa |
| `chore` | Housekeeping (dependencies, build) |

Contoh:

```
feat(provider): add anoboy search scraper
fix(server): quote range header before proxying stream
```

---

## Prosedur Pull Request

### Checklist Sebelum PR

- [ ] Kode sudah di-test manual
- [ ] Tidak ada print/komentar debug yang ketinggalan
- [ ] Nggak ada error/warning baru (`python -m compileall vartanime`, `npm run typecheck` di `app/`)
- [ ] Udah `git pull --rebase` dari `main` terbaru
- [ ] Dokumentasi di-update kalau ada perubahan perilaku

### Steps

1. **Fork** repository (kalau kontributor eksternal)
2. **Buat branch** dari `main`: `git checkout -b feat/nama-fitur`
3. **Commit** sesuai conventional commits
4. **Push** dan **buka Pull Request** ke `main`
5. **Tunggu review** — minta perubahan kalau perlu

---

## Testing

Saat ini belum ada test suite otomatis. Yang diharapkan:

- **Test manual** — jalankan fitur yang diubah lewat app / API
- **Coba edge cases** — search kosong, network error, link rusak
- **Cek backend** — `python -m vartanime`, cek endpoint `/api/*`
- **Cek app** — `npm run typecheck`, jalankan di web/emulator

Kalau mau nambahin test (pytest / jest) — sangat dihargai! 🎉

---

## Tips & Pitfalls

| Masalah | Solusi |
|---|---|
| `ModuleNotFoundError` | `uv sync` / `pip install -e .` dulu |
| App gak ke-load anime (web) | Buka lewat `http://127.0.0.1:8756` atau set `EXPO_PUBLIC_API_URL`, jangan `npx expo start --web` polos |
| HP fisik gak konek backend | Set `EXPO_PUBLIC_API_URL=http://<IP-LAN>:8756`, satu jaringan |
| Link Mega gagal decrypt | Pastikan link valid; cek log `ext/megaNZ.py` |
| Provider berubah struktur HTML | Update scraper di `plugins/` |

### Debugging

```bash
# Cek provider scraping
python -c "from vartanime.plugins import otakudesu; print(otakudesu.search('one piece'))"

# Cek endpoint backend
curl "http://127.0.0.1:8756/api/discover?provider=otakudesu"
```

---

## Build & Rilis

### Android

```bash
cd app
npx expo run:android      # dev build
# atau EAS Build untuk release
```

### Web

```bash
cd app
npx expo export --platform web   # → app/dist, di-serve python -m vartanime
```

### Rilis

1. Update versi di `pyproject.toml` (dan `app/app.json` kalau perlu)
2. Commit `chore(release): vX.Y.Z`
3. Tag `vX.Y.Z` dan push

---

## Akhir Kata

Makasih udah baca sampai sini! Setiap kontribusi — dari lapor typo sampe nambah provider baru — sangat berarti buat Vartanime. 🐍✨

Kalau ada pertanyaan, buka [Discussions](https://github.com/Anuvartana/Vartanime/discussions).

**Happy coding!** 🎉
