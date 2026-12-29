// Client API — mirror ui/src/api.js, tapi base URL absolut (RN gak punya proxy Vite).
// Backend: vartanime/server.py (jalanin: `python -m vartanime`), port 8756, bind 127.0.0.1.
//   - Emulator Android: 10.0.2.2 = loopback host → otomatis.
//   - Device fisik/Expo Go di HP: set EXPO_PUBLIC_API_URL=http://<IP-LAN-host>:8756
//     (dan server harus bind 0.0.0.0 dulu supaya kebuka dari HP).
import { Platform } from 'react-native'

import { storage } from './theme'

export interface Item {
  id?: string
  url?: string
  title: string
  image?: string
  image_full?: string
  synopsis?: string
  score?: number | string
  year?: number | string
  ep?: string
  genres?: string[]
  genre?: string[]
  blur_cover?: boolean
}

export interface Ep {
  url: string
  title: string
}

export interface AnimeInfo {
  title?: string
  synopsis?: string
  image?: string
}

export interface DownloadOpt {
  label: string
  url: string
}

// Satu sumber provider buat halaman detail: episode list-nya sendiri, biar
// pas episode dipilih semua plugin bisa di-scrape downloads-nya (bukan cuma
// provider pemenang) → peluang nemu resolusi HD naik.
export interface SourceEps {
  prov: string
  url: string
  eps: Ep[]
}

// Urutan pool fallback backend (server._pool) — tie-breaker pas kualitas sama.
const POOL = ['otakudesu', 'animasu', 'oploverz', 'nimegami']
const poolIdx = (p: string) => { const i = POOL.indexOf(p); return i < 0 ? 99 : i }

// "Episode 12" / "Episode 12.5" → 12 / 12.5; judul tanpa prefix → angka pertama.
export function epNumOf(title: string): number | null {
  const m = title.match(/episode\s+(\d+(?:\.\d+)?)/i) || title.match(/(\d+(?:\.\d+)?)/)
  return m ? parseFloat(m[1]) : null
}

// Cocokkan episode antar-provider pakai nomor dari judul. Fallback urutan
// cuma dipakai kalau nomornya nggak kebaca di salah satu sisi — provider
// yang nggak punya episode itu dilewati (undefined), bukan dipaksa index.
export function matchEp(srcEps: Ep[], anchorTitle: string, idx: number): Ep | undefined {
  const t = epNumOf(anchorTitle)
  if (t != null) {
    const hit = srcEps.find(e => epNumOf(e.title) === t)
    if (hit) return hit
    const byIdx = srcEps[idx]
    return byIdx && epNumOf(byIdx.title) == null ? byIdx : undefined
  }
  return srcEps[idx]
}

// Filter ketik buat episode (anime panjang >24 eps) — ANGKA SAJA:
// onChangeText di-filter ke [0-9.\-] (huruf/paste teks ketolak di input,
// bukan cuma keyboard "numeric" yang masih bisa di-bypass paste/drag-drop
// di web). Query kosong = semua; angka polos = prefix nomor ("1" → 1,
// 10-19, 100…; enak pas lagi ngetik); "12.5" = exact special; "50-75" =
// range inklusif (urutan kebalik tetap jalan). Nomor episode diambil dari
// judul (epNumOf), fallback posisi/urutan (idx+1). Prefix "ep"/substring
// judul SENGAJA dibuang — Aksa minta angka doang.
export function sanitizeEpQuery(raw: string): string {
  return raw.replace(/[^0-9.\-]/g, '')
}

export function epMatchesQuery(epTitle: string, idx: number, query: string): boolean {
  const q = sanitizeEpQuery(query.trim())
  if (!q) return true
  const num = epNumOf(epTitle) ?? idx + 1
  const range = q.match(/^(-?\d+(?:[.,]\d+)?)\s*-\s*(-?\d+(?:[.,]\d+)?)$/)
  if (range) {
    const lo = parseFloat(range[1].replace(',', '.'))
    const hi = parseFloat(range[2].replace(',', '.'))
    return num >= Math.min(lo, hi) && num <= Math.max(lo, hi)
  }
  if (/^\d+[.,]\d+$/.test(q)) return num === parseFloat(q.replace(',', '.'))
  if (/^\d+$/.test(q)) return String(Math.floor(num)).startsWith(q)
  return false // input cuma "-", "." dst → nggak match apa-apa (filter kosong di UI)
}

