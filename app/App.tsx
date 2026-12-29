// Vartanime — React Native (Expo SDK 57) web/native app.
// Port pixel-faithful; backend Python (vartanime/server.py) nyaji app/dist (RN web).
// React web Vite lama (ui/) sudah dihapus.
import { createContext, memo, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactElement, ReactNode, RefObject } from 'react'
import {
  Animated, BackHandler, FlatList, Modal, Platform, Pressable, ScrollView,
  StatusBar as RNStatusBar, StyleSheet, Text, TextInput, useColorScheme, useWindowDimensions, View,
} from 'react-native'
import type { ImageStyle, NativeScrollEvent, NativeSyntheticEvent, StyleProp, TextStyle, ViewStyle } from 'react-native'
import { LinearGradient } from 'expo-linear-gradient'
import { Image } from 'expo-image'
import { VideoView, useVideoPlayer } from 'expo-video'
import type { VideoPlayer } from 'expo-video'
import { StatusBar } from 'expo-status-bar'
import Svg, { Defs, LinearGradient as SvgGrad, Stop, Text as SvgText } from 'react-native-svg'
import { useFonts } from 'expo-font'
import { Outfit_500Medium } from '@expo-google-fonts/outfit/500Medium'
import { Outfit_700Bold } from '@expo-google-fonts/outfit/700Bold'
import { Outfit_800ExtraBold } from '@expo-google-fonts/outfit/800ExtraBold'
import { Rubik_400Regular } from '@expo-google-fonts/rubik/400Regular'
import { Rubik_500Medium } from '@expo-google-fonts/rubik/500Medium'
import { Rubik_600SemiBold } from '@expo-google-fonts/rubik/600SemiBold'

import { api, epNumOf, epTabWindows, filterEpisodes, isMegaOpt, mergeEpisodeLists, mergedDownloads, playOrder, readLastRes, resChangeOrder, resolveBase, sanitizeEpQuery, saveLastRes, sortEpisodesAsc } from './src/api'
import type { AnimeInfo, DownloadOpt, Ep, Item, Job, SourceEps, UpdateInfo, UpdateJob } from './src/api'
import { Ic } from './src/icons'
import { F, THEME_KEY, readThemeAsync, storage, themes } from './src/theme'
import type { Theme, ThemeName } from './src/theme'
import { createStyles, computeUi, wrapPad } from './src/styles'
import type { UiScale } from './src/styles'

const HERO_MS = 6000
const BRK = 900 // breakpoint web @media (max-width: 900px)
// Provider utama: selama dia belum jawab, hasil provider lain ditahan dulu.
const PRIMARY_PROVIDER = 'otakudesu'
const PRIMARY_GRACE_MS = 4000
const GRACE = Symbol('grace')

// Tunggu primary maksimal `ms`; lewat itu balikin GRACE (primary masih jalan).
const withGrace = <T,>(p: Promise<T>, ms: number): Promise<T | typeof GRACE> =>
  Promise.race([p, new Promise<typeof GRACE>(r => setTimeout(() => r(GRACE), ms))])

// Hasil non-null pertama dari sekumpulan probe; null/error cuma dianggap selesai.
function firstSettled<T>(ps: Promise<T | null>[]): Promise<T | null> {
  return new Promise(resolve => {
    if (!ps.length) return resolve(null)
    let left = ps.length
    const done = () => { if (--left === 0) resolve(null) }
    ps.forEach(p => p.then(v => { if (v) return resolve(v); done() }).catch(done))
  })
}

// Breakpoint context: desktop = lebar ≥ 900px (layout web penuh); else layout mobile
const Brk = createContext({ desktop: false, width: 0 })
const useBrk = () => useContext(Brk)

// Tema aktif: palet + stylesheet per-tema + toggle. Default dark (palet lama).
interface ThemeCtxVal { name: ThemeName; C: Theme; s: ReturnType<typeof createStyles>; toggle: () => void }
const ThemeCtx = createContext<ThemeCtxVal>({ name: 'dark', C: themes.dark, s: createStyles(themes.dark, computeUi(390, false)), toggle: () => {} })
const useTheme = () => useContext(ThemeCtx)

// Pilihan tersimpan menang; belum ada -> ikuti skema warna OS/browser. useColorScheme bisa null.
function initialTheme(os: string | null | undefined): ThemeName {
  const saved = storage.get(THEME_KEY)
  if (saved === 'dark' || saved === 'light') return saved
  return os === 'light' ? 'light' : 'dark'
}

type ViewName = 'home' | 'anime' | 'player' | 'list' | 'history'
type HomeTab = 'beranda' | 'terbaru' | 'musim'

interface AnimeState {
  item: Item | null
  provider: string
  url: string
  info: AnimeInfo
  episodes: Ep[]
  // Semua provider hasil resolve + daftar episodenya sendiri. "anchor" =
  // provider pemenang (yang episodenya ditampilin) selalu di depan.
  sources?: SourceEps[]
  // Lazy episode walk (oploverz): episodes() cuma ambil halaman pertama +
  // terakhir; halaman tengah dimuat on-demand via /api/episodes?page=N.
  // Loaded pages (1-indexed API pages) + total halaman. Undefined = provider
  // non-lazy (list-nya udah lengkap).
  epPagesLoaded?: number[]
  epPagesTotal?: number
}

// Konteks episode aktif buat history tracking (dikirim player -> backend).
interface ProgressCtx {
  provider: string
  series_url: string
  title: string
  image: string
  anilist_id?: string | null
  ep_url: string
  ep_title: string
  ep_index: number
}

// Stylesheet dibangun per-tema + per-bucket lebar (dibulatkan 10px) — skala
// UI ngikutin lebar layar, bukan fixed pixel. Bucket kasar biar resize/
// rotasi nggak rebuild stylesheet tiap piksel.
const styleCache = new Map<string, ReturnType<typeof createStyles>>()
function stylesFor(name: ThemeName, width: number, desktop: boolean) {
  const key = `${name}@${Math.round(width / 10) * 10}`
  let sh = styleCache.get(key)
  if (!sh) {
    sh = createStyles(themes[name], computeUi(width, desktop))
    styleCache.set(key, sh)
  }
  return sh
}

export default function App() {
  const { width } = useWindowDimensions()
  const os = useColorScheme()
  const [themeName, setThemeName] = useState<ThemeName>(() => initialTheme(os))
  // ponytail: native AsyncStorage async — baca ulang pas mount (web: sinkron, no-op efektif).
  // Toggle manual sebelum resolve ini selesai bisa ketimpa bacaan storage; window-nya sesaat.
  useEffect(() => { readThemeAsync().then(v => { if (v) setThemeName(v) }) }, [])
  const toggle = useCallback(() => setThemeName(prev => {
    const next: ThemeName = prev === 'dark' ? 'light' : 'dark'
    storage.set(THEME_KEY, next) // web: localStorage; native: AsyncStorage (fire-and-forget)
    return next
  }), [])
  const C = themes[themeName]
  const s = useMemo(() => stylesFor(themeName, width, width >= BRK), [themeName, width])
  const value = useMemo<ThemeCtxVal>(() => ({ name: themeName, C, s, toggle }), [themeName, C, s, toggle])
  return (
    <ThemeCtx.Provider value={value}>
      <Brk.Provider value={{ desktop: width >= BRK, width }}>
        <AppInner />
      </Brk.Provider>
    </ThemeCtx.Provider>
  )
}

