Vartanime 1.0.2 — update dari 1.0.1.

Ringkasan singkat buat user:
- Nonton anime sub Indo langsung di app, tanpa browser.
- Windows: `Vartanime.exe` (pywebview, WebView2 auto-install pertama kali jalan). Sekarang bisa update langsung dari dalam app — pas ada versi baru, bakal muncul tulisan merah "(update tersedia)" di kanan logo; klik buat download + pasang + restart otomatis.
- Android: `Vartanime-1.0.2.apk` — standalone, JS bundle ke-embed; pasang langsung bisa. Update dari app juga bisa: download APK di dalam app, terus installer sistem kebuka buat konfirmasi.
- APK ini versionCode 3: bisa upgrade-install nimpa 1.0.1 (versionCode 2) tanpa uninstall dulu.

Yang baru / berubah di 1.0.2:
- In-app updater: cek GitHub Release pas app dibuka; ada versi baru → modal + badge merah "(update tersedia)" di samping logo VARTANIME. Download di dalam app (bukan browser), verifikasi SHA256 dulu sebelum dipasang. Windows ganti exe + restart sendiri; Android installer sistem dipanggil dari app.
- Modal update cuma nampilin ringkasan buat user — catatan teknis rilis ini (SHA256 dll) nggak ikut tampil.
- Episode: semua provider digabung (union) dan di-tab per 50 episode; filter ketik angka doang buat series panjang; urutan episode naik (Ep 1 di atas) bener di semua jalur.
- Player: posisi hasil ganti resolusi nggak ilang lagi; seek ke posisi swap lebih bisa diandalkan.
- Discovery: cache AniList sekarang awet di SQLite lintas restart; throttle 429 lebih rapi.
- Performa: FlatList + memo kartu, gzip cache, jobs polling lebih hemat — app kerasa lebih ringan.

Catatan teknis untuk release ini:
- Versi di semua build disetel 1.0.2 (APK versionName 1.0.2 / versionCode 3, EXE FileVersion/ProductVersion 1.0.2).
- SHA256 `Vartanime.exe`: {{EXE_SHA256}}
- SHA256 `Vartanime-1.0.2.apk`: {{APK_SHA256}}