// eps + index aslinya (idx kepake buat onPlayEp + badge riwayat, jadi
// filter tidak boleh buang posisi).
export function filterEpisodes(episodes: Ep[], query: string): { ep: Ep; i: number }[] {
  return episodes
    .map((ep, i) => ({ ep, i }))
    .filter(({ ep, i }) => epMatchesQuery(ep.title, i, query))
}

// Urutan tampil TERKECIL DULU (Ep 1 di atas) — daftar dari provider bisa
// descending (One Piece oploverz). Nomor dari judul (epNumOf); yang nggak
// kebaca nomornya tetap di urutannya relatif (taro akhir, stabil). Balikin
// array BARU, jangan mutasi input. PAKE INI di titik masuk (state anime)
// biar index = urutan tampil = urutan play/next konsisten — bukan cuma
// pas render (kalau cuma pas render, onPlayEp(i) bisa ngirim episode salah).
export function sortEpisodesAsc(episodes: Ep[]): Ep[] {
  return episodes
    .map((ep, i) => ({ ep, i }))
    .sort((a, b) => {
      const na = epNumOf(a.ep.title); const nb = epNumOf(b.ep.title)
      if (na == null && nb == null) return a.i - b.i
      if (na == null) return 1
      if (nb == null) return -1
      return na - nb || a.i - b.i
    })
    .map(x => x.ep)
}

// Gabungan SEMUA provider buat list tampil: dedupe per kunci episode
// (nomor judul kalau kebaca, else URL), prioritas urutan pool (anchor
// pemenang selalu di depan di `sources`, jadi anchor menang). Kenapa perlu:
// pemenang otakudesu One Piece cuma nyimpen 1100-1181 (84 eps) — Ep 1-1099
// cuma ada di animasu/oploverz/nimegami, jadi list tampil harus union,
// bukan list pemenang doang. Episode hasil merge URL-nya dari provider
// sumbernya sendiri; playEpFor tetap scrape downloads semua provider via
// `sources` + matchEp, jadi klik episode aman.
//
// ⚠️ UNCROSSABLE: URL hasil merge BISA dari provider lain. JANGAN pernah
// panggil api.downloads(ep.url, winnerProv) fallback di playEpFor pakai
// URL hasil merge — server.py _same_host() nolak beda host (400). Fallback
// downloads WAJIB pakai (ep.url, provAsli) pasangan kodim. Lihat
// playEpFor/loadResOpts — mereka pakai mergedDownloads dulu, fallback
// cuma jalan kalau merged kosong, dan merged kosong = semua provider
// gagal scrape, jadi fallback winner-downloads(ep.url) pun bakal 400
// buat episode dari provider lain. Amanin: fallback harus resolve prov
// dari `sources` yang URL-nya match ep.url persis.
export function mergeEpisodeLists(sources: SourceEps[]): Ep[] {
  const byKey = new Map<string, Ep>()
  for (const s of sources) {
    for (const ep of sortEpisodesAsc(s.eps)) {
      const n = epNumOf(ep.title)
      const key = n != null ? `n:${n}` : `u:${ep.url}`
      if (!byKey.has(key)) byKey.set(key, ep)
    }
  }
  return sortEpisodesAsc([...byKey.values()])
}

// Pecah list (yang udah ascending) jadi tab per K chunk CONSECUTIVE —
// chunk dari INDEX, bukan dari nomor episode mentah: daftar bisa bolong
// (missing number) atau ada special 12.5 yang bikin nomor tab labelnya
// meleset dari isi. Return window index; caller pakai buat slice.
export function epTabWindows(total: number, perTab = 50): { start: number; end: number; label: string }[] {
  const out: { start: number; end: number; label: string }[] = []
  for (let s = 0; s < total; s += perTab) {
    const e = Math.min(total, s + perTab) - 1 // inklusif
    out.push({ start: s, end: e, label: `${s + 1}-${e + 1}` })
  }
  return out
}

export const qOf = (label: string) => {
  const m = label.match(/^\[(\d+)p\]/i)
  return m ? parseInt(m[1], 10) : 0
}