function AppInner() {
  const { C, s, name: themeName, toggle: toggleTheme } = useTheme()
  const { desktop } = useBrk()
  const [fontsLoaded] = useFonts({
    Outfit_500Medium, Outfit_700Bold, Outfit_800ExtraBold,
    Rubik_400Regular, Rubik_500Medium, Rubik_600SemiBold,
  })
  const [hero, setHero] = useState<Item[]>([])
  const [continueItems, setContinueItems] = useState<import('./src/api').ContinueItem[]>([])
  const [seasonal, setSeasonal] = useState<Item[]>([])
  const [latest, setLatest] = useState<Item[] | null>(null)
  const [genres, setGenres] = useState<string[]>(['Semua'])
  const [genre, setGenre] = useState('Semua')
  const [genreItems, setGenreItems] = useState<Item[] | null>(null)
  const [genreLoading, setGenreLoading] = useState(false)
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<Item[] | null>(null)
  const [searching, setSearching] = useState(false)
  const [cands, setCands] = useState<[string, string, string][] | null>(null)
  const [view, setView] = useState<ViewName>('home')
  const [homeTab, setHomeTab] = useState<HomeTab>('beranda')
  const [anime, setAnime] = useState<AnimeState | null>(null)
  const [stream, setStream] = useState<string | null>(null)
  const [streamError, setStreamError] = useState<string | null>(null)
  // Ganti resolusi mid-play: opsi episode aktif + label resolusi yang lagi
  // diputar + status swap (loading/error) — stream lama tetep jalan selama
  // swap, player baru nempel ke detik yang sama (lihat VideoCore).
  const [resOpts, setResOpts] = useState<DownloadOpt[] | null>(null)
  const [curRes, setCurRes] = useState<string | null>(null)
  const [resBusy, setResBusy] = useState(false)
  const [resErr, setResErr] = useState<string | null>(null)
  // Stream yang lagi diputar/dicoba dari Mega? Di-set di tryPlay/changeRes.
  // Mega lambat + download full-file di background → player nampilin
  // pemberitahuan + persen buffering-nya (megaPct dari poll
  // /api/mega-progress/<sid>) sebelum stream dibuka.
  const [megaActive, setMegaActive] = useState(false)
  const [megaPct, setMegaPct] = useState<number | null>(null)
  const [epLoadingMore, setEpLoadingMore] = useState(false)
  const megaSidRef = useRef<number | null>(null) // sid Mega aktif (cancel pas pindah/gagal)
  const megaAbortRef = useRef(false) // flag abort poll loop Mega (baca: waitMega/changeRes)
  // playGenRef = generasi playEpFor — tiap pindah episode di-increment.
  // waitPlayerReady nangkep generasi waktu mulai, abort kalo generasi udah
  // berubah (episode diganti di tengah nunggu). BUKAN boolean: boolean
  // playEpFor-set-true nggak pernah di-reset siapa pun buat opsi non-Mega,
  // jadi waitPlayerReady langsung gagal — persis bug lama megaAbortRef yang
  // dipake bareng (flag Mega dibaca waiter player). Counter nggak butuh reset.
  const playGenRef = useRef(0)
  const [seekTo, setSeekTo] = useState<{ sec: number; playing: boolean; nonce: number } | null>(null)
  // Resolusi terakhir yang berhasil diputar — urutan try auto-play. Ref biar
  // playEp/changeRes selalu baca nilai terbaru tanpa re-render; state cuma
  // buat kasihtau UI mana chip yang aktif (curRes udah pegang itu). Pref
  // persist di storage (api.readLastRes/saveLastRes) — web sync, native
  // fire-and-forget (pola tema: toggle sebelum mount-resolve sekarang pun
  // window-nya sesaat).
  const lastResRef = useRef<string | null>(readLastRes())
  const playerRef = useRef<VideoPlayer | null>(null)
  // Posisi terakhir anime yang lagi ditonton, di RAM aja (buat swap resolusi
  // + flush pas stop/back): timeUpdate cuma tiap 5s, jadi baca p.currentTime
  // langsung bisa basi (di web itu value dari mounted <video> — sinkron,
  // tapi pas unmount pemainnya udah ilang). VideoCore update ini terus-
  // menerus; changeRes/back baca dari sini, bukan cuma dari player hidup.
  const livePosRef = useRef<{ sec: number; dur: number; playing: boolean } | null>(null)
  const resKeyRef = useRef<string | null>(null) // ep_url-nya cache resOpts — pindah episode invalidasi
  // Fallback player: stream yang udah di-set lagi error di VideoCore
  // (statusChange 'error' — upstream mati di tengah, mis. vidcache 500).
  // playEpFor nunggu sinyal ini buat lanjut opsi/resolusi BERIKUTNYA —
  // tanpa ini, URL yang "resolved" tapi ga bisa dimainin mentok di layar
  // kosong tanpa pernah nyoba resolusi/server lain (Tensei Goblin ep2).
  const playerErrRef = useRef<{ nonce: number; msg: string } | null>(null)
  const playerReadyRef = useRef<number>(0) // nonce stream terakhir yang readyToPlay
  const streamNonceRef = useRef(0) // di-increment tiap setStream baru dari playEp; VideoCore lapor balik pakai nonce ini
  const [streamNonce, setStreamNonce] = useState(0) // versi state buat diteruskan ke VideoCore (ref ga trigger render)
  const [currentEpIdx, setCurrentEpIdx] = useState<number | null>(null)
  const [progressCtx, setProgressCtx] = useState<ProgressCtx | null>(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState<string | null>(null)
  // In-app updater: cek sekali pas mount; kalau ada versi baru → modal.
  const [updateInfo, setUpdateInfo] = useState<UpdateInfo | null>(null)
  const [updateJob, setUpdateJob] = useState<UpdateJob | null>(null)
  const scrollRef = useRef<ScrollView>(null)
  // Enrich background yang lagi jalan buat anime yang lagi kebuka — dipinjam
  // `pick`/`playEp` biar episode yang diklik cepat tetap ikut plugin lain.
  const enrichPromiseRef = useRef<Promise<SourceEps[] | null> | null>(null)
  // Snapshot asal buat back: view/homeTab/results/query/genre + scrollY pas
  // anime kebuka. Dulu buka anime nge-setResults(null) + back manggil goHome
  // (reset query/tab/scroll) — hasilnya selalu balik ke beranda kosong.
  const backSnapRef = useRef<{ view: ViewName; homeTab: HomeTab; results: Item[] | null; query: string; genre: string; genreItems: Item[] | null; scrollY: number } | null>(null)
  const scrollYRef = useRef(0)
  const restoreScrollRef = useRef<number | null>(null)
  const navGuardRef = useRef(false) // web: true pas lagi di tengah goBackOrigin/goHome biar nggak push history ulang

  const scrollTop = () => scrollRef.current?.scrollTo({ y: 0, animated: false })

  // Simpan snapshot asal SEBELUM results dibuang di openAnime/openDetail —
  // back dari detail/player balikin persis ke sana (tab search + scroll
  // sama). Cuma snapshot home yang bermakna; list/history punya scroll
  // sendiri yang ke-unmount, jadi back dari sana tetap goHome.
  const snapshotBack = () => {
    if (view === 'home') {
      backSnapRef.current = { view, homeTab, results, query, genre, genreItems, scrollY: scrollYRef.current }
    } else {
      backSnapRef.current = null
    }
  }

  const goBackOrigin = () => {
    const snap = backSnapRef.current
    backSnapRef.current = null
    if (!snap) { goHome(); return }
    navGuardRef.current = true // web: jangan push entry baru buat back ini
    setView(snap.view); setHomeTab(snap.homeTab); setResults(snap.results)
    setQuery(snap.query); setGenre(snap.genre); setGenreItems(snap.genreItems)
    setSearching(false); setCands(null)
    restoreScrollRef.current = snap.scrollY
  }

  // Pindah sub-tab Home: selalu balik ke view home + reset scroll. Hasil
  // search dibuang (render override-nya cuma numpang di home) — persis goHome.
  const switchTab = (t: HomeTab) => {
    setView('home'); setHomeTab(t); setResults(null); setSearching(false); backSnapRef.current = null; scrollTop()
  }

  useEffect(() => {
    let alive = true
    api.discover('hero').then(r => alive && setHero(r.items ?? [])).catch(() => {})
    api.discover('season').then(r => alive && setSeasonal(r.items ?? [])).catch(() => {})
    api.discover('latest').then(r => alive && setLatest(r.items ?? [])).catch(() => {})
    api.discover('genres').then(r => alive && setGenres(['Semua', ...(r.genres ?? [])])).catch(() => {})
    return () => { alive = false }
  }, [])

  // In-app updater: cek sekali pas mount (backend nge-cache 1 jam).
  // Ada versi baru → modal + badge "(update tersedia)" di samping logo —
  // badge tetep ada walau modal ditutup, klik badge → modal nongol lagi.
  const [updateBadge, setUpdateBadge] = useState<UpdateInfo | null>(null)
  const [updateOpen, setUpdateOpen] = useState(false)
  useEffect(() => {
    let alive = true
    api.updateStatus()
      .then(r => { if (alive && r.update_available) { setUpdateInfo(r); setUpdateBadge(r); setUpdateOpen(true) } })
      .catch(() => {})
    return () => { alive = false }
  }, [])

  // Rail "Lanjutkan Nonton": refetch tiap balik ke home (habis nonton, posisi
  // di backend udah terbaru). View 'home' biasanya udah ke-mount dari awal,
  // jadi effect ini jalan juga pas pertama kali dibuka.
  useEffect(() => {
    if (view !== 'home') return
    api.continueWatching().then(r => setContinueItems(r.items ?? [])).catch(() => {})
  }, [view])

  // BackHandler Android: player → anime → home(tab) → exit OS
  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (view === 'player') { setView('anime'); return true }
      if (view === 'anime') { goBackOrigin(); return true }
      if (view === 'list') { goHome(); return true }
      if (view === 'history') { goHome(); return true }
      if (view === 'home' && results != null) { setResults(null); setQuery(''); backSnapRef.current = null; scrollTop(); return true }
      if (view === 'home' && homeTab !== 'beranda') { setHomeTab('beranda'); scrollTop(); return true }
      return false
    })
    return () => sub.remove()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, homeTab, results])

  // Browser back (web/HP): BackHandler = no-op di web, jadi tombol back
  // browser nggak nyampai state sama sekali. Push satu entry tiap pindah
  // view; popstate balikin ke state sebelumnya (anime→origin, origin→home).
  const viewRef = useRef(view)
  viewRef.current = view

  useEffect(() => {
    if (Platform.OS !== 'web') return
    const onPop = () => {
      if (navGuardRef.current) return
      const v = viewRef.current
      if (v === 'player') setView('anime')
      else if (v === 'anime') goBackOriginRef.current()
      else if (v === 'list' || v === 'history') goHomeRef.current()
      else if (resultsRef.current != null) { setResults(null); setQuery(''); backSnapRef.current = null; scrollTop() }
      else if (homeTabRef.current !== 'beranda') { setHomeTab('beranda'); scrollTop() }
      // posisi root: nggak ada yang di-pop, biarin browser yang keluar
    }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const resultsRef = useRef(results)
  resultsRef.current = results
  const homeTabRef = useRef(homeTab)
  homeTabRef.current = homeTab

  // Push history entry tiap view berubah (kecuali yang lagi di-pop sendiri).
  const firstViewRef = useRef(true)
  useEffect(() => {
    if (Platform.OS !== 'web') return
    if (firstViewRef.current) { firstViewRef.current = false; return }
    if (navGuardRef.current) { navGuardRef.current = false; return }
    try { window.history.pushState(null, '') } catch {}
  }, [view])

  const submit = () => {
    const q = query.trim()
    if (!q) return setResults(null)
    setView('home'); setHomeTab('beranda'); scrollTop()  // search harus keluar dari halaman anime/player dulu
    setSearching(true)
    backSnapRef.current = null // search baru: origin lama (anime sebelumnya) nggak relevan lagi
    api.discover('search', 'q=' + encodeURIComponent(q))
      .then(r => setResults(r.results ?? []))
      .catch(err => setError(eMsg(err)))
      .finally(() => setSearching(false))
  }

  const goHome = () => { navGuardRef.current = true; setView('home'); setHomeTab('beranda'); setResults(null); setQuery(''); setCands(null); setGenre('Semua'); backSnapRef.current = null; scrollTop() }

  // Ref ke goBackOrigin/goHome terbaru buat popstate listener (mount sekali,
  // baca state lewat ref biar nggak stale). Diisi di sini — setelah kedua
  // fungsi dideklarasikan, biar nggak kena TDZ.
  const goBackOriginRef = useRef(goBackOrigin)
  goBackOriginRef.current = goBackOrigin
  const goHomeRef = useRef(goHome)
  goHomeRef.current = goHome

  const pickGenre = (g: string) => {
    setGenre(g); setGenreItems(null)
    if (g === 'Semua') return
    setGenreLoading(true)
    api.discover('genre', 'genre=' + encodeURIComponent(g))
      .then(r => setGenreItems(r.items ?? []))
      .catch(err => setError(eMsg(err)))
      .finally(() => setGenreLoading(false))
  }

  const openDetail = (item: Item | null, prov: string, url: string) => {
    setBusy('Memuat detail...')
    return Promise.all([api.info(url, prov), api.episodes(url, prov)])
      .then(([info, eps]) => {
        snapshotBack()
        setAnime({ item, provider: prov, url, info: info.info, episodes: sortEpisodesAsc(eps.episodes || []) })
        setView('anime'); setResults(null); setCands(null)
        scrollTop()
        patchLazyPages(prov, url)
      })
      // reraise so pickAnime can fall back to the next provider
      .catch(err => { setError(err.message); throw err })
      .finally(() => setBusy(''))
  }

  // Cek satu provider tanpa efek samping (pemenang baru di-set setelah race):
  // info + episodes paralel doang — TIDAK ada probe downloads lagi (dulu
  // probeOpen scrape downloads episode 1 buat SEMUA provider cuma buat
  // nentuin "alive", itu yang bikin buka anime rakus network). Pemenang =
  // episodes non-empty; downloads beneran baru di-scrape pas episode dipilih
  // (mergedDownloads). episodes tetap dibalikin buat `sources`, biar
  // provider itu ikut di-scrape pas episode dipilih (bukan cuma pemenang).
  const probeOpen = async (prov: string, url: string): Promise<Omit<AnimeState, 'item' | 'sources'> & { alive: boolean } | null> => {
    try {
      const [info, eps] = await Promise.all([api.info(url, prov), api.episodes(url, prov)])
      const list = sortEpisodesAsc(eps.episodes || [])
      if (!list[0]) return null
      return { provider: prov, url, info: info.info, episodes: list, alive: true }
    } catch { return null }  // provider mati -> bukan pemenang
  }

  // Lazy oploverz: episodes() awal cuma halaman 1 + terakhir. State
  // paginasi (total halaman) diambil dari probe page=1 — dipanggil setelah
  // detail kebuka biar tombol "Muat episode lama" tau totalnya. Nunggu
  // probeOpen nggak perlu; ini fire-and-forget patch state.
  const patchLazyPages = (prov: string, url: string) => {
    if (prov !== 'oploverz') return
    api.episodes(url, prov, 1).then(r => {
      if (!r.pages_total) return
      setAnime(prev => prev && prev.url === url && prev.provider === prov
        ? { ...prev, epPagesLoaded: [...new Set([1, r.pages_total!])], epPagesTotal: r.pages_total }
        : prev)
    }).catch(() => {})
  }

  const openAnime = (item: Item, w: Omit<AnimeState, 'item'>) => {
    snapshotBack()
    setAnime({ item, ...w })
    setView('anime'); setResults(null); setCands(null)
    scrollTop()
  }

  // Lazy episode walk (oploverz): episodes() awal cuma halaman 1 + terakhir.
  // Tombol "Muat episode lama" jalan dari halaman tengah yang belum ke-load:
  // pages 2..total-1 yang belum ada di epPagesLoaded, fetch SATU halaman per
  // klik (10 eps) biar ga balik lagi ke walk 118 halaman di muka. Merge:
  // dedupe by URL, urut ulang pakai epNumOf (null = taro akhir stabil).
  const loadMoreEpisodes = async () => {
    const st = anime
    if (!st || epLoadingMore) return
    const total = st.epPagesTotal
    if (!total) return
    const loaded = new Set(st.epPagesLoaded || [])
    let next: number | undefined
    for (let p = 2; p < total; p++) { if (!loaded.has(p)) { next = p; break } }
    if (next == null) return
    setEpLoadingMore(true)
    try {
      const r = await api.episodes(st.url, st.provider, next)
      const fresh = r.episodes || []
      if (!fresh.length) return
      setAnime(prev => {
        if (!prev || prev.url !== st.url || prev.provider !== st.provider) return prev
        const pages = new Set(prev.epPagesLoaded || [])
        pages.add(r.page ?? next)
        // Re-merge dari `sources` kalau ada (union anchor-win + provider
        // lain) supaya episode tengah dari oploverz nggak ngilang dari list
        // tampil cuma karena episodes winner doang yang di-merge. Anchor di
        // sources ikut fresh di bawah (update kedua).
        const mergedEps = prev.sources?.length ? mergeEpisodeLists(prev.sources) : sortEpisodesAsc([...prev.episodes, ...fresh.filter(e => !prev.episodes.some(x => x.url === e.url))])
        return { ...prev, episodes: mergedEps, epPagesLoaded: [...pages].sort((a, b) => a - b),
                 epPagesTotal: r.pages_total ?? prev.epPagesTotal }
      })
      // Anchor di sources ikut diperbarui biar playEp matchEp nemu episode baru.
      setAnime(prev => {
        if (!prev || prev.url !== st.url || prev.provider !== st.provider) return prev
        if (!prev.sources?.length) return prev
        const seen = new Set(prev.episodes.map(e => e.url))
        const sources = prev.sources.map(s => {
          if (s.prov !== prev.provider || s.url !== prev.url) return s
          const extra = fresh.filter(e => !s.eps.some(x => x.url === e.url))
          const merged = sortEpisodesAsc([...s.eps, ...extra])
          return { ...s, eps: merged }
        })
        return { ...prev, sources }
      })
    } catch { /* gagal muat → tombol tetep ada, coba lagi */ }
    finally { setEpLoadingMore(false) }
  }

  // Background enrich: jalur yang cuma kenal 1 provider (Rilis Terbaru /
  // Lanjutkan Nonton / kandidat manual) → resolve judulnya juga dan scrape
  // info+episodes semua plugin yang resolve-nya match, tanpa ngeblok UI.
  // Hasilnya nempel ke state anime yang lagi kebuka (cek url cocok dulu —
  // user bisa aja udah pindah anime pas enrich selesai). Promise-nya disimpan
  // di ref biar `pick`/`playEp` bisa nunggu dia sebelum scrape downloads —
  // tanpa itu episode yang diklik cepat tetap nyangkut 1 provider.
  const enrichSources = (st: Omit<AnimeState, 'item'>, title: string): Promise<SourceEps[] | null> => {
    if (!title) return Promise.resolve(null)
    if (st.sources?.length) return Promise.resolve(st.sources)
    if (enrichPromiseRef.current) return enrichPromiseRef.current
    const anchor: SourceEps = { prov: st.provider, url: st.url, eps: st.episodes }
    const p = (async (): Promise<SourceEps[] | null> => {
      try {
        const r = await api.resolve('', title)
        const targets = Object.entries(r.sources)
          .filter(([prov, url]) => !(prov === st.provider && url === st.url))
          .map(([prov, url]) => ({ prov, url }))
        if (!targets.length) return null
        const extra = await Promise.all(targets.map(async t => {
          try {
            const eps = await api.episodes(t.url, t.prov)
            return eps.episodes?.length ? { prov: t.prov, url: t.url, eps: sortEpisodesAsc(eps.episodes) } : null
          } catch { return null }
        }))
        const all = extra.filter((x): x is SourceEps => x !== null)
        if (!all.length) return null
        const full = [anchor, ...all]
        // List tampil = union semua provider (winner otakudesu One Piece
        // cuma 1100-1181; Ep 1-1099 ada di provider lain). `sources` tetep
        // per-provider buat mergedDownloads/matchEp di playEpFor.
        const mergedEps = mergeEpisodeLists(full)
        setAnime(prev => prev && prev.url === st.url && prev.provider === st.provider
          ? { ...prev, sources: full, episodes: mergedEps } : prev)
        return full
      } catch { return null }
    })()
    enrichPromiseRef.current = p
    p.finally(() => { if (enrichPromiseRef.current === p) enrichPromiseRef.current = null })
    return p
  }

  // Pastikan `sources` buat anime yang lagi kebuka: kalau enrich background
  // lagi jalan, tunggu dia (dibatasi timeout biar UI ga gantung selamanya).
  // Kalau belum ada sama sekali, jalanin enrich sekarang pakai title anime.
  const ensureSources = async (st: AnimeState): Promise<SourceEps[]> => {
    if (st.sources?.length) return st.sources
    const anchor: SourceEps = { prov: st.provider, url: st.url, eps: st.episodes }
    const inFlight = enrichPromiseRef.current
    if (inFlight) {
      const got = await Promise.race([
        inFlight,
        new Promise<null>(r => setTimeout(() => r(null), 8000)),
      ])
      return got?.length ? got : [anchor]
    }
    const title = st.item?.title || st.info.title || ''
    if (!title) return [anchor]
    const got = await enrichSources(
      { provider: st.provider, url: st.url, info: st.info, episodes: st.episodes }, title)
    return got?.length ? got : [anchor]
  }

  const pickAnime = async (item: Item) => {
    setBusy('Mencari sumber...')
    try {
      // Rilis Terbaru: url langsung dari rail. Selain itu resolve judul dulu.
      if (item.url) {
        const prov = item.url.includes('otakudesu') ? 'otakudesu'
          : item.url.includes('oploverz') ? 'oploverz'
          : item.url.includes('nimegami') ? 'nimegami' : 'animasu'  // anoboy nonaktif
        const w = await probeOpen(prov, item.url)
        if (w?.alive) {
          const { alive: _alive, ...rest } = w
          openAnime(item, rest)
          patchLazyPages(rest.provider, rest.url)
          enrichSources(rest, item.title)  // plugin lain nyusul di background
          return
        }
      }
      const { sources, candidates } = await api.resolve(item.id ?? '', item.title)
      const targets = Object.entries(sources).map(([prov, url]) => ({ prov, url }))
      if (!targets.length) { setCands(candidates); return }

      // Semua provider dicek BARENGAN. Otakudesu = primary: selama dia belum
      // jawab, provider lain yang sudah selesai nggak dipakai — tunggu primary
      // sampai PRIMARY_GRACE_MS. Lewat itu baru ambil hasil tercepat lainnya.
      // Hasil probe yang kalah TIDAK dibuang: episodes-nya disimpan sebagai
      // sources, biar pas episode dipilih semua plugin ikut di-scrape
      // downloads-nya (bukan cuma yang menang). Pemenang = episodes
      // non-empty (probeOpen nggak lagi probe downloads).
      const runs = targets.map(t => ({ t, p: probeOpen(t.prov, t.url) }))
      const primary = runs.find(r => r.t.prov === PRIMARY_PROVIDER) ?? runs[0]
      const rest = runs.filter(r => r !== primary)

      const aliveOf = (v: Awaited<ReturnType<typeof probeOpen>> | null) => v?.alive ? v : null
      const primaryRes = await withGrace(primary.p, PRIMARY_GRACE_MS)
      // Primary selesai hidup -> pakai itu. Selesai mati/kosong ATAU lewat
      // grace -> ambil hasil provider lain (yang sudah jalan barengan).
      let winRaw = primaryRes === GRACE || primaryRes === null ? null : (aliveOf(primaryRes) ?? primaryRes)
      if (!winRaw?.alive) {
        const alt = rest.length ? await firstSettled(rest.map(r => r.p)) : null
        winRaw = alt?.alive ? alt : (primaryRes === GRACE ? await primary.p : winRaw)
      }
      const win = winRaw?.alive ? winRaw : null
      if (win) {
        // Buka halaman SEKARANG pakai pemenang — jangan tunggu SEMUA probe
        // selesai (dulu: Promise.allSettled semua runs → provider paling
        // lambat nentukin, oploverz 37s bikin loading gantung). Probe lain
        // yang masih jalan nyusul di background jadi `sources` lewat
        // enrichPromiseRef (pola enrichSources): pas episode dipilih,
        // ensureSources nunggu in-flight max 8s, jadi klik cepat tetap ikut
        // semua plugin. Probe yang sudah selesai duluan ikut langsung.
        const { alive: _a, ...winRest } = win
        const enrichFromProbes = (async (): Promise<SourceEps[] | null> => {
          // Progressive: tiap probe settle langsung nempel ke `sources`
          // state (bukan allSettled nunggu si paling lambat — oploverz
          // 118 halaman bisa 5s+). `filled` yang udah settle duluan
          // langsung kepake ensureSources pas episode diklik cepet.
          const filled: SourceEps[] = []
          const appendFilled = () => {
            const ordered = [
              { prov: win.provider, url: win.url, eps: win.episodes },
              ...filled.filter(s => !(s.prov === win.provider && s.url === win.url)),
            ]
            if (ordered.length > 1) {
              // episodes = union semua provider yang udah settle (Ep 1-1099
              // dari provider kalah ikut masuk list tampil).
              setAnime(prev => prev && prev.url === win.url && prev.provider === win.provider
                ? { ...prev, sources: ordered, episodes: mergeEpisodeLists(ordered) } : prev)
            }
            return ordered
          }
          await Promise.allSettled(runs.map(async r => {
            const v = await r.p
            if (v?.episodes?.length && !(v.provider === win.provider && v.url === win.url)) {
              filled.push({ prov: v.provider, url: v.url, eps: v.episodes })
              appendFilled()
            }
            return v
          }))
          const final = appendFilled()
          return final.length > 1 ? final : null
        })()
        enrichPromiseRef.current = enrichFromProbes
        enrichFromProbes.then(full => {
          if (full) setAnime(prev => prev && prev.url === win.url && prev.provider === win.provider && !prev.sources?.length ? { ...prev, sources: full, episodes: mergeEpisodeLists(full) } : prev)
        }).catch(() => {}).finally(() => { if (enrichPromiseRef.current === enrichFromProbes) enrichPromiseRef.current = null })
        openAnime(item, winRest)
        patchLazyPages(winRest.provider, winRest.url)
        return
      }
      // Sumber hasil resolve semuanya tanpa server aktif: minta daftar kandidat
      // (yang udah diskor) biar user masih bisa pilih, bukan modal kosong.
      const alt = await api.resolve(item.id ?? '', item.title, true)
      setCands(alt.candidates.length ? alt.candidates : candidates)  // fallback: daftar manual
    } catch (err) { setError(eMsg(err)) }
    finally { setBusy('') }
  }

  const pickCandidate = (prov: string, url: string) => {
    // Jalan dari hasil openDetail langsung (bukan setTimeout yang race sama
    // commit state): enrich pakai info+episodes yang barusan dimuat.
    openDetail(null, prov, url).then(() => {
      setAnime(prev => {
        if (prev && prev.provider === prov && prev.url === url && !prev.sources?.length) {
          enrichSources(
            { provider: prev.provider, url: prev.url, info: prev.info, episodes: prev.episodes },
            prev.info.title || prev.item?.title || '')
        }
        return prev
      })
    }).catch(() => {})
  }

  // Klik kartu "Lanjutkan Nonton" / tombol episode di Riwayat: buka detail
  // anime dari provider-nya, lalu langsung putar episode terpilih bila
  // ep_index valid (resume seek dikerjain VideoCore). ep_index < 0 = cuma
  // buka halaman detail (tombol "Buka Anime"), tanpa autoplay. Kalau index
  // episodenya udah nggak valid di list provider (slug berubah dsb), buka
  // detail aja — badge yang nunjukin.
  const pickContinue = async (it: import('./src/api').ContinueItem) => {
    setBusy('Melanjutkan...')
    try {
      const item: Item = {
        title: it.title, url: it.series_url,
        image: it.image, image_full: it.image,
        ...(it as unknown as { anilist_id?: string }).anilist_id ? { id: (it as unknown as { anilist_id?: string }).anilist_id } : {},
      }
      const w = await probeOpen(it.provider, it.series_url)
      if (!w?.alive) { setError('Sumber tidak tersedia. Coba lagi nanti.'); return }
      const { alive: _alive, ...rest } = w
      const newAnime: AnimeState = { item, ...rest }
      openAnime(item, rest)
      patchLazyPages(rest.provider, rest.url)
      enrichSources(rest, it.title)  // plugin lain nyusul di background
      if (it.ep_index >= 0 && it.ep_index < w.episodes.length) {
        // Langsung playEpFor pakai state baru — JANGAN setTimeout nunggu
        // `anime` ke-commit: kalau timer jalan duluan, playEpRef masih
        // closure lama (anime null) → return diam-diam, detail kebuka
        // tapi video ga muter (bug continue ilang).
        void playEpFor(newAnime, it.ep_index)
      }
    } catch (err) { setError(eMsg(err)) }
    finally { setBusy('') }
  }

  // "Buka Anime" di Riwayat: buka halaman detail aja, tanpa autoplay.
  const openFromHistory = (it: import('./src/api').ContinueItem) => pickContinue({ ...it, ep_index: -1, position_sec: 0 })

  // Rakit konteks history buat episode yang lagi diputar — identitasnya
  // series_url+ep_url provider (stabil lintas jalur buka anime).
  const mkProgressCtxFor = (st: AnimeState | null, epIdx: number): ProgressCtx | null => {
    if (!st || epIdx < 0 || epIdx >= st.episodes.length) return null
    const ep = st.episodes[epIdx]
    return {
      provider: st.provider,
      series_url: st.url,
      title: (st.info.title || st.item?.title || '').replace(/\s+Subtitle Indonesia.*$/i, ''),
      image: st.item?.image_full || st.item?.image || st.info.image || '',
      anilist_id: st.item?.id ?? null,
      ep_url: ep.url,
      ep_title: ep.title,
      ep_index: epIdx,
    }
  }
  const mkProgressCtx = (epIdx: number): ProgressCtx | null => mkProgressCtxFor(anime, epIdx)

  // Mark resolusi yang berhasil diputar sebagai "terakhir dipakai" —
  // dipanggil tiap stream beneran nyala (playEp auto-play pertama,
  // changeRes mid-play). Label tanpa bracket ([720p]) ga
  // ngeset apa-apa; saveLastRes yang nge-guard.
  const noteResUsed = (label: string) => {
    const m = label.match(/^\[(.+?)\]/)?.[1]
    if (!m) return
    const key = m.toLowerCase()
    lastResRef.current = key
    saveLastRes(label)
  }

  // Auto-play episode by index — SATU-SATUNYA jalur play dari detail:
  // klik episode / Putar Episode 1 / prev-next / continue semua lewat
  // sini, tanpa modal pilih server/resolusi. Opsi dari SEMUA plugin
  // sumber di-scrape paralel, diurutkan pakai resolusi terakhir yang
  // berhasil diputar (playOrder: grup resolusi terakhir dulu, baru
  // kualitas tertinggi → terendah), terus auto-try tiap opsi sampe satu
  // yang stream. Provider/resolusi/server mati di tengah jalan bukan
  // error buat user — cuma opsi berikutnya yang dicoba.
  const playEpFor = async (st: AnimeState | null, idx: number) => {
    if (!st || idx < 0 || idx >= st.episodes.length) return
    const ep = st.episodes[idx]
    setCurrentEpIdx(idx)
    setProgressCtx(mkProgressCtxFor(st, idx))
    setSeekTo(null); resKeyRef.current = null; setResOpts(null); setResErr(null); setCurRes(null); setMegaActive(false); setMegaPct(null)
    // Pindah episode: abort poll Mega lama + cancel thread download-nya biar
    // ga ngunduh full-file sia-sia di background.
    megaAbortRef.current = true
    const myGen = ++playGenRef.current
    if (megaSidRef.current != null) { void api.megaCancel(megaSidRef.current); megaSidRef.current = null }
    setView('player'); setStream(null); setStreamError(null); scrollTop()
    try {
      // Opsi 1 (progressive play): play pertama dari yang udah ada di
      // tangan SEKARANG (st.sources yang enrich-nya udah settle, atau
      // anchor/winner doang) — jangan nunggu ensureSources/enrich penuh
      // (oploverz 118 halaman ≈ 5s+, cap 8s). Cuma kalo SEMUA opsi fase 1
      // gagal, baru fase 2: tunggu enrich (cap 8s) + scrape semua
      // provider + coba lagi. Worst case fase 2 cuma kejadian pas
      // anchor emang mati — nunggu sebentar lebih baik daripada error.
      const anchor: SourceEps = { prov: st.provider, url: st.url, eps: st.episodes }
      // Poll buffering Mega: /api/play Mega balik pending+sid; poll persennya
      // sampe ready. Timeout 120s (sama kayak backend) → cancel + throw
      // biar tryPlay lanjut opsi berikut. Abort flag buat pindah episode.
      const waitMega = async (sid: number): Promise<string> => {
        megaSidRef.current = sid
        megaAbortRef.current = false
        const t0 = Date.now()
        while (Date.now() - t0 < 120000) {
          if (megaAbortRef.current) throw new Error('dibatalkan')
          try {
            const p = await api.megaProgress(sid)
            setMegaPct(typeof p.pct === 'number' ? Math.min(100, Math.max(0, p.pct)) : null)
            if (p.ready) return `/api/mega-stream/${sid}`
            if (p.done) throw new Error(p.error || 'buffering Mega gagal')
          } catch (e) {
            if (megaAbortRef.current) throw new Error('dibatalkan')
            // Poll gagal sesaat (backend sibuk) — coba lagi sampe timeout.
            if (Date.now() - t0 >= 120000) throw e
          }
          await new Promise(r => setTimeout(r, 500))
        }
        throw new Error('Timeout buffering Mega stream.')
      }
      const waitPlayerReady = async (nonce: number, timeoutMs = 20000): Promise<boolean> => {
        // Tunggu VideoCore ngelaporin readyToPlay (atau error) buat stream
        // nonce ini. Timeout = anggap gagal, lanjut opsi berikut. Abort
        // kalo generasi playEpFor udah berubah (pindah episode di tengah).
        const t0 = Date.now()
        while (Date.now() - t0 < timeoutMs) {
          if (playGenRef.current !== myGen) return false
          if (playerReadyRef.current >= nonce) return true
          const e = playerErrRef.current
          if (e && e.nonce === nonce) return false
          await new Promise(r => setTimeout(r, 200))
        }
        return false
      }
      const tryPlay = async (opts: DownloadOpt[]): Promise<boolean> => {
        for (const opt of playOrder(opts, lastResRef.current)) {
          // Warning jalan duluan pas Mega lagi dicoba (bukan nunggu menang)
          // — spinner "Menghubungi Mega (lama)…" biar user ga mikir hang.
          setMegaActive(isMegaOpt(opt))
          if (!isMegaOpt(opt)) setMegaPct(null)
          try {
            const r = await api.play(opt.url, opt.label)
            // Mega pending: stream belum siap — poll persennya dulu.
            const streamUrl = r.pending && r.sid != null ? await waitMega(r.sid) : r.stream
            if (streamUrl) {
              const fullUrl = streamUrl.startsWith('http') ? streamUrl : (await resolveBase()) + streamUrl
              const nonce = ++streamNonceRef.current
              setStream(fullUrl)
              setStreamNonce(nonce)
              // ponytail: URL resolved ≠ bisa dimainin. Tunggu player
              // beneran readyToPlay; error/timeout → opsi ini mati, lanjut
              // opsi/resolusi berikutnya (playOrder urutannya).
              if (!await waitPlayerReady(nonce)) {
                if (megaSidRef.current != null) { void api.megaCancel(megaSidRef.current); megaSidRef.current = null }
                continue
              }
              noteResUsed(opt.label)
              setCurRes(opt.label)
              setMegaActive(isMegaOpt(opt))
              return true
            }
          } catch {
            // Gagal/abort: cancel thread Mega-nya kalo sempat kebuka sid.
            if (megaSidRef.current != null) { void api.megaCancel(megaSidRef.current); megaSidRef.current = null }
            /* coba option berikut */
          }
        }
        return false
      }
      const base = st.sources?.length ? st.sources : [anchor]
      // URL ep hasil union bisa dari provider lain — fallback downloads
      // WAJIB pasangan (url, prov pemilik url): server _same_host nolak
      // beda host (400). Resolve prov dari sources yang eps-nya match url.
      const provOf = (s: SourceEps[]): string => {
        const hit = s.find(x => x.eps.some(e => e.url === ep.url))
        return hit ? hit.prov : st.provider
      }
      let merged = await mergedDownloads(base, idx, ep)
      let opts = merged.length ? merged : (await api.downloads(ep.url, provOf(base))).options
      if (opts.length && await tryPlay(opts)) return
      // Fase 2: fase 1 kosong/gagal semua → enrich penuh, scrape semua.
      const full = await ensureSources(st)
      const sameAsBase = full.length === base.length &&
        full.every((s, i) => s.prov === base[i].prov && s.url === base[i].url)
      if (!sameAsBase) {
        merged = await mergedDownloads(full, idx, ep)
        opts = merged.length ? merged : (await api.downloads(ep.url, provOf(full))).options
        if (opts.length && await tryPlay(opts)) return
      }
      setStreamError(opts.length ? 'Semua server gagal. Coba lagi nanti.' : 'Tidak ada server tersedia')
    } catch (err) { setStreamError(eMsg(err)) }
  }

  // playEp buat jalur yang udah punya state `anime` di tangan: klik
  // episode di detail, prev/next, episode lain di player. Continue
  // (pickContinue) jalan lewat playEpFor langsung pakai state barunya —
  // setTimeout nunggu commit itu yang bikin autoplay ilang diam-diam
  // kalau timeout-nya menang balapan dari render.
  const playEp = (idx: number) => playEpFor(anime, idx)

  // Ganti resolusi di tengah nonton TANPA balik ke awal: scrape opsi episode
  // aktif sekali (cache per ep_url), terus per resolusi baru: resolve stream
  // dulu — baru setelah berhasil, tangkep posisi+play-state live pemain lama,
  // swap stream, dan player baru loncat ke detik yang sama. Gagal? Stream lama
  // tetep jalan (error baru tampil di resBar doank, bukan matiin video).
  const loadResOpts = async () => {
    if (!anime || currentEpIdx === null) return
    const ep = anime.episodes[currentEpIdx]
    if (!ep) return
    if (resOpts && resKeyRef.current === ep.url) return
    resKeyRef.current = ep.url
    setResOpts([])
    try {
      const srcs = await ensureSources(anime)
      const merged = await mergedDownloads(srcs, currentEpIdx, ep)
      // ep.url hasil union bisa dari provider lain — fallback downloads
      // wajib pasangan (url, prov pemilik url), server _same_host nolak 400.
      const ownerProv = srcs.find(x => x.eps.some(e => e.url === ep.url))?.prov ?? anime.provider
      const opts = (merged.length ? merged : (await api.downloads(ep.url, ownerProv)).options)
        .filter(o => !/mkv/i.test(o.label))
      if (resKeyRef.current === ep.url) setResOpts(opts)
    } catch { if (resKeyRef.current === ep.url) setResOpts([]) }
  }
  const changeRes = async (opt: DownloadOpt) => {
    if (resBusy || !stream) return
    setResBusy(true); setResErr(null); setMegaPct(null)
    try {
      // Coba SEMUA server di resolusi yang sama (urutan resChangeOrder:
      // Mega di grup yang ditap tetap paling akhir; Mega resolusi lain cuma
      // fallback kalo grup ditap nggak punya non-Mega) — server pertama per
      // chip bisa aja mati total buat episode ini (probe live: nimegami
      // BerkasDrive/FileDon/Pdrain 500 semua, Blogger sehat), jadi satu
      // kegagalan ≠ resolusi ini gagal. Pola sama kayak playEp yang nyoba
      // tiap opsi sampe satu yang stream.
      // Kalo grup yang di-tap abis semua (mis. School Days 480p/360p cuma
      // punya satu server BerkasDrive yang mati), JANGAN langsung error —
      // lanjut nyoba resolusi lain (highest-first, urutan resOpts) sampe
      // satu yang stream. Error cuma kalo SEMUA opsi episode ini gagal.
      const candidates = resOpts?.length ? resChangeOrder(resOpts, opt.label) : [opt]
      let lastErr = 'Gagal ganti resolusi.'
      for (const c of candidates) {
        try {
          setMegaActive(isMegaOpt(c))
          if (!isMegaOpt(c)) setMegaPct(null)
          const r = await api.play(c.url, c.label)
          // Mega pending: poll persen buffering-nya, stream LAMA tetap jalan
          // sampe buffer baru ready — baru swap (jangan matiin video lama
          // buat nunggu Mega yang bisa 100MB).
          let streamUrl: string | null | undefined = r.stream
          if (r.pending && r.sid != null) {
            megaSidRef.current = r.sid
            megaAbortRef.current = false
            const t0 = Date.now()
            streamUrl = null
            while (Date.now() - t0 < 120000) {
              if (megaAbortRef.current) throw new Error('dibatalkan')
              try {
                const p = await api.megaProgress(r.sid)
                setMegaPct(typeof p.pct === 'number' ? Math.min(100, Math.max(0, p.pct)) : null)
                if (p.ready) { streamUrl = `/api/mega-stream/${r.sid}`; break }
                if (p.done) throw new Error(p.error || 'buffering Mega gagal')
              } catch (e) {
                if (megaAbortRef.current) throw e
                if (Date.now() - t0 >= 120000) throw e
              }
              await new Promise(res => setTimeout(res, 500))
            }
            if (!streamUrl) throw new Error('Timeout buffering Mega stream.')
          }
          if (!streamUrl) { lastErr = r.error || lastErr; continue }
          const next = streamUrl.startsWith('http') ? streamUrl : (await resolveBase()) + streamUrl
          if (next === stream) return // resolusi yang sama persis — ga perlu swap
          // Baca posisi live DULUAN (player lama masih jalan), baru swap.
          // playEpFor yang nunggu readyToPlay dari nonce baru — kalo stream
          // ini mati di player, VideoCore lapor error dan seekTo ga kepakai
          // (stream lama udah keganti sih — ponytail: swap optimistik,
          // player error berikutnya masuk resErr buat kandidat berikutnya).
          const p = playerRef.current
          const live = livePosRef.current
          const sec = p?.currentTime || live?.sec || 0
          const playing = p ? p.playing : (live?.playing ?? true)
          const nonce = ++streamNonceRef.current
          setStreamNonce(nonce)
          setCurRes(c.label)
          setMegaActive(isMegaOpt(c))
          // ponytail: seek nonce HARUS sama dengan streamNonce — dulu dipake
          // Date.now(), VideoCore cocokkan target.nonce !== streamNonce ->
          // seek ga pernah jalan, stream baru mulai dari 0.
          setSeekTo({ sec, playing, nonce })
          setStream(next)
          noteResUsed(c.label)
          return
        } catch (e) {
          if (megaSidRef.current != null) { void api.megaCancel(megaSidRef.current); megaSidRef.current = null }
          lastErr = eMsg(e)
        }
      }
      setResErr(lastErr)
    } finally { setResBusy(false) }
  }

  if (!fontsLoaded) return null

  return (
    <View style={s.app}>
      {Platform.OS !== 'web' && <StatusBar style={C.statusBar} />}
      <AmbientGlow />

      <Topbar query={query} setQuery={setQuery} onSubmit={submit} onHome={goHome} themeName={themeName} onToggleTheme={toggleTheme}
              updateAvailable={!!updateBadge} onUpdateBadge={() => setUpdateOpen(true)} />

      {desktop && (view === 'home' || view === 'list' || view === 'history') && (
        <DesktopTabs view={view} homeTab={homeTab} onSwitchTab={switchTab}
                     onPage={v => { if (v === 'home') goHome(); else { setView(v); scrollTop() } }} />
      )}

      {view === 'list' ? (
        <View style={{ flex: 1, paddingHorizontal: 20, paddingTop: 12, paddingBottom: 16 }}>
          <AlphaGrid onPick={pickAnime} />
        </View>
      ) : view === 'history' ? (
        <View style={{ flex: 1, paddingHorizontal: 20, paddingTop: 12, paddingBottom: 16 }}>
          <HistoryView onPickContinue={pickContinue} onOpenAnime={openFromHistory} />
        </View>
      ) : (
      <ScrollView ref={scrollRef} style={s.scroll} keyboardShouldPersistTaps="handled"
                  showsVerticalScrollIndicator={false}
                  onScroll={e => { scrollYRef.current = e.nativeEvent.contentOffset.y }}
                  scrollEventThrottle={16}
                  onContentSizeChange={() => {
                    const y = restoreScrollRef.current
                    if (y != null && view === 'home') {
                      restoreScrollRef.current = null
                      scrollRef.current?.scrollTo({ y, animated: false })
                      scrollYRef.current = y
                    }
                  }}>
        {view === 'home' && (
          <HomeView hero={hero} seasonal={seasonal} latest={latest}
                    continueItems={continueItems} onContinuePick={pickContinue}
                    genres={genres} genre={genre} onGenrePick={pickGenre}
                    genreItems={genreItems} genreLoading={genreLoading}
                    results={results} searching={searching} query={query}
                    homeTab={homeTab} onSwitchTab={switchTab}
                    onPick={pickAnime} scrollRef={scrollRef} />
        )}
        {view === 'anime' && anime && (
          <AnimeView anime={anime}
                     onPlayEp={playEp}
                     onLoadMoreEpisodes={loadMoreEpisodes}
                     epLoadingMore={epLoadingMore}
                     onBack={goBackOrigin} />
        )}
        {view === 'player' && (
          <PlayerView stream={stream} streamNonce={streamNonce} error={streamError} onBack={() => setView('anime')}
                      episodes={anime?.episodes || []} currentEpIdx={currentEpIdx} onPlayEp={playEp}
                      progressCtx={progressCtx}
                      seekTo={seekTo} playerRef={playerRef} livePosRef={livePosRef}
                      resOpts={resOpts} curRes={curRes} resBusy={resBusy} resErr={resErr} megaActive={megaActive} megaPct={megaPct}
                      onLoadResOpts={loadResOpts} onChangeRes={changeRes}
                      onPlayerReady={(n) => { playerReadyRef.current = Math.max(playerReadyRef.current, n) }}
                      onPlayerError={(n, msg) => { playerErrRef.current = { nonce: n, msg } }} />
        )}
        {view === 'home' && <Footer onJump={label => switchTab(label === 'latest' ? 'terbaru' : label === 'season' ? 'musim' : 'beranda')} onNavigate={setView} />}
      </ScrollView>
      )}

      {!desktop && (view === 'home' || view === 'list' || view === 'history') && (
        <BottomNav view={view} onNav={v => { if (v === 'home') goHome(); else { setView(v); scrollTop() } }} />
      )}

      {!!error && (
        <View style={[s.toast, s.errorToast]}>
          <Text style={s.toastText} numberOfLines={2}>{error}</Text>
          <Pressable style={s.iconBtn} onPress={() => setError(null)} hitSlop={8}>
            <Ic.x color={C.fgDim} size={16} />
          </Pressable>
        </View>
      )}
      {!!busy && (
        <View style={s.toast}>
          <Spinner />
          <Text style={s.toastText} numberOfLines={2}>{busy}</Text>
        </View>
      )}

      {cands && (
        <Modal visible transparent animationType="fade" onRequestClose={() => setCands(null)}>
          <Pressable style={s.modalOverlay} onPress={() => setCands(null)}>
            <Pressable style={s.modalCard} onPress={() => {}}>
              <View style={s.optsHead}>
                <Text style={s.optsTitle} numberOfLines={1}>Pilih judul yang sesuai</Text>
                <Pressable style={s.iconBtn} onPress={() => setCands(null)} hitSlop={8} accessibilityLabel="Tutup">
                  <Ic.x color={C.fgDim} size={16} />
                </Pressable>
              </View>
              <ScrollView showsVerticalScrollIndicator={false}>
                {!cands.length && <Text style={[s.hint, { textAlign: 'center', paddingVertical: 12 }]}>Belum ada di provider. Coba judul lain atau nanti lagi.</Text>}
                {cands.map((c, i) => (
                  <Pressable key={i} style={({ pressed }) => [s.ep, pressed && { backgroundColor: C.card2 }]}
                             onPress={() => { setCands(null); openDetail(null, c[0], c[2]) }}>
                    <Text style={s.epNum}>{c[0]}</Text>
                    <Text style={s.epTitle} numberOfLines={1}>{c[1]}</Text>
                    <Ic.chev color={C.muted} size={16} />
                  </Pressable>
                ))}
              </ScrollView>
            </Pressable>
          </Pressable>
        </Modal>
      )}

      <JobToasts />

      {updateInfo && updateOpen && (
        <UpdateModal info={updateInfo} job={updateJob}
                     onJob={setUpdateJob}
                     onClose={() => { setUpdateOpen(false); setUpdateJob(null) }} />
      )}
    </View>
  )
}

// catch clause di TS strict = unknown; fetch error selalu Error
const eMsg = (e: unknown) => (e instanceof Error ? e.message : String(e))

/* ── Header ─────────────────────────────────────────────── */

interface TopbarProps {
  query: string
  setQuery: (v: string) => void
  onSubmit: () => void
  onHome: () => void
  themeName: ThemeName
  onToggleTheme: () => void
  updateAvailable?: boolean
  onUpdateBadge?: () => void
}

// ponystail: padding atas status bar — StatusBar.currentHeight cuma reliable di Android
const ANDROID_SB_TOP = Platform.OS === 'android' ? (RNStatusBar.currentHeight ?? 24) : 0

function Topbar({ query, setQuery, onSubmit, onHome, themeName, onToggleTheme, updateAvailable, onUpdateBadge }: TopbarProps) {
  const { C, s } = useTheme()
  const { desktop, width } = useBrk()
  // Badge "(update tersedia)" di kanan tulisan logo — klik → modal update
  // nongol lagi. Tetep nempel walau modal abis ditutup ("nanti aja").
  const badge = !!updateAvailable && (
    <Pressable onPress={onUpdateBadge} hitSlop={8} accessibilityLabel="Update tersedia, ketuk untuk melihat">
      <Text style={s.updateBadge}>(update tersedia)</Text>
    </Pressable>
  )
  const themeBtn = (
    <Pressable style={s.iconBtn} onPress={onToggleTheme} hitSlop={8}
               accessibilityLabel={themeName === 'dark' ? 'Aktifkan mode terang' : 'Aktifkan mode gelap'}>
      {themeName === 'dark' ? <Ic.sun color={C.fgDim} size={18} /> : <Ic.moon color={C.fgDim} size={18} />}
    </Pressable>
  )
  if (desktop) {
    // Layout desktop: satu baris 64px — logo | search (flex, max 360, kanan) | toggle tema
    return (
      <View style={[s.topbar, { paddingTop: ANDROID_SB_TOP, paddingVertical: 0 }]}>
        <View style={s.topbarInner}>
          <LogoButton onPress={onHome} />
          {badge}
          <SearchBox query={query} setQuery={setQuery} onSubmit={onSubmit}
                     style={{ flex: 1, maxWidth: 360, marginLeft: 'auto' }} />
          {themeBtn}
        </View>
      </View>
    )
  }
  // Layout mobile: 2 baris — logo+home / search
  return (
    <View style={[s.topbar, { paddingTop: ANDROID_SB_TOP + 10 }]}>
      <View style={s.topbarRow}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
          <LogoButton onPress={onHome} />
          {badge}
        </View>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 4 }}>
          {themeBtn}
          {width <= 480 && (
            <Pressable style={s.iconBtn} onPress={onHome} hitSlop={8} accessibilityLabel="Beranda">
              <Ic.home color={C.fgDim} size={18} />
            </Pressable>
          )}
        </View>
      </View>
      <SearchBox query={query} setQuery={setQuery} onSubmit={onSubmit} />
    </View>
  )
}

