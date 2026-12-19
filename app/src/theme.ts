// Design tokens — cermin :root dari ui/src/style.css
// `dark` = palet river-blue lama (default). `light` = turunan terang dari hue yang sama.
export type ThemeName = 'dark' | 'light'
// Widened literal types — `as const` per palet bikin field beda ('light' vs 'dark') nggak assignable.
export interface Theme {
  bg: string; bg2: string; card: string; card2: string; fg: string; fgDim: string; muted: string
  primary: string; primaryV2: string; primary2: string; accent: string; accent2: string
  danger: string; green: string; border: string; borderGlow: string; black: string; white: string
  scrim: string; scrimSoft: string; heroVeil: string; heroVeilMid: string; heroVeilFar: string
  heroArrowBg: string; popPlayBg: string; footerVeil: string; ghostBg: string; heroCoverBorder: string
  heroSegIdle: string; heroSegOn: string; glow1: string; glow2: string
  gradText: [string, string]; statusBar: 'light' | 'dark'
}

export const dark = {
  bg: '#062635',
  bg2: '#0A3448',
  card: '#0C3E55',
  card2: '#114B66',
  fg: '#F0F9FF',
  fgDim: '#9FC6DA',
  muted: '#6390A8',
  primary: '#0284C7',
  primaryV2: '#0EA5E9',
  primary2: '#38BDF8',
  accent: '#22D3EE',
  accent2: '#06B6D4',
  danger: '#FB7185',
  green: '#22C55E',
  border: 'rgba(255,255,255,0.08)',
  borderGlow: 'rgba(56,189,248,0.35)',
  black: '#000',
  white: '#fff',
  // token-pair utk scrim/veil/glow — nilainya RGBA hue bg biar nyatu sama palet
  scrim: 'rgba(6,38,53,0.7)',
  scrimSoft: 'rgba(6,38,53,0.5)',
  heroVeil: 'rgba(6,38,53,0.92)',
  heroVeilMid: 'rgba(6,38,53,0.6)',
  heroVeilFar: 'rgba(6,38,53,0.25)',
  heroArrowBg: 'rgba(6,38,53,0.5)',
  popPlayBg: 'rgba(6,38,53,0.4)',
  footerVeil: 'rgba(0,0,0,0.4)',
  ghostBg: 'rgba(255,255,255,0.06)',
  heroCoverBorder: 'rgba(255,255,255,0.14)',
  heroSegIdle: 'rgba(255,255,255,0.22)',
  heroSegOn: 'rgba(255,255,255,0.4)',
  glow1: 'rgba(2,132,199,0.12)',
  glow2: 'rgba(34,211,238,0.06)',
  // GradText default — di light palet gradient terang (#38BDF8) nyaris tak terbaca di bg terang
  gradText: ['#0284C7', '#0891B2'] as [string, string],
  statusBar: 'light' as const,
}

export const light: Theme = {
  bg: '#F0F9FF',
  bg2: '#E0F2FE',
  card: '#FFFFFF',
  card2: '#E0F2FE',
  fg: '#082F45',
  fgDim: '#2F5E79',
  muted: '#4E7189',
  primary: '#0284C7',
  primaryV2: '#0EA5E9',
  primary2: '#0284C7',
  accent: '#0891B2',
  accent2: '#06B6D4',
  danger: '#E11D48',
  green: '#15803D',
  border: 'rgba(8,47,69,0.10)',
  borderGlow: 'rgba(2,132,199,0.40)',
  black: '#000',
  white: '#fff',
  scrim: 'rgba(8,47,69,0.45)',
  scrimSoft: 'rgba(8,47,69,0.35)',
  heroVeil: 'rgba(240,249,255,0.92)',
  heroVeilMid: 'rgba(240,249,255,0.6)',
  heroVeilFar: 'rgba(240,249,255,0.25)',
  heroArrowBg: 'rgba(255,255,255,0.65)',
  popPlayBg: 'rgba(8,47,69,0.35)',
  footerVeil: 'rgba(8,47,69,0.08)',
  ghostBg: 'rgba(8,47,69,0.06)',
  heroCoverBorder: 'rgba(8,47,69,0.14)',
  heroSegIdle: 'rgba(8,47,69,0.18)',
  heroSegOn: 'rgba(8,47,69,0.45)',
  glow1: 'rgba(2,132,199,0.10)',
  glow2: 'rgba(34,211,238,0.07)',
  gradText: ['#0284C7', '#0891B2'],
  statusBar: 'dark',
}

export const themes: Record<ThemeName, Theme> = { dark, light }

// `useTheme`/`ThemeCtx` tinggal di App.tsx (butuh React) — naming nyatu sama ini.
export const C: Theme = dark

export const R = { lg: 16, sm: 10 }

// Font — @expo-google-fonts (Outfit 500/700/800 + Rubik 400/500/600, sama dgn set Google Fonts di ui/index.html)
export const F = {
  head: 'Outfit_800ExtraBold',
  headBold: 'Outfit_700Bold',
  headMed: 'Outfit_500Medium',
  body: 'Rubik_400Regular',
  bodyMed: 'Rubik_500Medium',
  bodySemibold: 'Rubik_600SemiBold',
}

// Storage tema: localStorage di web, AsyncStorage di native.
// AsyncStorage = dep baru (@react-native-async-storage/async-storage).
// Ponytail: dynamic require -> native tanpa dep ini tetap jalan (fallback no-persist),
// typecheck/web gak kena. Install dep-nya biar preferensi awet di native.
export const THEME_KEY = 'vartanime-theme'

interface KV { getItem(k: string): string | null; setItem(k: string, v: string): void }

export const storage = {
  get(k: string): string | null {
    try { return kv().getItem(k) } catch { return null }
  },
  set(k: string, v: string): void {
    try { kv().setItem(k, v) } catch { /* best-effort */ }
  },
}

function kv(): KV {
  if (typeof globalThis !== 'undefined' && 'localStorage' in globalThis) {
    return {
      getItem: k => globalThis.localStorage.getItem(k),
      setItem: (k, v) => globalThis.localStorage.setItem(k, v),
    }
  }
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  const mod = require('@react-native-async-storage/async-storage')
  const AS = (mod?.default ?? mod) as { getItem(k: string): Promise<string | null>; setItem(k: string, v: string): Promise<void> }
  return {
    // AsyncStorage.getItem itu async; ponytail: di native tema dibaca via promise
    // terpisah di AppInner (readThemeAsync), jalur sinkron ini cuma fallback web.
    getItem: () => null,
    setItem: (k, v) => { void AS.setItem(k, v) },
  }
}

// Baca tema di native (async). Di web langsung dari localStorage.
export async function readThemeAsync(): Promise<ThemeName | null> {
  const v = storage.get(THEME_KEY)
  if (v === 'dark' || v === 'light') return v
  if (typeof globalThis !== 'undefined' && 'localStorage' in globalThis) return null
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const mod = require('@react-native-async-storage/async-storage')
    const AS = (mod?.default ?? mod) as { getItem(k: string): Promise<string | null> }
    const nv = await AS.getItem(THEME_KEY)
    return nv === 'dark' || nv === 'light' ? nv : null
  } catch { return null }
}