// Resolusi terakhir yang diputar (persist lintas sesi): "720p" / "480p" /
// null (belum pernah pilih). Disimpan lowercase bracket key, sama kayak
// keyOf di changeRes.
export const LAST_RES_KEY = 'vartanime-last-res'
export const readLastRes = (): string | null => storage.get(LAST_RES_KEY)
export const saveLastRes = (label: string) => {
  const m = label.match(/^\[(.+?)\]/)?.[1]
  if (m) storage.set(LAST_RES_KEY, m.toLowerCase())
}

// Mega = prioritas TERAKHIR di semua jalur auto-play: stream-nya download
// file utuh di background (200MB+ buat satu episode) dan sering lambat.
// Deteksi dari label ("[720p] Mega 1") atau URL mega.nz — sama kayak
// routing server._play. Opsi yang ke-redirect ke Mega diam-diam (label
// pdrain/gdrive) nggak ketangkep di sini; itu dicegah di backend (_play
// nggak lagi fallback ke Mega tanpa label Mega).
export const isMegaOpt = (o: DownloadOpt) =>
  /mega/i.test(o.label) || /mega\.(nz|co\.nz)/i.test(o.url)

// Urutan try buat auto-play: resolusi terakhir dulu (semua server di grup
// itu, urutan mergedDownloads), baru resolusi lain tertinggi → terendah.
// Mega SELALU paling belakang di tiap grup (lastRes maupun rest) — cuma
// dicoba kalo semua server non-Mega gagal. MKV dibuang (browser ga bisa
// decode) — sama kayak modal lama/loadResOpts.
export function playOrder(opts: DownloadOpt[], lastRes: string | null): DownloadOpt[] {
  const live = opts.filter(o => !/mkv/i.test(o.label))
  const keyOf = (l: string) => (l.match(/^\[(.+?)\]/)?.[1] || '').toLowerCase()
  const megaLast = (arr: DownloadOpt[]) =>
    [...arr.filter(o => !isMegaOpt(o)), ...arr.filter(isMegaOpt)]
  const pref = lastRes ? live.filter(o => keyOf(o.label) === lastRes) : []
  const rest = live.filter(o => !pref.includes(o))
  return [...megaLast(pref), ...megaLast(rest)]
}

// Urutan kandidat buat ganti resolusi di tengah nonton: grup resolusi yang
// ditap dulu (Mega tetap terakhir di grupnya), lalu resolusi lain — Mega
// dari resolusi lain cuma masuk kalo grup yang ditap nggak punya non-Mega
// sama sekali (fallback terakhir, bukan cuma urutan belakang).
export function resChangeOrder(opts: DownloadOpt[], tappedLabel: string): DownloadOpt[] {
  const keyOf = (l: string) => (l.match(/^\[(.+?)\]/)?.[1] || '').toLowerCase()
  const group = opts.filter(o => keyOf(o.label) === keyOf(tappedLabel))
  const rest = opts.filter(o => keyOf(o.label) !== keyOf(tappedLabel))
  const megaLast = (arr: DownloadOpt[]) =>
    [...arr.filter(o => !isMegaOpt(o)), ...arr.filter(isMegaOpt)]
  const groupHasNonMega = group.some(o => !isMegaOpt(o))
  return [...megaLast(group), ...(groupHasNonMega ? rest.filter(o => !isMegaOpt(o)) : rest)]
}

// Gabung opsi dari semua provider: dedupe URL, urut kualitas tertinggi dulu
// (tie-breaker urutan pool), label kembar dikasih suffix provider biar bisa
// dibedain di dropdown.
function mergeOpts(raw: (DownloadOpt & { prov: string })[]): DownloadOpt[] {
  const seenUrl = new Set<string>()
  const uniq = raw.filter(o => {
    if (seenUrl.has(o.url)) return false
    seenUrl.add(o.url)
    return true
  })
  uniq.sort((a, b) =>
    qOf(b.label) - qOf(a.label) ||
    poolIdx(a.prov) - poolIdx(b.prov) ||
    a.label.localeCompare(b.label))
  const seenLabel = new Map<string, number>()
  return uniq.map(o => {
    const n = (seenLabel.get(o.label) ?? 0) + 1
    seenLabel.set(o.label, n)
    return n > 1 ? { label: `${o.label} (${o.prov})`, url: o.url } : { label: o.label, url: o.url }
  })
}