interface BottomNavProps { view: ViewName; onNav: (v: ViewName) => void }

function BottomNav({ view, onNav }: BottomNavProps) {
  const { C, s } = useTheme()
  const items = [
    { k: 'home' as const, label: 'Beranda', Icon: Ic.home },
    { k: 'list' as const, label: 'Daftar', Icon: Ic.star },
    { k: 'history' as const, label: 'Riwayat', Icon: Ic.clock },
  ]
  return (
    <View style={s.bottomNav}>
      {items.map(({ k, label, Icon }) => {
        const on = view === k
        return (
          <Pressable key={k} style={s.bottomTab} onPress={() => onNav(k)}
                     accessibilityRole="tab" accessibilityState={{ selected: on }} accessibilityLabel={label}>
            <Icon color={on ? C.primary2 : C.muted} size={20} />
            <Text style={on ? s.bottomTabTextOn : s.bottomTabText}>{label}</Text>
          </Pressable>
        )
      })}
    </View>
  )
}

function HomeSubTabs({ active, onPick }: { active: HomeTab; onPick: (t: HomeTab) => void }) {
  const { C, s } = useTheme()
  const tabs: [HomeTab, string][] = [['beranda', 'Beranda'], ['terbaru', 'Terbaru'], ['musim', 'Musim Ini']]
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} style={s.subTabs}>
      <View style={s.tabsInner}>
        {tabs.map(([k, label]) => (
          <Pressable key={k} onPress={() => onPick(k)} style={s.tab}
                     accessibilityRole="tab" accessibilityState={{ selected: active === k }}>
            {active === k && <LinearGradient colors={[C.primary, C.primaryV2]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={s.tabFill} />}
            <Text style={active === k ? s.tabOnText : s.tabText}>{label}</Text>
          </Pressable>
        ))}
      </View>
    </ScrollView>
  )
}

