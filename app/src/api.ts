// Client API — mirror ui/src/api.js, tapi base URL absolut (RN gak punya proxy Vite).
// Backend: vartanime/server.py (jalanin: `python -m vartanime`), port 8756, bind 127.0.0.1.
//   - Emulator Android: 10.0.2.2 = loopback host → otomatis.
//   - Device fisik/Expo Go di HP: set EXPO_PUBLIC_API_URL=http://<IP-LAN-host>:8756
//     (dan server harus bind 0.0.0.0 dulu supaya kebuka dari HP).
import { Platform } from 'react-native'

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

export interface Job {
  id: string
  title: string
  status: string
  done: number
  total: number
  error?: string
}

export interface PlayResp {
  stream?: string
  error?: string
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
  episodes: (u: string, p: string) => get<{ episodes: Ep[] }>(`/api/episodes?url=${encodeURIComponent(u)}&provider=${p}`),
  downloads: (u: string, p: string) => get<{ options: DownloadOpt[] }>(`/api/downloads?url=${encodeURIComponent(u)}&provider=${p}`),
  play: (u: string, l: string) => post<PlayResp>('/api/play', { server_url: u, label: l }),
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
}