// Scrape downloads episode ini dari SEMUA plugin sumber secara paralel.
// onPartial dipanggil tiap satu provider selesai (progressive: yang cepat
// langsung tampil, yang lambat nyusul) dengan daftar yang sudah digabung.
export async function mergedDownloads(
  sources: SourceEps[], epIdx: number, anchorEp: Ep,
  onPartial?: (opts: DownloadOpt[]) => void,
): Promise<DownloadOpt[]> {
  const raw: (DownloadOpt & { prov: string })[] = []
  const jobs = sources.map(async s => {
    const ep = matchEp(s.eps, anchorEp.title, epIdx)
    if (!ep) return
    try {
      const r = await api.downloads(ep.url, s.prov)
      r.options?.forEach(o => raw.push({ ...o, prov: s.prov }))
    } catch { /* provider mati buat episode ini → dilewati */ }
    onPartial?.(mergeOpts(raw))
  })
  await Promise.allSettled(jobs)
  return mergeOpts(raw)
}

export interface Job {
  id: string
  title: string
  status: string
  done: number
  total: number
  error?: string
}

export interface UpdateInfo {
  version?: string
  current?: string
  update_available?: boolean
  notes?: string | null
  size?: number
  platform?: string
  error?: string | null
}

export interface UpdateJob {
  status: string // idle|running|done|failed
  done: number
  total: number
  error?: string | null
}

export interface PlayResp {
  stream?: string | null
  error?: string
  // Jalur Mega: stream TAK langsung — sid buat poll progress buffering-nya.
  sid?: number
  mega?: boolean
  pending?: boolean
  file_size?: number
}

export interface MegaProgress {
  sid: number
  downloaded: number
  file_size: number
  // Target buffer buat play (8MB / file_size kalo file kecil). pct dihitung
  // dari sini, BUKAN dari file_size — file 250MB bakal diam di 1-3%.
  buffer_target?: number
  pct: number
  ready: boolean
  done: boolean
  error?: string | null
}

export interface SourcesResp {
  sources: Record<string, string>
  candidates: [string, string, string][]
}

export interface DiscoverResp {
  items?: Item[]
  genres?: string[]
  results?: Item[]
}

export interface ContinueItem {
  series_id: number
  provider: string
  series_url: string
  title: string
  image: string
  ep_url: string
  ep_title: string
  ep_index: number
  position_sec: number
  duration_sec: number
  updated_at: number
}

export interface HistorySeries {
  series_id: number
  title: string
  image: string
  provider: string
  series_url: string
  anilist_id?: string | null
  last_ep_title: string
  last_position_sec: number
  last_updated_at: number
  eps_watching: number
  eps_completed: number
}

export interface EpisodeProgress {
  ep_index: number
  ep_url: string
  ep_title: string
  position_sec: number
  duration_sec: number
  status: 'watching' | 'completed'
  updated_at: number
}

export interface ProgressBody {
  provider: string
  series_url: string
  title: string
  image: string
  anilist_id?: string | null
  ep_url: string
  ep_title: string
  ep_index: number
  position_sec: number
  duration_sec: number
}

export interface ResumeResp {
  position_sec?: number
  duration_sec?: number
  status?: 'watching' | 'completed'
  ep_index?: number
}

let _webBase: string | null = null

// Base API di-resolve runtime, bukan build-time: native → host backend; web → cek dulu
// apakah page ini di-serve oleh kita (desktop/exe: same-origin, port apapun bisa acak →
// relative '' benar) atau di-serve expo dev (:8081, gak nge-proxy /api → fallback
// http://127.0.0.1:8756). Probe sekali, hasil di-cache.
export async function resolveBase(): Promise<string> {
  if (Platform.OS === 'android') return 'http://127.0.0.1:8756'  // backend tertanam (Chaquopy) di proses app
  if (Platform.OS !== 'web') return 'http://127.0.0.1:8756'
  if (process.env.EXPO_PUBLIC_API_URL) return process.env.EXPO_PUBLIC_API_URL
  if (_webBase !== null) return _webBase
  const origin = typeof window === 'undefined' ? '' : window.location.origin
  try {
    const r = await fetch(`${origin}/api/jobs`)
    if (r.ok && (r.headers.get('content-type') || '').includes('json')) { _webBase = ''; return '' }
    throw new Error('bukan backend vartanime')
  } catch {
    _webBase = 'http://127.0.0.1:8756'
    return _webBase
  }
}