interface DesktopTabsProps {
  view: ViewName
  homeTab: HomeTab
  onSwitchTab: (t: HomeTab) => void
  onPage: (v: ViewName) => void
}

function DesktopTabs({ view, homeTab, onSwitchTab, onPage }: DesktopTabsProps) {
  const { C, s } = useTheme()
  const homeTabs: [HomeTab, string][] = [['beranda', 'Beranda'], ['terbaru', 'Terbaru'], ['musim', 'Musim Ini']]
  const seg = (label: string, on: boolean, onPress: () => void) => (
    <Pressable key={label} onPress={onPress} style={s.tab}
               accessibilityRole="tab" accessibilityState={{ selected: on }}>
      {on && <LinearGradient colors={[C.primary, C.primaryV2]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={s.tabFill} />}
      <Text style={on ? s.tabOnText : s.tabText}>{label}</Text>
    </Pressable>
  )
  return (
    <View style={{ borderBottomWidth: 1, borderBottomColor: C.border }}>
      <View style={[s.wrap, { flexDirection: 'row', alignItems: 'center', paddingVertical: 10 }]}>
        <View style={s.tabsInner}>
          {homeTabs.map(([k, label]) => seg(label, view === 'home' && homeTab === k, () => onSwitchTab(k)))}
          {seg('Daftar Anime', view === 'list', () => onPage('list'))}
          {seg('Riwayat Nonton', view === 'history', () => onPage('history'))}
        </View>
      </View>
    </View>
  )
}

function LogoButton({ onPress }: { onPress: () => void }) {
  const { C, s } = useTheme()
  return (
    <Pressable style={s.logo} onPress={onPress} hitSlop={8}>
      <LinearGradient colors={[C.primary, C.accent]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={s.logoMark}>
        <Ic.playLg color={C.white} size={20} />
      </LinearGradient>
      <View style={{ flexDirection: 'row', alignItems: 'flex-end' }}>
        <Text style={s.logoText}>VART</Text>
        <GradText style={s.logoText} size={18} width={60}>ANIME</GradText>
      </View>
    </Pressable>
  )
}

interface SearchBoxProps {
  query: string
  setQuery: (v: string) => void
  onSubmit: () => void
  style?: StyleProp<ViewStyle>
}

function SearchBox({ query, setQuery, onSubmit, style }: SearchBoxProps) {
  const { C, s } = useTheme()
  return (
    <View style={[s.searchBox, style]}>
      <TextInput value={query} onChangeText={setQuery} placeholder="Cari anime…"
                 placeholderTextColor={C.muted} style={s.searchInput}
                 returnKeyType="search" onSubmitEditing={onSubmit} />
      <Pressable style={s.searchBtn} onPress={onSubmit} accessibilityLabel="Cari" hitSlop={6}>
        <Ic.search color={C.fgDim} size={18} />
      </Pressable>
    </View>
  )
}

/* ── Home ───────────────────────────────────────────────── */

// Format detik -> "12:34" (atau "1:02:03" buat video panjang).
const fmtClock = (sec: number) => {
  const t = Math.max(0, Math.floor(sec || 0))
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s2 = t % 60
  const mm = h > 0 ? String(m).padStart(2, '0') : String(m)
  return h > 0 ? `${h}:${mm}:${String(s2).padStart(2, '0')}` : `${mm}:${String(s2).padStart(2, '0')}`
}

// Grid sizing bareng HomeView + AlphaGrid (dulu formula duplikat di dua tempat).
// Mobile (<=480): 3 kolom — HP 390 -> cw 350, gap 10 -> kartu 110px; HP 360 -> 100px.
function gridLayout(width: number) {
  // padding wrap asli (wrapPad) — jangan asumsi 40px fixed, lihat styles.ts.
  // cardW di-floor: total 3 kartu + 2 gap nggak boleh > cw (selisih subpixel = wrap).
  const desktop = width >= BRK
  const cw = Math.min(width, 1200) - 2 * wrapPad(width, desktop)
  const gap = width <= 480 ? 10 : 18
  const min = width <= 480 ? 100 : 160
  const cols = width <= 480 ? (cw >= 300 ? 3 : 2) : Math.max(2, Math.floor((cw + gap) / (min + gap)))
  return { cw, gap, cols, cardW: Math.floor((cw - gap * (cols - 1)) / cols) }
}

interface HomeViewProps {
  hero: Item[]
  seasonal: Item[]
  latest: Item[] | null
  continueItems: import('./src/api').ContinueItem[]
  onContinuePick: (it: import('./src/api').ContinueItem) => void
  genres: string[]
  genre: string
  onGenrePick: (g: string) => void
  genreItems: Item[] | null
  genreLoading: boolean
  results: Item[] | null
  searching: boolean
  query: string
  homeTab: HomeTab
  onSwitchTab: (t: HomeTab) => void
  onPick: (item: Item) => void
  scrollRef: RefObject<ScrollView | null>
}

function HomeView({ hero, seasonal, latest, continueItems, onContinuePick, genres, genre, onGenrePick, genreItems, genreLoading, results, searching, query, homeTab, onSwitchTab, onPick, scrollRef }: HomeViewProps) {
  const { C, s } = useTheme()
  const { desktop, width } = useBrk()
  // grid + rail sizing bareng: mobile kartu 110px/115px, desktop tetap 165px rail
  const { gap, cardW: gridW } = gridLayout(width)
  const gridCard = { width: gridW }
  const gridStyle = [s.grid, { columnGap: gap, rowGap: gap }]
  const railW = desktop ? 165 : Math.min(180, Math.max(96, width * 0.29))
  const railStep = desktop ? 183 : Math.round(railW + 18)

  if (searching) {
    return (
      <View style={[s.wrap, s.pagePad]}>
        <View style={[s.hintCenter, { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8 }]}>
          <Spinner />
          <Text style={[s.hint, { textAlign: 'center' }]}>Mencari…</Text>
        </View>
      </View>
    )
  }

  if (results) {
    return (
      <View style={[s.wrap, s.pagePad]}>
        <SectionTitle icon={<Ic.search color={C.primary2} />}>Hasil untuk “{query}”</SectionTitle>
        {results.length === 0
          ? <Text style={[s.hint, s.hintCenter, { textAlign: 'center' }]}>Tidak ada hasil. Coba judul lain.</Text>
          : (
            <View style={gridStyle}>
              {results.map((it, i) => <Card key={it.id} item={it} i={i} onPick={onPick} style={{ width: gridCard.width }} meta={it.score ? `★ ${it.score}` : ''} />)}
            </View>
          )}
      </View>
    )
  }

  // Skeleton grid buat tab Terbaru/Musim selagi data belum datang.
  const skeletonGrid = (
    <View style={gridStyle} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {Array.from({ length: 9 }, (_, i) => (
        <View key={i} style={{ width: gridCard.width }}>
          <Shimmer><View style={s.skeletonPoster} /></Shimmer>
          <Shimmer delay={i * 60}><View style={s.skeletonLine} /></Shimmer>
          <Shimmer delay={i * 60}><View style={[s.skeletonLine, s.skeletonLineShort]} /></Shimmer>
        </View>
      ))}
    </View>
  )
  const scoreMeta = (it: Item) => `${it.score ? '★ ' + it.score : ''}${it.year ? ' · ' + it.year : ''}`

  if (homeTab === 'terbaru') {
    return (
      <View style={[s.wrap, s.pagePad]}>
        {!desktop && <HomeSubTabs active={homeTab} onPick={onSwitchTab} />}
        <SectionTitle icon={<Ic.clock color={C.primary2} />}>Rilis Terbaru</SectionTitle>
        {genres.length > 1 && <GenreChips genres={genres} active={genre} onPick={onGenrePick} />}
        {genreLoading ? (
          <View style={[s.hintCenter, { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8 }]}>
            <Spinner />
            <Text style={[s.hint, { textAlign: 'center' }]}>Memuat genre…</Text>
          </View>
        ) : genre !== 'Semua' && genreItems ? (
          genreItems.length === 0
            ? <Text style={[s.hint, s.hintCenter, { textAlign: 'center' }]}>Tidak ada judul untuk genre ini.</Text>
            : (
              <View style={gridStyle}>
                {genreItems.map((it, i) => <Card key={it.id} item={it} i={i} onPick={onPick} style={{ width: gridCard.width }} meta={scoreMeta(it)} />)}
              </View>
            )
        ) : !latest ? skeletonGrid : latest.length === 0 ? (
          <Text style={[s.hint, s.hintCenter, { textAlign: 'center' }]}>Belum ada rilis terbaru.</Text>
        ) : (
          <View style={gridStyle}>
            {latest.map((it, i) => <Card key={it.url} item={it} i={i} onPick={onPick} style={{ width: gridCard.width }} meta={scoreMeta(it)} />)}
          </View>
        )}
      </View>
    )
  }

  if (homeTab === 'musim') {
    return (
      <View style={[s.wrap, s.pagePad]}>
        {!desktop && <HomeSubTabs active={homeTab} onPick={onSwitchTab} />}
        <SectionTitle icon={<Ic.flame color={C.primary2} />}>Musim Ini</SectionTitle>
        {!seasonal.length ? skeletonGrid : (
          <View style={gridStyle}>
            {seasonal.map((it, i) => <Card key={it.id} item={it} i={i} onPick={onPick} style={{ width: gridCard.width }} meta={scoreMeta(it)} />)}
          </View>
        )}
      </View>
    )
  }

  // Beranda: hero + lanjutkan nonton + preview rilis terbaru tipis.
  return (
    <>
      {hero.length > 0 && <Hero items={hero} onPick={onPick} />}

      <View style={[s.wrap, s.pagePad]}>
        {!desktop && <HomeSubTabs active={homeTab} onPick={onSwitchTab} />}
        {continueItems.length > 0 && (
          <Rail title="Lanjutkan Nonton" icon={<Ic.clock color={C.primary2} />} step={railStep}>
            {continueItems.map(c => (
              <Card
                key={c.series_id}
                item={{ title: c.title, image: c.image, image_full: c.image, url: c.series_url }}
                style={{ width: railW }}
                sub={`${c.ep_title} · ${fmtClock(c.position_sec)}`}
                meta={c.duration_sec > 0 ? `Sisa ${fmtClock(Math.max(0, c.duration_sec - c.position_sec))}` : ''}
                progress={{ position: c.position_sec, duration: c.duration_sec }}
                onPick={() => onContinuePick(c)}
              />
            ))}
          </Rail>
        )}

        <View style={{ marginTop: continueItems.length ? 56 : 0 }}>
          <Rail title="Rilis Terbaru" icon={<Ic.clock color={C.primary2} />} step={railStep}>
            {!latest
              ? <SkeletonRail n={8} cardW={railW} />
              : latest.slice(0, 8).map((it, i) => <Card key={it.url} item={it} i={i} onPick={onPick} style={{ width: railW }} />)}
          </Rail>
          {!!latest?.length && (
            <Pressable onPress={() => onSwitchTab('terbaru')} style={[s.hintCenter, { paddingVertical: 16 }]}>
              <Text style={[s.hint, { color: C.primary2, textAlign: 'center' }]}>Lihat Semua →</Text>
            </Pressable>
          )}
        </View>
      </View>
    </>
  )
}

interface RailProps {
  title: string
  icon: ReactNode
  toolbar?: ReactNode
  children: ReactNode
  step?: number
}

function Rail({ title, icon, toolbar, children, step: stepProp }: RailProps) {
  const { s } = useTheme()
  const { desktop } = useBrk()
  const scroll = useRef<ScrollView>(null)
  const xRef = useRef(0)
  const [canLeft, setCanLeft] = useState(false)
  const [canRight, setCanRight] = useState(true)
  const step = stepProp ?? 200

  const evalArrows = (e: NativeSyntheticEvent<NativeScrollEvent>) => {
    const x = e.nativeEvent.contentOffset.x
    const mw = e.nativeEvent.layoutMeasurement.width
    const cw = e.nativeEvent.contentSize.width
    xRef.current = x
    setCanLeft(x > 4)
    setCanRight(x < cw - mw - 4)
  }
  const go = (d: number) => scroll.current?.scrollTo({ x: Math.max(0, xRef.current + d * step), animated: true })

  return (
    <View>
      <View style={s.sectionHead}>
        <SectionTitle icon={icon}>{title}</SectionTitle>
        {desktop && (
          <View style={{ flexDirection: 'row', gap: 8 }}>
            <Pressable style={[s.railBtn, !canLeft && s.railBtnDisabled]} onPress={() => go(-1)}
                       disabled={!canLeft} accessibilityLabel={`Geser ${title} ke kiri`}>
              <Text style={s.railBtnText}>‹</Text>
            </Pressable>
            <Pressable style={[s.railBtn, !canRight && s.railBtnDisabled]} onPress={() => go(1)}
                       disabled={!canRight} accessibilityLabel={`Geser ${title} ke kanan`}>
              <Text style={s.railBtnText}>›</Text>
            </Pressable>
          </View>
        )}
      </View>
      {toolbar}
      <ScrollView horizontal showsHorizontalScrollIndicator={false} ref={scroll} onScroll={evalArrows}
                  scrollEventThrottle={64}
                  contentContainerStyle={s.rail} snapToInterval={step} snapToAlignment="start"
                  decelerationRate="fast">
        {children}
      </ScrollView>
    </View>
  )
}

interface HeroProps {
  items: Item[]
  onPick: (item: Item) => void
}

function Hero({ items, onPick }: HeroProps) {
  const { C, s } = useTheme()
  const { desktop, width } = useBrk()
  const [idx, setIdx] = useState(0)
  const slides = items.slice(0, 6)
  const n = slides.length
  const it = slides[idx]
  const scale = useRef(new Animated.Value(1.06)).current
  const fill = useRef(new Animated.Value(0)).current
  const [coverHovered, setCoverHovered] = useState(false)
  // Ukuran hero proporsional thd lebar layar (mobile: cover ~26% viewport,
  // judul ~7.5% viewport) — bukan fixed pixel. Desktop tetap clamp web lama.
  const titleSize = desktop
    ? Math.min(57.6, Math.max(35.2, width * 0.055))
    : Math.min(40, Math.max(24, width * 0.075))
  const coverW = desktop
    ? Math.min(230, Math.max(150, width * 0.22))
    : Math.min(180, Math.max(96, width * 0.26))
  const gap = Math.min(56, Math.max(20, width * 0.04))

  useEffect(() => {
    if (n < 2) return
    const t = setInterval(() => setIdx(i => (i + 1) % n), HERO_MS)
    return () => clearInterval(t)
  }, [n])

  useEffect(() => {
    if (!it) return
    scale.setValue(1.06); fill.setValue(0)
    Animated.timing(scale, { toValue: 1, duration: 8000, useNativeDriver: Platform.OS !== 'web' }).start()
    Animated.timing(fill, { toValue: 1, duration: HERO_MS, useNativeDriver: Platform.OS !== 'web' }).start()
    const next = slides[(idx + 1) % n]
    const nxt = next?.image_full || next?.image
    if (nxt) Image.prefetch(nxt)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [idx])

  if (!it) return null

  return (
    <View style={[s.hero, desktop && { minHeight: 560 }]}>
      <View style={s.heroBackdrop}>
        <Animated.View style={{ flex: 1, transform: [{ scale }] }}>
          <HeroImg it={it} style={s.heroBg} />
        </Animated.View>
        <LinearGradient colors={[C.heroVeil, C.heroVeilMid, C.heroVeilFar]}
                        locations={[0, 0.45, 1]} start={{ x: 0, y: 0.5 }} end={{ x: 1, y: 0.5 }} style={s.heroVeilH} />
        <LinearGradient colors={['transparent', C.bg]} locations={[0.35, 1]}
                        start={{ x: 0, y: 0 }} end={{ x: 0, y: 1 }} style={s.heroVeilV} />
      </View>

      <View style={[s.heroContent, { gap }]}>
        <View style={s.heroText}>
          <View style={s.heroChip}>
            <View style={s.heroChipDot} />
            <Text style={s.heroChipText}>{it.score ? `★ ${it.score}` : 'AniList'}</Text>
          </View>
          <Text style={[s.heroTitle, { fontSize: titleSize, lineHeight: Math.round(titleSize * 1.08) }]} numberOfLines={2}>{it.title}</Text>
          {!!it.synopsis && <Text style={[s.heroSynopsis, desktop && { maxWidth: 364 }]} numberOfLines={3}>{it.synopsis}</Text>}
          <View style={s.heroActions}>
            <Btn primary onPress={() => onPick(it)} icon={<Ic.playLg color={C.white} size={20} />}>
              Lihat Detail
            </Btn>
            {!!it.ep && desktop && (
              <Btn ghost onPress={() => onPick(it)} icon={<Ic.clock color={C.fg} size={18} />}>
                Episode {it.ep}
              </Btn>
            )}
          </View>
        </View>
        <View onPointerEnter={() => setCoverHovered(true)} onPointerLeave={() => setCoverHovered(false)} style={{ width: coverW }}>
          <Image source={{ uri: it.image_full || it.image }} contentFit="cover"
                 transition={300} blurRadius={it.blur_cover && !coverHovered ? 18 : 0} style={[s.heroCover, { width: coverW }, desktop && { borderColor: C.borderGlow }]} />
        </View>
      </View>

      {n > 1 && (
        <>
          {desktop && (
            <>
              <Pressable style={[s.heroArrow, s.heroArrowLeft]} onPress={() => setIdx(idx => (idx - 1 + n) % n)}
                         accessibilityLabel="Slide sebelumnya">
                <Text style={s.heroArrowText}>‹</Text>
              </Pressable>
              <Pressable style={[s.heroArrow, s.heroArrowRight]} onPress={() => setIdx(idx => (idx + 1) % n)}
                         accessibilityLabel="Slide berikutnya">
                <Text style={s.heroArrowText}>›</Text>
              </Pressable>
            </>
          )}
          <View style={s.heroSegs} accessibilityRole="tablist" accessibilityLabel="Navigasi slide">
            {slides.map((slide, i) => (
              <Pressable key={i} style={[s.heroSeg, i === idx && { backgroundColor: C.heroSegOn }]}
                         onPress={() => setIdx(i)} accessibilityLabel={`Slide ${i + 1}: ${slide.title}`}>
                {i === idx && (
                  <Animated.View key={`f${idx}`} style={[s.heroSegFill, { transform: [{ scaleX: fill }], transformOrigin: 'left' }]}>
                    <LinearGradient colors={[C.primary2, C.accent]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 0 }} style={StyleSheet.absoluteFill} />
                  </Animated.View>
                )}
              </Pressable>
            ))}
          </View>
        </>
      )}
    </View>
  )
}

interface HeroImgProps {
  it: Item
  style?: StyleProp<ViewStyle>
}

function HeroImg({ it, style }: HeroImgProps) {
  const { s } = useTheme()
  const [src, setSrc] = useState(it.image_full || it.image || '')
  useEffect(() => { setSrc(it.image_full || it.image || '') }, [it])
  if (!src) return null
  // Image style cuma terima ImageStyle; callers kirim ViewStyle (s.heroBg) — runtime sama
  return <Image source={{ uri: src }} contentFit="cover" blurRadius={28} transition={300} style={style as StyleProp<ImageStyle>} onError={() => setSrc('')} />
}

/* ── Cards & sections ───────────────────────────────────── */

interface SectionTitleProps {
  children: ReactNode
  icon?: ReactNode
}

function SectionTitle({ children, icon }: SectionTitleProps) {
  const { C, s } = useTheme()
  return (
    <View style={s.sectionTitleRow}>
      {icon && <View style={s.sectionIcon}>{icon}</View>}
      <Text style={s.sectionTitle}>{children}</Text>
      <LinearGradient colors={[C.border, 'transparent']} start={{ x: 0, y: 0 }} end={{ x: 1, y: 0 }} style={{ flex: 1, height: 1, marginLeft: 8 }} />
    </View>
  )
}

interface GenreChipsProps {
  genres: string[]
  active: string
  onPick: (g: string) => void
}

function GenreChips({ genres, active, onPick }: GenreChipsProps) {
  const { C, s } = useTheme()
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginTop: 16, marginBottom: 0, flexGrow: 0, flexShrink: 0 }}>
      <View style={s.chips}>
        {genres.map(g => (
          <Pressable key={g} onPress={() => onPick(g)} style={[s.chip, g === active && { boxShadow: '0 4px 16px rgba(2,132,199,0.4)' }]}
                     accessibilityRole="button" accessibilityState={{ selected: g === active }}>
            {g === active && (
              <LinearGradient colors={[C.primary, C.primaryV2]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={[StyleSheet.absoluteFill, Platform.OS === 'web' && { zIndex: -1 }]} />
            )}
            <Text style={g === active ? s.chipOnText : s.chipText}>{g}</Text>
          </Pressable>
        ))}
      </View>
    </ScrollView>
  )
}

/* ── Browse grid (sort options + infinite scroll) ──────── */

const SORT_MODES = [
  { key: 'popular',  label: 'Paling Populer' },
  { key: 'rating',   label: 'Rating Tertinggi' },
  { key: 'latest',   label: 'Terbaru' },
  { key: 'alpha',    label: 'A → Z' },
  { key: 'alpha_desc', label: 'Z → A' },
]

interface AlphaGridProps {
  onPick: (item: Item) => void
}

function AlphaGrid({ onPick }: AlphaGridProps) {
  const { C, s } = useTheme()
  const { width } = useBrk()
  const [sort, setSort] = useState('popular')
  const [items, setItems] = useState<Item[]>([])
  const [loading, setLoading] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)
  const [page, setPage] = useState(1)
  const [hasMore, setHasMore] = useState(true)
  const scrollRef2 = useRef<FlatList<Item>>(null)

  const PAGE_SIZE = 50

  // grid sizing bareng HomeView (gridLayout)
  const { gap, cardW, cols } = gridLayout(width)
  // ponytail: gap kolom FlatList numColumns WAJIB columnWrapperStyle — contentContainerStyle
  // (s.grid flexWrap) di-ignore FlatList, makanya kartu nempel. Row gap: marginBottom kartu.
  const cardStyle = useMemo(() => ({ width: cardW, marginBottom: gap }), [cardW, gap])

  // Reset on sort change
  useEffect(() => {
    let alive = true
    setItems([]); setLoading(true); setPage(1); setHasMore(true)
    api.discover('alpha', 'sort=' + sort + '&page=1')
      .then(r => { if (alive) { setItems(r.items ?? []); setHasMore((r.items?.length ?? 0) >= PAGE_SIZE) } })
      .catch(() => {})
      .finally(() => alive && setLoading(false))
    return () => { alive = false }
  }, [sort])

  // Pagination
  useEffect(() => {
    if (page <= 1) return
    let alive = true
    setLoadingMore(true)
    api.discover('alpha', 'sort=' + sort + '&page=' + page)
      .then(r => {
        if (!alive) return
        setItems(prev => [...prev, ...(r.items ?? [])])
        setHasMore((r.items?.length ?? 0) >= PAGE_SIZE)
      })
      .catch(() => {})
      .finally(() => alive && setLoadingMore(false))
    return () => { alive = false }
  }, [page])

  const loadMore = () => { if (hasMore && !loadingMore && !loading) setPage(p => p + 1) }

  const sortChips = (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0, flexShrink: 0 }}>
      <View style={[s.chips, { marginBottom: 8 }]}>
        {SORT_MODES.map(m => (
          <Pressable key={m.key} onPress={() => setSort(m.key)}
                     style={[s.chip, m.key === sort && { boxShadow: '0 4px 16px rgba(2,132,199,0.4)' }]}
                     accessibilityRole="button" accessibilityState={{ selected: m.key === sort }}>
            {m.key === sort && (
              <LinearGradient colors={[C.primary, C.primaryV2]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={[StyleSheet.absoluteFill, Platform.OS === 'web' && { zIndex: -1 }]} />
            )}
            <Text style={m.key === sort ? s.chipOnText : s.chipText}>{m.label}</Text>
          </Pressable>
        ))}
      </View>
    </ScrollView>
  )

  if (loading) {
    return (
      <View>
        <SectionTitle icon={<Ic.star color={C.primary2} />}>Daftar Anime</SectionTitle>
        {sortChips}
        <View style={[s.hintCenter, { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8 }]}>
          <Spinner />
          <Text style={[s.hint, { textAlign: 'center' }]}>Memuat…</Text>
        </View>
      </View>
    )
  }

  if (!items.length) {
    return (
      <View>
        <SectionTitle icon={<Ic.star color={C.primary2} />}>Daftar Anime</SectionTitle>
        {sortChips}
        <Text style={[s.hint, s.hintCenter]}>Tidak ada data.</Text>
      </View>
    )
  }

  // Full page: header outside scroll, chips+grid inside scroll
  return (
    <View style={{ flex: 1 }}>
      {/* Header: title in one row */}
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, marginBottom: 8 }}>
        <Ic.star color={C.primary2} size={18} />
        <Text style={s.sectionTitle}>Daftar Anime</Text>
      </View>
      {sortChips}
      <FlatList
        ref={scrollRef2}
        key={`cols-${cols}`}
        data={items}
        keyExtractor={(it, i) => it.id ?? it.url ?? String(i)}
        numColumns={cols}
        // ponytail: contentContainerStyle cuma padding (s.grid marginTop). columnGap di row
        // wrapper = gap antar kolom; marginBottom kartu = gap antar baris.
        columnWrapperStyle={{ gap }}
        contentContainerStyle={{ marginTop: 16, paddingBottom: 24 }}
        style={{ flex: 1 }}
        showsVerticalScrollIndicator={false}
        initialNumToRender={12}
        windowSize={7}
        removeClippedSubviews={Platform.OS !== 'web'}
        onEndReached={loadMore}
        onEndReachedThreshold={0.5}
        renderItem={({ item, index }) => (
          <Card item={item} i={index} onPick={onPick}
                style={cardStyle}
                meta={`${item.score ? '★ ' + item.score : ''}${item.year ? ' · ' + item.year : ''}`} />
        )}
        ListFooterComponent={loadingMore ? (
          <View style={[s.hintCenter, { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, paddingVertical: 24 }]}>
            <Spinner />
          </View>
        ) : null}
      />
    </View>
  )
}

interface CardProps {
  item: Item
  badge?: string
  sub?: string
  meta?: string
  i?: number
  onPick: (item: Item) => void
  style?: StyleProp<ViewStyle>
  progress?: { position: number; duration: number }
}

const Card = memo(function Card({ item, badge, sub, meta, i, onPick, style, progress }: CardProps) {
  const { C, s } = useTheme()
  const [hovered, setHovered] = useState(false)
  return (
    <Pressable style={({ pressed }) => [s.card, style, Platform.OS === 'web' && { transition: 'transform 0.2s ease' }, (pressed || hovered) && { transform: [{ scale: 0.97 }] }]}
               onPress={() => onPick(item)}
               onHoverIn={() => setHovered(true)} onHoverOut={() => setHovered(false)}>
      <View style={s.cardPoster}>
        <Poster item={item} blur={!!item.blur_cover && !hovered} />
        {badge && (
          <View style={s.epBadge}>
            <LinearGradient colors={[C.accent, C.accent2]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={[StyleSheet.absoluteFill, Platform.OS === 'web' && { zIndex: -1 }]} />
            <Text style={s.epBadgeText}>{badge}</Text>
          </View>
        )}
      </View>
      <View style={s.cardBody}>
        <Text style={s.cardTitle} numberOfLines={2}>{item.title}</Text>
        {sub ? <Text style={s.cardSub}>{sub}</Text> : null}
        {meta ? <Text style={s.cardMeta}>{meta}</Text> : null}
        {progress && progress.duration > 0 && (
          <View style={[s.bar, s.continueBar]}>
            <LinearGradient colors={[C.primary, C.accent]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 0 }}
                            style={[s.barFill, { width: `${Math.min(100, Math.max(0, (progress.position / progress.duration) * 100))}%` as `${number}%` }]} />
          </View>
        )}
      </View>
    </Pressable>
  )
})