async function get<T>(path: string): Promise<T> {
  const r = await fetch(`${await resolveBase()}${path}`)
  const j = await r.json()
  if (!r.ok) throw new Error(j.error || r.status)
  return j
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(`${await resolveBase()}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const j = await r.json()
  if (!r.ok) throw new Error(j.error || r.status)
  return j
}

export const api = {
  // Discovery (AniList): top|season|genre|search|latest|genres
  discover: (tab: string, params = '') =>
    get<DiscoverResp>(`/api/discover?tab=${tab}${params ? '&' + params : ''}`),
  // identitas discovery → detail URL provider (multi-provider). title wajib.
  resolve: (id: string, title: string, withCandidates = false) =>
    post<SourcesResp>('/api/resolve', { id, title, with_candidates: withCandidates }),
  info: (u: string, p: string) => get<{ info: AnimeInfo }>(`/api/info?url=${encodeURIComponent(u)}&provider=${p}`),
  episodes: (u: string, p: string, page?: number) => get<{ episodes: Ep[]; page?: number; pages_total?: number }>(`/api/episodes?url=${encodeURIComponent(u)}&provider=${p}${page ? '&page=' + page : ''}`),
  downloads: (u: string, p: string) => get<{ options: DownloadOpt[] }>(`/api/downloads?url=${encodeURIComponent(u)}&provider=${p}`),
  play: (u: string, l: string) => post<PlayResp>('/api/play', { server_url: u, label: l }),
  // Buffering Mega: poll persennya sampe ready (atau timeout/abort).
  megaProgress: (sid: number) => get<MegaProgress>(`/api/mega-progress/${sid}`),
  megaCancel: (sid: number) => get<{ ok: boolean }>(`/api/mega-cancel/${sid}`).catch(() => ({ ok: false })),
  download: (u: string, t: string, l?: string) => post<unknown>('/api/download', { server_url: u, title: t, label: l ?? '' }),
  jobs: () => get<{ jobs: Job[] }>('/api/jobs'),
  // Watch history (SQLite di backend)
  historyProgress: (body: ProgressBody) =>
    post<{ ok: boolean; status: string; series_id: number }>('/api/history/progress', body),
  continueWatching: (limit = 20) =>
    get<{ items: ContinueItem[] }>(`/api/history?tab=continue&limit=${limit}`),
  historySeries: (limit = 20, offset = 0) =>
    get<{ items: HistorySeries[] }>(`/api/history?tab=series&limit=${limit}&offset=${offset}`),
  historyDetailById: (seriesId: number) =>
    get<{ series: HistorySeries & { series_url: string }; episodes: EpisodeProgress[] }>(
      `/api/history/detail?series_id=${seriesId}`),
  historyDetailByKey: (provider: string, seriesUrl: string) =>
    get<{ series: HistorySeries & { series_url: string }; episodes: EpisodeProgress[] }>(
      `/api/history/detail?provider=${provider}&series_url=${encodeURIComponent(seriesUrl)}`),
  historyResume: (provider: string, seriesUrl: string, epUrl: string, epIndex?: number) =>
    get<ResumeResp>(
      `/api/history/resume?provider=${provider}&series_url=${encodeURIComponent(seriesUrl)}&ep_url=${encodeURIComponent(epUrl)}${epIndex !== undefined ? '&ep_index=' + epIndex : ''}`),
  historyClear: (seriesId?: number) =>
    post<{ ok: boolean }>('/api/history/clear', seriesId === undefined ? {} : { series_id: seriesId }),
  // In-app updater (GitHub Release): cek status, mulai download, poll job,
  // apply (windows: ganti exe + restart; android: installer sistem).
  updateStatus: () => get<UpdateInfo>('/api/update'),
  updateStart: () => post<{ ok: boolean; error?: string }>('/api/update/start', {}),
  updateJob: () => get<{ job: UpdateJob }>('/api/update/job'),
  updateApply: () => post<{ ok: boolean; error?: string; restarting?: boolean; installing?: boolean }>('/api/update/apply', {}),
}