interface SkeletonRailProps {
  n: number
  cardW?: number
}

function SkeletonRail({ n, cardW }: SkeletonRailProps) {
  const { s } = useTheme()
  return (
    <View style={[s.rail, { flexDirection: 'row' }]} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {Array.from({ length: n }, (_, i) => (
        <View key={i} style={cardW ? { width: cardW } : s.railCard}>
          <Shimmer><View style={s.skeletonPoster} /></Shimmer>
          <Shimmer delay={i * 60}><View style={s.skeletonLine} /></Shimmer>
          <Shimmer delay={i * 60}><View style={[s.skeletonLine, s.skeletonLineShort]} /></Shimmer>
        </View>
      ))}
    </View>
  )
}

interface PosterProps {
  item: Item
  style?: StyleProp<ViewStyle>
  children?: ReactNode
  blur?: boolean
}

const Poster = memo(function Poster({ item, style, children, blur }: PosterProps) {
  const { s } = useTheme()
  const img = item.image || ''
  if (img) {
    return (
      <View style={[s.poster, style]}>
        <Image source={{ uri: img }} contentFit="cover" transition={200} blurRadius={blur ? 18 : 0} style={StyleSheet.absoluteFill} />
        {children}
      </View>
    )
  }
  return (
    <Shimmer style={[s.poster, s.posterPlaceholder, style]}>
      <Text style={s.posterPhText}>{item.title.slice(0, 2)}</Text>
      {children}
    </Shimmer>
  )
})

/* ── Buttons ────────────────────────────────────────────── */

interface BtnProps {
  primary?: boolean
  play?: boolean
  ghost?: boolean
  small?: boolean
  disabled?: boolean
  onPress?: () => void
  icon?: ReactNode
  children: ReactNode
  style?: StyleProp<ViewStyle>
}

function Btn({ primary, play, ghost, small, disabled, onPress, icon, children, style }: BtnProps) {
  const { C, s } = useTheme()
  const grad = primary
    ? <LinearGradient colors={[C.primary, C.primaryV2]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={[StyleSheet.absoluteFill, Platform.OS === 'web' && { zIndex: -1 }]} />
    : play
      ? <LinearGradient colors={[C.accent, C.accent2]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={[StyleSheet.absoluteFill, Platform.OS === 'web' && { zIndex: -1 }]} />
      : null
  const textStyle = primary ? s.btnPrimaryText : play ? s.btnPlayText : s.btnGhostText
  return (
    <Pressable onPress={onPress} disabled={disabled}
               style={({ pressed }) => [
                 s.btn, small && s.btnSmall,
                 primary ? s.btnPrimary : play ? s.btnPlay : s.btnGhost,
                 Platform.OS === 'web' && { zIndex: 0 },
                 // RNW web-only CSS transition; RN ViewStyle gak punya `transition` — cast biar array style valid
                 Platform.OS === 'web' && ({ transition: 'transform 0.2s ease' } as unknown as ViewStyle),
                 disabled && s.btnDisabled,
                 pressed && { transform: [{ scale: 0.97 }] },
                 style,
               ]}>
      {grad}
      {icon}
      <Text style={[textStyle, small && s.btnTextSmall]}>{children}</Text>
    </Pressable>
  )
}

/* ── Anime detail ───────────────────────────────────────── */

interface AnimeViewProps {
  anime: AnimeState
  // Klik episode / Putar Episode 1 → playEp parent (auto-play, urutan
  // resolusi terakhir, try semua server). Ga ada modal pilih server lagi.
  onPlayEp: (idx: number) => void
  onBack: () => void
  // Lazy walk oploverz: muat halaman episode tengah berikutnya.
  onLoadMoreEpisodes?: () => void
  epLoadingMore?: boolean
}

function AnimeView({ anime, onPlayEp, onBack, onLoadMoreEpisodes, epLoadingMore }: AnimeViewProps) {
  const { C, s } = useTheme()
  const { desktop, width } = useBrk()
  const [detailHovered, setDetailHovered] = useState(false)
  const item = anime.item || ({} as Item)
  const { info, episodes, provider } = anime
  const title = info.title || item.title || ''
  // Filter ketik episode — cuma buat anime panjang (>24 eps). Kosong = semua.
  const [epQuery, setEpQuery] = useState('')
  const [epTab, setEpTab] = useState(0)
  useEffect(() => { setEpQuery(''); setEpTab(0) }, [anime.url]) // ganti anime → reset filter+tab
  const filteredEps = useMemo(() => filterEpisodes(episodes, epQuery), [episodes, epQuery])
  // Tab per 50 episode (index chunk, bukan nomor mentah): One Piece union
  // 1181 eps = 24 tab, nggak numpuk semua di 1 scroll. Filter ketik nyari
  // ke SELURUH range; pas ada query tabnya ngumpet (hasil filter lintas tab).
  const epWindows = useMemo(() => epTabWindows(episodes.length, 50), [episodes.length])
  const useTabs = episodes.length > 50
  const activeTab = Math.min(Math.max(epTab, 0), Math.max(0, epWindows.length - 1))
  const tabEps = useMemo(() => {
    if (!useTabs) return episodes.map((ep, i) => ({ ep, i }))
    const w = epWindows[activeTab]
    return w ? episodes.slice(w.start, w.end + 1).map((ep, k) => ({ ep, i: w.start + k })) : []
  }, [episodes, useTabs, epWindows, activeTab])
  const searching = epQuery.trim() !== ''
  // Filter muncul kalo yang KE-LOAD >24 ATAU totalnya panjang (oploverz lazy:
  // baru 20 ke-load dari 1180 — gate lama `>24` bikin filter ngumpet di One Piece).
  // Halaman oploverz 10 eps/halaman → >24 eps ≈ >2 halaman.
  const showEpFilter = episodes.length > 24 || (anime.epPagesTotal ?? 0) > 2
  // Badge riwayat: ep_index -> progress tersimpan (null = belum pernah).
  const [epProg, setEpProg] = useState<Map<number, import('./src/api').EpisodeProgress>>(new Map())
  useEffect(() => {
    let alive = true
    api.historyDetailByKey(provider, anime.url)
      .then(r => {
        if (!alive) return
        setEpProg(new Map(r.episodes.map(e => [e.ep_index, e])))
      }).catch(() => {})
    return () => { alive = false }
  }, [provider, anime.url])

  return (
    <View style={[s.wrap, s.pagePad]}>
      <Btn ghost style={s.back} onPress={onBack} icon={<Ic.back color={C.fg} size={18} />}>Kembali</Btn>

      <View style={[s.detailHero, desktop ? { flexDirection: 'row', alignItems: 'flex-start' } : { flexDirection: 'column' }]}>
        <LinearGradient colors={[C.card, C.bg2]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={[StyleSheet.absoluteFill, Platform.OS === 'web' && { zIndex: -1 }]} />
        <View style={[s.detailPosterWrap, desktop && { width: 220, alignItems: 'flex-start' }]}>
          <View style={[s.detailPoster, s.detailPosterPh, desktop && { width: 220, height: 330 }]}>
            {(item.image_full || item.image || info.image)
              ? <View onPointerEnter={() => setDetailHovered(true)} onPointerLeave={() => setDetailHovered(false)} style={StyleSheet.absoluteFill}>
                  <Image source={{ uri: item.image_full || item.image || info.image }} contentFit="cover" transition={300} blurRadius={item.blur_cover && !detailHovered ? 18 : 0} style={StyleSheet.absoluteFill} />
                </View>
              : <Text style={s.detailPhText}>{title.slice(0, 2)}</Text>}
          </View>
        </View>
        <View style={{ flex: 1 }}>
          <View style={s.heroChip}><View style={s.heroChipDot} /><Text style={s.heroChipText}>{provider}</Text></View>
          <Text style={[s.detailTitle, { fontSize: Math.min(38.4, Math.max(25.6, width * 0.035)), lineHeight: Math.round(Math.min(38.4, Math.max(25.6, width * 0.035)) * 1.5) }]}>{title}</Text>
          <Text style={s.detailSynopsis}>{item.synopsis || info.synopsis || '—'}</Text>
          <View style={s.detailMeta}>
            <View style={s.pill}><Text style={s.pillText}>{episodes.length} episode</Text></View>
            {(item.genres || item.genre || []).map(g => <View key={g} style={s.pill}><Text style={s.pillText}>{g}</Text></View>)}
            {!!item.score && <View style={s.pill}><Text style={s.pillText}>★ {item.score}</Text></View>}
            {!!item.year && <View style={s.pill}><Text style={s.pillText}>{item.year}</Text></View>}
          </View>
          <View style={s.detailActions}>
            <Btn primary disabled={!episodes.length} onPress={() => episodes[0] && onPlayEp(0)}
                 icon={<Ic.playLg color={C.white} size={20} />}>Putar Episode 1</Btn>
            <Btn ghost onPress={onBack} icon={<Ic.home color={C.fg} size={18} />}>Beranda</Btn>
          </View>
        </View>
      </View>

      <SectionTitle>Episode</SectionTitle>
      {showEpFilter && (
        <View style={[s.searchBox, s.epFilterBox]}>
          <Ic.search color={C.muted} size={16} />
          <TextInput value={epQuery} onChangeText={t => setEpQuery(sanitizeEpQuery(t))}
                     placeholder="Filter episode… (mis. 12, 105, 50-75)"
                     placeholderTextColor={C.muted} style={s.searchInput}
                     keyboardType="numeric" returnKeyType="done" />
          {epQuery.length > 0 && (
            <Pressable style={s.searchBtn} onPress={() => setEpQuery('')} accessibilityLabel="Hapus filter" hitSlop={6}>
              <Ic.x color={C.fgDim} size={16} />
            </Pressable>
          )}
        </View>
      )}
      {useTabs && !searching && (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0, flexShrink: 0, marginBottom: 4 }}>
          <View style={s.chips}>
            {epWindows.map((w, ti) => {
              const on = ti === activeTab
              return (
                <Pressable key={w.label} onPress={() => setEpTab(ti)}
                           style={[s.chip, on && { boxShadow: '0 4px 16px rgba(2,132,199,0.4)' }]}
                           accessibilityRole="button" accessibilityState={{ selected: on }}>
                  {on && (
                    <LinearGradient colors={[C.primary, C.primaryV2]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={[StyleSheet.absoluteFill, Platform.OS === 'web' && { zIndex: -1 }]} />
                  )}
                  <Text style={on ? s.chipOnText : s.chipText}>{w.label}</Text>
                </Pressable>
              )
            })}
          </View>
        </ScrollView>
      )}
      {/* eps: auto-fill grid (flex-wrap, min 260px) — semua ukuran layar */}
      {showEpFilter && epQuery.trim() !== '' && filteredEps.length === 0 ? (
        <Text style={[s.hint, { marginTop: 12 }]}>Tidak ada episode yang cocok dengan “{epQuery.trim()}”.</Text>
      ) : (
      <View style={s.eps}>
        {(searching ? filteredEps : (useTabs ? tabEps : episodes.map((ep, i) => ({ ep, i })))).map(({ ep, i }) => {
          const pr = epProg.get(i)
          return (
            <Pressable key={ep.url} style={({ pressed }) => [s.ep, pressed && { backgroundColor: C.card2 }]} onPress={() => onPlayEp(i)}>
              <Text style={s.epNum}>{String(i + 1).padStart(2, '0')}</Text>
              <View style={{ flex: 1 }}>
                <Text style={s.epTitle} numberOfLines={1}>{ep.title}</Text>
                {pr && pr.status === 'completed' && <Text style={[s.dim, s.epDoneBadge]}>✓ Selesai</Text>}
                {pr && pr.status === 'watching' && <Text style={s.dim}>Terakhir di {fmtClock(pr.position_sec)}</Text>}
              </View>
              <Ic.play color={C.muted} size={16} />
            </Pressable>
          )
        })}
      </View>
      )}
      {(() => {
        // Tombol lazy walk: cuma muncul kalo ada halaman tengah yang belum
        // ke-load (oploverz page1+last doang di awal). Halaman 1 & terakhir
        // udah di episodes() awal — epPagesLoaded awalnya [1, total].
        const total = anime.epPagesTotal
        if (!total || !onLoadMoreEpisodes) return null
        const loaded = new Set(anime.epPagesLoaded || [1, total])
        const hasMissing = Array.from({ length: total }, (_, i) => i + 1)
          .some(p => p > 1 && p < total && !loaded.has(p))
        if (!hasMissing) return null
        return (
          <View style={{ marginTop: 16, flexDirection: 'row', alignItems: 'center', gap: 10 }}>
            <Btn ghost disabled={epLoadingMore} onPress={onLoadMoreEpisodes}>
              {epLoadingMore ? 'Memuat episode lama…' : 'Muat episode lama'}
            </Btn>
            {epLoadingMore && <Spinner />}
          </View>
        )
      })()}

    </View>
  )
}

/* ── Player ─────────────────────────────────────────────── */

interface PlayerViewProps {
  stream: string | null
  streamNonce: number
  error: string | null
  onBack: () => void
  episodes: Ep[]
  currentEpIdx: number | null
  onPlayEp: (idx: number) => void
  progressCtx: ProgressCtx | null
  // Ganti resolusi mid-play (lihat changeRes di AppInner).
  seekTo: { sec: number; playing: boolean; nonce: number } | null
  playerRef: RefObject<VideoPlayer | null>
  livePosRef: RefObject<{ sec: number; dur: number; playing: boolean } | null>
  resOpts: DownloadOpt[] | null
  curRes: string | null
  resBusy: boolean
  resErr: string | null
  // Stream aktif/dicoba dari Mega (server terakhir) — player nampilin
  // warning + persen buffering-nya.
  megaActive: boolean
  megaPct: number | null
  onLoadResOpts: () => void
  onChangeRes: (opt: DownloadOpt) => void
  onPlayerReady?: (nonce: number) => void
  onPlayerError?: (nonce: number, msg: string) => void
}

function PlayerView({ stream, streamNonce, error, onBack, episodes, currentEpIdx, onPlayEp, progressCtx,
                      seekTo, playerRef, livePosRef, resOpts, curRes, resBusy, resErr, megaActive, megaPct,
                      onLoadResOpts, onChangeRes, onPlayerReady, onPlayerError }: PlayerViewProps) {
  const { C, s } = useTheme()
  const hasPrev = (currentEpIdx ?? 0) > 0
  const hasNext = currentEpIdx !== null && currentEpIdx < episodes.length - 1
  const ep = currentEpIdx !== null ? episodes[currentEpIdx] : null
  const loading = !stream && !error
  // ponytail: dedupe per resolusi — chip nol label bracket (label tanpa [720p])
  // masuk grup null (''), tampil sbg "Lainnya"; label kembar dari provider lain
  // cukup satu chip (yang pertama menang, urutan mergedDownloads).
  const resChips = useMemo(() => {
    const seen = new Set<string>()
    const out: DownloadOpt[] = []
    for (const o of resOpts || []) {
      const m = o.label.match(/^\[(.+?)\]/)
      const key = m ? m[1] : ''
      if (seen.has(key)) continue
      seen.add(key)
      out.push(o)
    }
    return out
  }, [resOpts])
  const resKeyOf = (l: string) => (l.match(/^\[(.+?)\]/)?.[1] || '').toLowerCase()

  return (
    <View style={[s.wrap, s.pagePad, s.player]}>
      <Btn ghost style={s.back} onPress={onBack} icon={<Ic.back color={C.fg} size={18} />}>Kembali</Btn>
      {error
        ? <Text style={[s.hint, s.hintCenter, { textAlign: 'center' }]}>{error}</Text>
        : !stream
          ? (
            <View style={[s.hintCenter, { flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 8, paddingVertical: 80 }]}>
              <Spinner />
              <Text style={s.hint}>{megaActive ? `Menghubungi Mega (lama)…${megaPct != null ? ` buffer ${megaPct}%` : ''}` : 'Menghubungi server…'}</Text>
              {megaActive && megaPct != null && (
                <View style={[s.bar, { width: '70%', maxWidth: 360 }]}>
                  <LinearGradient colors={[C.primary, C.accent]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 0 }}
                                  style={[s.barFill, { width: `${megaPct}%` as `${number}%` }]} />
                </View>
              )}
              {megaActive && (
                <Text style={[s.megaWarn, { textAlign: 'center', maxWidth: 520 }]}>
                  ⚠ Server Mega — buffering bisa lama dan mengunduh file utuh di background.
                  Kuota bisa cepat habis; ganti resolusi/server lain kalo ada.
                </Text>
              )}
            </View>
          )
          : <VideoCore key={progressCtx ? progressCtx.ep_url : stream} stream={stream} streamNonce={streamNonce} progressCtx={progressCtx}
                       seekTo={seekTo} playerRef={playerRef} livePosRef={livePosRef}
                       onReady={onPlayerReady} onError={onPlayerError} />}
      {(loading || error) ? null : (
        <View style={s.resBar}>
          <Text style={s.resLabel}>Resolusi:</Text>
          {resOpts === null ? (
            <Btn ghost small disabled={!stream} onPress={onLoadResOpts}>Ganti</Btn>
          ) : resChips.length === 0 ? (
            <Text style={s.dim}>—</Text>
          ) : resChips.map(o => {
            const m = o.label.match(/^\[(.+?)\]/)
            const name = m ? m[1] : 'Lainnya'
            const on = !!curRes && resKeyOf(curRes) === resKeyOf(o.label)
            return (
              <Pressable key={o.label + '|' + o.url} disabled={resBusy || on}
                         onPress={() => onChangeRes(o)}
                         style={[s.resChip, on && s.resChipOn]}>
                <Text style={[s.resChipText, on && s.resChipTextOn]}>{name}</Text>
              </Pressable>
            )
          })}
          {resBusy && <Spinner />}
          {megaActive && megaPct != null && (
            <Text style={[s.megaWarn, { flexBasis: '100%' }]}>Buffer Mega {megaPct}% — lagi disiapin buat diputar…</Text>
          )}
          {resErr && <Text style={[s.badText, { flexBasis: '100%' }]}>{resErr}</Text>}
          {megaActive && (
            <Text style={[s.megaWarn, { flexBasis: '100%' }]}>
              ⚠ Server Mega — buffering bisa lama dan mengunduh file utuh di background.
              Kuota bisa cepat habis; ganti resolusi/server lain kalo ada.
            </Text>
          )}
        </View>
      )}
      {episodes.length > 1 && currentEpIdx !== null && (
        <View style={s.epNav}>
          <Btn ghost small disabled={loading || !hasPrev}
               onPress={() => onPlayEp(currentEpIdx - 1)}
               icon={<Ic.back color={hasPrev ? C.fg : C.muted} size={16} />}>Prev</Btn>
          <Text style={s.epNavTitle} numberOfLines={1}>Ep {currentEpIdx + 1} — {ep?.title || ''}</Text>
          <Btn ghost small disabled={loading || !hasNext}
               onPress={() => onPlayEp(currentEpIdx + 1)}
               icon={<Ic.forward color={hasNext ? C.fg : C.muted} size={16} />}>Next</Btn>
        </View>
      )}
      {episodes.length > 1 && currentEpIdx !== null && (
        <View style={{ marginTop: 24, gap: 12 }}>
          <SectionTitle icon={<Ic.playLg color={C.primary2} />}>Episode Lainnya</SectionTitle>
          <View style={{ gap: 6 }}>
            {episodes
              .map((ep, i) => ({ ep, i }))
              .filter(({ i }) => i !== currentEpIdx)
              .map(({ ep, i }) => (
                <Pressable
                  key={ep.url}
                  style={({ pressed }) => [
                    s.ep,
                    { flexGrow: 0, flexBasis: 'auto' },
                    pressed && { backgroundColor: C.card2 },
                  ]}
                  onPress={() => onPlayEp(i)}
                >
                  <Text style={s.epNum}>{String(i + 1).padStart(2, '0')}</Text>
                  <Text style={s.epTitle} numberOfLines={1}>{ep.title}</Text>
                  <Ic.play color={C.muted} size={16} />
                </Pressable>
              ))}
          </View>
        </View>
      )}
      <Text style={[s.hint, { textAlign: 'center', paddingVertical: 40 }]}>Video tidak muncul? Coba resolusi atau server lain.</Text>
    </View>
  )
}

// VideoWrapper terpisah biar useVideoPlayer (hook) gak pernah conditional.
function VideoCore({ stream, streamNonce, progressCtx, seekTo, playerRef, livePosRef, onReady, onError }: {
  stream: string
  streamNonce: number
  progressCtx: ProgressCtx | null
  seekTo: { sec: number; playing: boolean; nonce: number } | null
  playerRef: RefObject<VideoPlayer | null>
  // Posisi RAM di AppInner (update terus) — sumber detik pas stop/flush.
  livePosRef: RefObject<{ sec: number; dur: number; playing: boolean } | null>
  onReady?: (nonce: number) => void
  onError?: (nonce: number, msg: string) => void
}) {
  const { s } = useTheme()
  // ponytail: di web, p.play() di setup callback itu no-op (element <video>
  // belum mount; VideoPlayerWeb.play() loop ke _mountedVideos yang masih
  // kosong), lalu mountVideoView nge-pause video baru karena video pertama
  // (dirinya sendiri) masih paused. Jadi autoplay harus dipanggil ulang
  // dari effect setelah mount — bukan dari setup. Lihat
  // node_modules/expo-video/build/VideoPlayer.web.js (mountVideoView /
  // _synchronizeWithFirstVideo) + probe headless Chrome 2026-12-20.
  const player = useVideoPlayer(stream, p => { p.loop = false; p.timeUpdateEventInterval = 5; p.play() })
  playerRef.current = player
  // ponytail: seek/resume target dibaca lewat ref, BUKAN closure listener.
  // Listener di bawah cuma dipasang ulang pas [player] berubah; player baru
  // (resolusi swap) bisa fire readyToPlay SEBELUM effect re-subscribe, dan
  // closure lama nangkep seekTo/streamNonce dari render sebelumnya. Ref
  // selalu fresh tiap render — handler mana pun yang jalan, baca nilai
  // terbaru. (Bug: swap resolusi balik ke detik 0 berkali-kali.)
  const seekToRef = useRef(seekTo)
  seekToRef.current = seekTo
  const nonceRef = useRef(streamNonce)
  nonceRef.current = streamNonce
  const readyRef = useRef(false) // resume-check selesai — sebelum itu jangan kirim progress ~0
  const landedRef = useRef<number | null>(null) // nonce seek yang udah BENERAN landed (posisi approving target)
  const ctxRef = useRef<ProgressCtx | null>(progressCtx)
  ctxRef.current = progressCtx
  const posRef = useRef(0)
  const durRef = useRef(0)
  const sentRef = useRef(-1) // posisi terakhir yang udah dikirim (cegah duplikat)
  const lastSentAtRef = useRef(0)
  // ponytail: RAM auto-save detik — update livePosRef tiap timeUpdate/pause
  // dari p.currentTime/player.playing LANGSUNG (bukan payload basi 5s).
  // changeRes/back/flush baca dari sini walau player udah unmount.
  const syncLive = useCallback(() => {
    const sec = player.currentTime || posRef.current
    livePosRef.current = { sec, dur: player.duration || durRef.current, playing: player.playing }
  }, [player, livePosRef])

  // Kirim progress ke backend; best-effort (gagal jaringan = diam aja,
  // posisi terakhir tetap aman di flush berikutnya).
  const sendProgress = useCallback((position: number, duration: number, force = false) => {
    const ctx = ctxRef.current
    if (!ctx || !readyRef.current) return
    if (Math.abs(position - sentRef.current) < 1) return
    const now = Date.now()
    if (!force && now - lastSentAtRef.current < 7000) return // ponytail: 7s throttle, flush paksa di pause/end/unmount
    sentRef.current = position
    lastSentAtRef.current = now
    api.historyProgress({
      provider: ctx.provider, series_url: ctx.series_url, title: ctx.title,
      image: ctx.image, anilist_id: ctx.anilist_id ?? null,
      ep_url: ctx.ep_url, ep_title: ctx.ep_title, ep_index: ctx.ep_index,
      position_sec: position, duration_sec: duration,
    }).catch(() => {})
  }, [])

  useEffect(() => {
    const subs = [
      // Ganti resolusi mid-play: pas stream BARU readyToPlay → loncat ke detik
      // yang ditangkap dari pemain lama, lalu balikin play/pause-nya.
      // ponytail: seek target DIBACA DARI REF (seekToRef) — closure effect
      // nangkep nilai render waktu [player] berubah, dan player baru bisa
      // fire readyToPlay sebelum re-subscribe. Seek dicoba di SETIAP
      // readyToPlay sampe posisi BENERAN nempel ke target (landedRef) —
      // statusChange web flip loading↔readyToPlay pas buffering, dan seek
      // pertama di canplay awal bisa mental ke 0 lagi; dulu nonce ditandai
      // done sekali coba → seek gagal = balik ke 0 permanen. Sekarang:
      // attempted ≠ landed. landedRef yang nentuin selesai.
      // ponytail: kalo seek ternyata > durasi stream baru (file beda potongan),
      // player nge-clamp ke akhir sendiri; ga ada fallback khusus.
      player.addListener('statusChange', payload => {
        // Fallback chain: laporin ready/error per-nonce ke playEpFor
        // (status 'error' = payload.error ada di web; native juga
        // statusChange). Tanpa ini stream yang mati cuma layar kosong.
        const nonce = nonceRef.current
        if (payload.status === 'readyToPlay') onReady?.(nonce)
        else if (payload.status === 'error') onError?.(nonce, (payload as { error?: { message?: string } }).error?.message || 'player error')
        if (payload.status !== 'readyToPlay') return
        const target = seekToRef.current
        if (!target || target.nonce !== nonce) return
        if (landedRef.current === target.nonce) return
        if (target.sec > 5) {
          const want = Math.min(target.sec, Math.max(player.duration || target.sec, 0))
          if (Math.abs(player.currentTime - want) > 2) {
            player.currentTime = want
            posRef.current = player.currentTime
          }
          // Landed kalo posisi udah deket target SETELAH set; kalo browser
          // mental balik (moov di belakang), coba lagi di readyToPlay/timeUpdate
          // berikutnya — jangan tandai done sekarang.
          if (Math.abs(player.currentTime - want) <= 2) landedRef.current = target.nonce
        } else landedRef.current = target.nonce
        if (!target.playing) player.pause()
      }),
      player.addListener('timeUpdate', payload => {
        posRef.current = payload.currentTime
        durRef.current = player.duration || durRef.current
        syncLive()
        // Swap-resolve seek yang mental di readyToPlay pertama: timeUpdate
        // pertama setelah swap yang posisinya masih jauh dari target → paksa
        // seek lagi (sekali per event, sampe landed).
        const target = seekToRef.current
        if (target && target.nonce === nonceRef.current && landedRef.current !== target.nonce && target.sec > 5) {
          const want = Math.min(target.sec, Math.max(player.duration || target.sec, 0))
          if (Math.abs(payload.currentTime - want) > 2) {
            player.currentTime = want
          } else landedRef.current = target.nonce
        }
        sendProgress(payload.currentTime, player.duration)
        // Resume sekali: durasi pertama diketahui + belum pernah seek sesi ini.
        if (!readyRef.current && player.duration > 0) {
          readyRef.current = true
          const ctx = ctxRef.current
          if (ctx) {
            api.historyResume(ctx.provider, ctx.series_url, ctx.ep_url, ctx.ep_index)
              .then(r => {
                const p = r.position_sec ?? 0
                // ponytail: jangan timpa swap-resolve seek yang lagi jalan —
                // resume position cuma buat play awal episode.
                const swapping = seekToRef.current && seekToRef.current.nonce === nonceRef.current
                if (!swapping && r.status !== 'completed' && p > 30 && p < player.duration * 0.95 && Math.abs(player.currentTime - p) > 5) {
                  player.currentTime = p
                  posRef.current = p
                  sentRef.current = -1
                }
              }).catch(() => {})
          }
        }
      }),
      player.addListener('playToEnd', () => {
        syncLive()
        sendProgress(player.duration, player.duration, true)
      }),
      player.addListener('playingChange', payload => {
        syncLive()
        if (!payload.isPlaying) sendProgress(posRef.current, durRef.current, true)
      }),
    ]
    return () => { subs.forEach(s2 => s2.remove()) }
  }, [player, sendProgress, syncLive])

  // ponytail: autoplay sesungguhnya di sini, BUKAN di setup callback
  // useVideoPlayer (di web itu no-op sebelum element mount — lihat komentar
  // di atas useVideoPlayer). VideoCore adalah parent dari VideoView, dan
  // React jalanin effect child duluan, jadi mounting effect VideoView
  // (mountVideoView) sudah kelar sebelum effect ini jalan — _mountedVideos
  // keisi, p.play() nyampe ke element beneran. Setup callback tetap
  // dibiarin p.play() buat native (Android/iOS player-nya langsung ada,
  // beda dengan web). play() di web return Promise: kalo autoplay policy
  // nge-reject, exception-nya unhandled rejection — swallow aja,
  // nativeControls tetap bisa play manual.
  useEffect(() => {
    try {
      const r = player.play() as unknown
      if (r && typeof (r as Promise<void>).catch === 'function') (r as Promise<void>).catch(() => {})
    } catch { /* nativeControls fallback */ }
  }, [player])

  // Flush terakhir pas unmount/pindah episode (VideoCore di-remount per ep_url).
  // Baca RAM dulu — posRef bisa basi kalo timeUpdate terakhir >5s lalu, dan
  // playerRef udah nunjuk player baru/kosong pas unmount karena swap.
  useEffect(() => () => {
    syncLive()
    const live = livePosRef.current
    sendProgress(live?.sec ?? posRef.current, live?.dur ?? durRef.current, true)
  }, [sendProgress, syncLive, livePosRef])

  // ponytail: fullscreenOptions.orientation='landscape' udah bikin native
  // (Android FullscreenPlayerActivity / iOS AVPlayerViewController) langsung
  // landscape pas user pencet tombol fullscreen — tanpa expo-screen-orientation.
  // Web: onFullscreenEnter jalan SETELAH video udah fullscreen (browser
  // native), jadi di sini cukup kunci orientation-nya aja — requestFullscreen
  // ulang di dalam sini bakal ditolak / no-op. Chrome Android butuh
  // fullscreen aktif dulu baru screen.orientation.lock boleh. Desktop
  // (>= BRK) ditahan biar ga macem-macem di monitor. Gagal
  // (permission/iOS Safari) = diam, fullscreen biasa tetap jalan.
  const lockLandscapeWeb = useCallback(async () => {
    if (Platform.OS !== 'web' || typeof document === 'undefined') return
    if (typeof window !== 'undefined' && window.innerWidth >= BRK) return
    try {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const scr: any = typeof screen !== 'undefined' ? (screen as any).orientation : null
      if (scr?.lock) await scr.lock('landscape').catch(() => {})
    } catch { /* best-effort: fullscreen biasa tetap jalan */ }
  }, [])

  const unlockWeb = useCallback(async () => {
    if (Platform.OS !== 'web' || typeof document === 'undefined') return
    try {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const scr: any = typeof screen !== 'undefined' ? (screen as any).orientation : null
      scr?.unlock?.()
    } catch { /* best-effort */ }
  }, [])

  return (
    <VideoView
      player={player}
      style={s.video}
      contentFit="contain"
      nativeControls
      fullscreenOptions={{ enable: true, orientation: 'landscape' }}
      onFullscreenEnter={lockLandscapeWeb}
      onFullscreenExit={() => { void unlockWeb() }}
    />
  )
}

/* ── Jobs & footer ──────────────────────────────────────── */

function JobToasts() {
  const { C, s } = useTheme()
  const [jobs, setJobs] = useState<Job[]>([])
  useEffect(() => {
    let stop = false
    let timer: ReturnType<typeof setTimeout> | null = null
    const tick = async () => {
      if (stop) return
      if (Platform.OS === 'web' && typeof document !== 'undefined' && document.hidden) {
        timer = setTimeout(tick, 3000); return
      }
      try {
        const r = await api.jobs()
        if (stop) return
        setJobs(r.jobs)
        const active = r.jobs.some(j => j.status === 'running')
        timer = setTimeout(tick, active ? 1500 : 8000) // idle: cek jarang, bukan berhenti total
      } catch { if (!stop) timer = setTimeout(tick, 5000) }
    }
    tick()
    return () => { stop = true; if (timer) clearTimeout(timer) }
  }, [])
  if (jobs.length === 0) return null
  return (
    <View style={[s.jobToasts, { pointerEvents: 'none' }]}>
      {jobs.slice(-3).map(j => (
        <View key={j.id} style={s.jobToast}>
          <Text style={s.jobTitle} numberOfLines={1}>{j.title}</Text>
          {j.status === 'running' && (
            <>
              <View style={s.bar}>
                <LinearGradient colors={[C.primary, C.accent]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 0 }}
                                style={[s.barFill, { width: pctWidth(j) }]} />
              </View>
              <Text style={s.dim}>{pct(j)}</Text>
            </>
          )}
          {j.status === 'failed' && <Text style={s.badText}>{j.error}</Text>}
        </View>
      ))}
    </View>
  )
}

function pct(j: Job) {
  return j.total ? `${Math.round((j.done / j.total) * 100)}%` : '…'
}
function pctWidth(j: Job): `${number}%` {
  const done = j.total ? Math.min(1, j.done / j.total) : 0
  return `${Math.round(done * 100)}%`
}

/* ── Update modal ───────────────────────────────────────── */

function fmtSize(n?: number) {
  if (!n) return ''
  return n >= 1_000_000 ? `${(n / 1_000_000).toFixed(1)} MB` : `${Math.round(n / 1000)} KB`
}

interface UpdateModalProps {
  info: UpdateInfo
  job: UpdateJob | null
  onJob: (j: UpdateJob | null) => void
  onClose: () => void
}

// Modal update: tombol "Update sekarang" → backend download (bukan browser)
// → poll /api/update/job → done → POST /api/update/apply (windows: restart
// sendiri; android: installer sistem kebuka). Tutup = sekarang enggak.
function UpdateModal({ info, job, onJob, onClose }: UpdateModalProps) {
  const { C, s } = useTheme()
  const [err, setErr] = useState<string | null>(null)
  const [applied, setApplied] = useState(false)
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const stopPoll = () => { if (timerRef.current) { clearTimeout(timerRef.current); timerRef.current = null } }

  const poll = useCallback(async () => {
    try {
      const r = await api.updateJob()
      onJob(r.job)
      if (r.job.status === 'running') {
        timerRef.current = setTimeout(poll, 1200)
      } else if (r.job.status === 'failed') {
        setErr(r.job.error || 'Download gagal.')
      }
    } catch {
      timerRef.current = setTimeout(poll, 3000)
    }
  }, [onJob])

  useEffect(() => () => stopPoll(), [])

  const start = async () => {
    setErr(null)
    onJob({ status: 'running', done: 0, total: info.size || 0 })
    try {
      await api.updateStart()
      poll()
    } catch (e) {
      setErr(eMsg(e))
      onJob(null)
    }
  }

  const apply = async () => {
    setErr(null)
    try {
      const r = await api.updateApply()
      if (r.ok) setApplied(true)
      else setErr(r.error || 'Gagal memasang update.')
    } catch (e) {
      setErr(eMsg(e))
    }
  }

  const running = job?.status === 'running'
  const done = job?.status === 'done'
  const failed = job?.status === 'failed'
  const pctDone = job?.total ? Math.round((job.done / job.total) * 100) : 0

  return (
    <Modal visible transparent animationType="fade" onRequestClose={running ? undefined : onClose}>
      <Pressable style={s.modalOverlay} onPress={running ? undefined : onClose}>
        <Pressable style={s.modalCard} onPress={() => {}}>
          <View style={s.optsHead}>
            <Text style={s.optsTitle} numberOfLines={1}>Update tersedia</Text>
            {!running && !applied && (
              <Pressable style={s.iconBtn} onPress={onClose} hitSlop={8} accessibilityLabel="Tutup">
                <Ic.x color={C.fgDim} size={16} />
              </Pressable>
            )}
          </View>

          <Text style={s.hint}>
            v{info.current} → v{info.version}
            {info.size ? ` · ${fmtSize(info.size)}` : ''}
          </Text>
          {!!info.notes && (
            <Text style={[s.hint, { marginTop: 8 }]} numberOfLines={6}>{info.notes}</Text>
          )}

          {running && (
            <View style={{ marginTop: 16 }}>
              <View style={s.bar}>
                <LinearGradient colors={[C.primary, C.accent]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 0 }}
                                style={[s.barFill, { width: `${pctDone}%` as `${number}%` }]} />
              </View>
              <Text style={[s.dim, { marginTop: 8 }]}>
                Mengunduh… {job?.total ? `${fmtSize(job.done)} / ${fmtSize(job.total)} (${pctDone}%)` : '…'}
              </Text>
            </View>
          )}

          {!!(err || failed) && (
            <Text style={[s.badText, { marginTop: 12 }]}>{err || job?.error}</Text>
          )}

          {applied && (
            <Text style={[s.hint, { marginTop: 16 }]}>
              {info.platform === 'android'
                ? 'Installer sistem udah kebuka. Selesaikan instalasi di sana — app bakal ke-update.'
                : 'App bakal restart dengan versi baru sebentar lagi…'}
            </Text>
          )}

          <View style={{ flexDirection: 'row', gap: 10, justifyContent: 'flex-end', marginTop: 20 }}>
            {!applied && !done && !running && (
              <>
                <Btn ghost small onPress={onClose}>Nanti aja</Btn>
                <Btn primary small onPress={start}>Update sekarang</Btn>
              </>
            )}
            {done && !applied && (
              <Btn primary small onPress={apply}>
                {info.platform === 'android' ? 'Install APK' : 'Pasang & restart'}
              </Btn>
            )}
            {applied && <Btn ghost small onPress={onClose}>Tutup</Btn>}
          </View>
        </Pressable>
      </Pressable>
    </Modal>
  )
}

interface FooterProps {
  onJump: (k: string) => void
  onNavigate: (view: ViewName) => void
}

function Footer({ onJump, onNavigate }: FooterProps) {
  const { C, s } = useTheme()
  const { desktop } = useBrk()
  return (
    <View style={s.footer}>
      <LinearGradient colors={['transparent', C.footerVeil]} start={{ x: 0, y: 0 }} end={{ x: 0, y: 1 }} style={[StyleSheet.absoluteFill, Platform.OS === 'web' && { zIndex: -1 }]} />
      {/* web: grid 2fr 1fr 1fr (desktop) / 1 kolom (mobile) */}
      <View style={[s.footerGrid, desktop ? { flexDirection: 'row', gap: 32 } : { gap: 32 }]}>
        <View style={desktop && { flex: 2 }}>
          <View style={s.logo}>
            <LinearGradient colors={[C.primary, C.accent]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={s.logoMark}>
              <Ic.playLg color={C.white} size={20} />
            </LinearGradient>
            <View style={{ flexDirection: 'row', alignItems: 'flex-end' }}>
              <Text style={s.logoText}>VART</Text>
              <GradText style={s.logoText} size={18} width={60}>ANIME</GradText>
            </View>
          </View>
          <Text style={[s.dim, { marginTop: 12 }]}>Streaming anime sub Indo, gratis dan update tiap hari.</Text>
        </View>
        <View style={[s.footerCol, desktop && { flex: 1 }]}>
          <Text style={s.footerTitle}>Jelajah</Text>
          {[
            ['Rilis Terbaru', 'latest'], ['Musim Ini', 'season'],
          ].map(([text, key]) => (
            <Pressable key={key} onPress={() => onJump(key)}>
              <Text style={s.footerLinkText}>{text}</Text>
            </Pressable>
          ))}
          <Pressable onPress={() => onNavigate('list')}>
            <Text style={s.footerLinkText}>Daftar Anime</Text>
          </Pressable>
          <Pressable onPress={() => onNavigate('history')}>
            <Text style={s.footerLinkText}>Riwayat Nonton</Text>
          </Pressable>
        </View>
        <View style={[s.footerCol, desktop && { flex: 1 }]}>
          <Text style={s.footerTitle}>Bantuan</Text>
          {['Cara Nonton', 'Lapor Error', 'Disclaimer'].map(t => (
            <Pressable key={t} onPress={() => {}}>
              <Text style={s.footerLinkText}>{t}</Text>
            </Pressable>
          ))}
        </View>
      </View>
      <View style={[s.footerCopy, { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6 }]}>
        <Text style={s.footerCopyText}>© 2026 Vartanime. Dibuat dengan</Text>
        <Ic.star color={C.accent} size={13} />
        <Text style={s.footerCopyText}>untuk pecinta anime.</Text>
      </View>
    </View>
  )
}

/* ── History page ───────────────────────────────────────── */

interface HistoryViewProps {
  onPickContinue: (it: import('./src/api').ContinueItem) => void
  onOpenAnime: (it: import('./src/api').ContinueItem) => void
}

type HistDetail = {
  series: import('./src/api').HistorySeries & { series_url: string }
  episodes: import('./src/api').EpisodeProgress[]
}

function HistoryView({ onPickContinue, onOpenAnime }: HistoryViewProps) {
  const { C, s } = useTheme()
  const [items, setItems] = useState<import('./src/api').HistorySeries[]>([])
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [hasMore, setHasMore] = useState(false)
  const [openId, setOpenId] = useState<number | null>(null)
  const [details, setDetails] = useState<Record<number, HistDetail | null>>({})
  const [confirmDelete, setConfirmDelete] = useState<import('./src/api').HistorySeries | null>(null)
  const PAGE = 20

  const load = useCallback((offset: number, append: boolean) => {
    if (append) setLoadingMore(true); else setLoading(true)
    api.historySeries(PAGE, offset)
      .then(r => {
        const list = r.items ?? []
        setItems(prev => append ? [...prev, ...list] : list)
        setHasMore(list.length >= PAGE)
      }).catch(() => {}).finally(() => { setLoading(false); setLoadingMore(false) })
  }, [])

  useEffect(() => { load(0, false) }, [load])

  const toggle = (sid: number) => {
    if (openId === sid) { setOpenId(null); return }
    setOpenId(sid)
    if (!(sid in details)) {
      setDetails(prev => ({ ...prev, [sid]: null }))
      api.historyDetailById(sid)
        .then(r => setDetails(prev => ({ ...prev, [sid]: r })))
        .catch(() => setDetails(prev => ({ ...prev, [sid]: null })))
    }
  }

  const removeSeries = (sid: number) => {
    api.historyClear(sid)
      .then(() => {
        setItems(prev => prev.filter(x => x.series_id !== sid))
        setDetails(prev => { const n = { ...prev }; delete n[sid]; return n })
        if (openId === sid) setOpenId(null)
      }).catch(() => {})
  }

  if (loading) {
    return (
      <View style={[s.hintCenter, { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8 }]}>
        <Spinner />
        <Text style={s.hint}>Memuat riwayat…</Text>
      </View>
    )
  }

  return (
    <View style={{ flex: 1 }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, marginBottom: 8 }}>
        <Ic.clock color={C.primary2} size={18} />
        <Text style={s.sectionTitle}>Riwayat Nonton</Text>
      </View>

      {items.length === 0 ? (
        <Text style={[s.hint, s.hintCenter]}>Belum ada riwayat nonton.</Text>
      ) : (
        <ScrollView showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled">
          {items.map(it => {
            const open = openId === it.series_id
            const det = details[it.series_id]
            return (
              <View key={it.series_id} style={{ width: '100%', marginBottom: 12, padding: 10, backgroundColor: C.card, borderWidth: 1, borderColor: C.border, borderRadius: 16 }}>
                <Pressable onPress={() => toggle(it.series_id)} style={{ flexDirection: 'row', alignItems: 'center', gap: 14 }}>
                  <Poster item={{ title: it.title, image: it.image, image_full: it.image }} style={{ width: 64, height: 88, borderRadius: 10 }} />
                  <View style={{ flex: 1 }}>
                    <Text style={s.popTitle} numberOfLines={1}>{it.title}</Text>
                    <Text style={s.popMeta}>
                      {it.last_ep_title} · {fmtClock(it.last_position_sec)}
                    </Text>
                    <Text style={s.dim}>
                      {it.eps_completed} selesai · {it.eps_watching} berjalan
                    </Text>
                  </View>
                  <Text style={s.dim}>{open ? '▾' : '▸'}</Text>
                </Pressable>
                {open && (
                  <View style={{ marginTop: 10, width: '100%' }}>
                    {!det && <Text style={s.dim}>Memuat episode…</Text>}
                    {det && det.episodes.map(e => (
                      <View key={e.ep_url} style={{ flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 6 }}>
                        <Text style={s.dim}>{String(e.ep_index + 1).padStart(2, '0')} · {e.ep_title}</Text>
                        <Text style={[s.dim, e.status === 'completed' ? s.epDoneBadge : undefined]}>
                          {e.status === 'completed' ? '✓ Selesai' : fmtClock(e.position_sec)}
                        </Text>
                      </View>
                    ))}
                    <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 10 }}>
                      <Btn small ghost onPress={() => onOpenAnime({
                        series_id: it.series_id, provider: it.provider, series_url: it.series_url,
                        title: it.title, image: it.image, ep_url: '', ep_title: it.last_ep_title,
                        ep_index: -1,
                        position_sec: 0, duration_sec: 0,
                        updated_at: it.last_updated_at,
                      })}>Buka Anime</Btn>
                      <Btn small ghost onPress={() => onPickContinue({
                        series_id: it.series_id, provider: it.provider, series_url: it.series_url,
                        title: it.title, image: it.image, ep_url: '', ep_title: it.last_ep_title,
                        ep_index: det ? (det.episodes.filter(e => e.status === 'watching').pop()?.ep_index ?? 0) : 0,
                        position_sec: it.last_position_sec, duration_sec: 0,
                        updated_at: it.last_updated_at,
                      })} icon={<Ic.playLg color={C.fg} size={16} />}>Lanjutkan</Btn>
                      {(() => {
                        const watching = det ? det.episodes.filter(e => e.status === 'watching').pop() : undefined
                        const nextIdx = watching ? watching.ep_index + 1 : -1
                        const nextEp = det && nextIdx >= 0 ? det.episodes.find(e => e.ep_index === nextIdx) : undefined
                        if (!nextEp) return null
                        return (
                          <Btn small ghost onPress={() => onPickContinue({
                            series_id: it.series_id, provider: it.provider, series_url: it.series_url,
                            title: it.title, image: it.image, ep_url: nextEp.ep_url, ep_title: nextEp.ep_title,
                            ep_index: nextEp.ep_index,
                            position_sec: 0, duration_sec: 0,
                            updated_at: it.last_updated_at,
                          })} icon={<Ic.playLg color={C.fg} size={16} />}>{`Episode ${nextEp.ep_index + 1} Berikutnya`}</Btn>
                        )
                      })()}
                      <View style={{ flex: 1 }} />
                      <Btn small ghost onPress={() => setConfirmDelete(it)} style={{ backgroundColor: C.danger, borderColor: C.danger }}>Hapus</Btn>
                    </View>
                  </View>
                )}
              </View>
            )
          })}
          {hasMore && (
            <Pressable onPress={() => load(items.length, true)} disabled={loadingMore} style={{ paddingVertical: 16, alignItems: 'center' }}>
              <Text style={[s.hint, { color: C.primary2 }]}>{loadingMore ? 'Memuat…' : 'Muat lagi'}</Text>
            </Pressable>
          )}
        </ScrollView>
      )}
      {confirmDelete && (
        <Modal visible transparent animationType="fade" onRequestClose={() => setConfirmDelete(null)}>
          <Pressable style={s.modalOverlay} onPress={() => setConfirmDelete(null)}>
            <Pressable style={s.modalCard} onPress={() => {}}>
              <Text style={s.optsTitle}>Hapus riwayat?</Text>
              <Text style={[s.hint, { marginTop: 8, marginBottom: 20 }]}>
                Riwayat "{confirmDelete.title}" akan dihapus permanen — posisi nonton terakhir, episode selesai, dan episode berjalan ikut hilang. Tindakan ini tidak bisa dibatalkan.
              </Text>
              <View style={{ flexDirection: 'row', justifyContent: 'flex-end', gap: 8 }}>
                <Btn small ghost onPress={() => setConfirmDelete(null)}>Batal</Btn>
                <Btn small ghost onPress={() => { const sid = confirmDelete.series_id; setConfirmDelete(null); removeSeries(sid) }} style={{ backgroundColor: C.danger, borderColor: C.danger }}>Ya, Hapus</Btn>
              </View>
            </Pressable>
          </Pressable>
        </Modal>
      )}
    </View>
  )
}

/* Ambient glow — LinearGradient replacement for SVG RadialGradient
   (RN SVG RadialGradient percentage attrs unreliable on Android → solid fills) */
function AmbientGlow() {
  const { C } = useTheme()
  return (
    <View style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, pointerEvents: 'none' }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <LinearGradient colors={[C.glow1, 'transparent']} start={{ x: 1, y: 0 }} end={{ x: 0.3, y: 0.5 }} style={StyleSheet.absoluteFill} />
      <LinearGradient colors={[C.glow2, 'transparent']} start={{ x: 0, y: 0.3 }} end={{ x: 0.5, y: 0.7 }} style={StyleSheet.absoluteFill} />
    </View>
  )
}

/* ── UI atoms ───────────────────────────────────────────── */

function Spinner() {
  const { s } = useTheme()
  const a = useRef(new Animated.Value(0)).current
  useEffect(() => {
    const anim = Animated.loop(Animated.timing(a, { toValue: 1, duration: 800, useNativeDriver: Platform.OS !== 'web' }))
    anim.start()
    return () => anim.stop()
  }, [a])
  const rotate = a.interpolate({ inputRange: [0, 1], outputRange: ['0deg', '360deg'] })
  return <Animated.View style={[s.spinner, { transform: [{ rotate }] }]} />
}

interface ShimmerProps {
  style?: StyleProp<ViewStyle>
  children?: ReactNode
  delay?: number
}

function Shimmer({ style, children, delay = 0 }: ShimmerProps) {
  const { s: _s } = useTheme() // ponytail: style datang dari caller; panggilan ini cuma jaga context tetap terhubung
  const o = useRef(new Animated.Value(0.55)).current
  useEffect(() => {
    const anim = Animated.loop(Animated.sequence([
      Animated.delay(delay),
      Animated.timing(o, { toValue: 1, duration: 600, useNativeDriver: Platform.OS !== 'web' }),
      Animated.timing(o, { toValue: 0.55, duration: 600, useNativeDriver: Platform.OS !== 'web' }),
    ]))
    anim.start()
    return () => anim.stop()
  }, [o, delay])
  return <Animated.View style={[style, { opacity: o }]}>{children}</Animated.View>
}

/* Text gradien (pengganti background-clip: text) — logo ANIME, angka stats, rank.
   Baseline SvgText = 0.97em di box 1.2em (≈ web line box: baseline ~0.97em, descender 0.23em).
   Callers yang menyandingkan GradText dgn Text asli (logo VART+ANIME) harus align bottom
   (flex-end) — RN tidak bisa baseline-align View. Ponytail: lebar dihitung heuristik
   (chars × size × 0.62); kalau butuh tepat, callers bisa kasih prop `width`. */
let _gid = 0
interface GradTextProps {
  children: ReactNode
  style?: StyleProp<ViewStyle> | StyleProp<TextStyle>
  size?: number
  center?: boolean
  width?: number
  colors?: [string, string]
  horizontal?: boolean
  weight?: number | string
}

function GradText({ children, style, size = 22, center = false, width, colors, horizontal = true, weight = 800 }: GradTextProps) {
  const { C: TC } = useTheme()
  const id = useRef(`gt${++_gid}`).current
  const cols: [string, string] = colors ?? TC.gradText
  const w = width || Math.ceil(String(children).length * size * 0.62)
  const h = Math.ceil(size * 1.2)
  return (
    // callers kirim TextStyle (logoText/statNum/popRank); View terima keduanya di runtime
    <View style={[style, { width: w, height: h }] as unknown as StyleProp<ViewStyle>}>
      <Svg width={w} height={h}>
        <Defs>
          <SvgGrad id={id} x1="0" y1="0" x2={horizontal ? '1' : '0'} y2={horizontal ? '0' : '1'}>
            <Stop offset="0" stopColor={cols[0]} />
            <Stop offset="1" stopColor={cols[1]} />
          </SvgGrad>
        </Defs>
        <SvgText x={center ? w / 2 : 0} y={size * 0.97} textAnchor={center ? 'middle' : 'start'}
                 fontSize={size} fontFamily="Outfit_800ExtraBold" fontWeight={weight} fill={`url(#${id})`}>
          {children}
        </SvgText>
      </Svg>
    </View>
  )
}