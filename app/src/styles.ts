// StyleSheet — port ui/src/style.css ke layout mobile (setara @media max-width:900px,
// target utama RN: HP). Desktop-wide layout tdk relevan utk native.
// Dibangun per-tema (createStyles) — App.tsx pilih sheet sesuai tema aktif via useTheme.
import { Platform, StyleSheet } from 'react-native'
import type { TextStyle } from 'react-native'
import type { Theme } from './theme'
import { R, F } from './theme'

// Skala UI berbasis lebar layar — semua ukuran elemen proporsional thd
// viewport, bukan fixed pixel. Di desktop (>=900) skala jenuh di 1.25 biar
// elemen nggak raksasa di monitor lebar; di HP 360 skala 0.92.
export interface UiScale {
  /** faktor skala umum (padding/font/icon) */
  k: number
  /** lebar konten efektif (wrap max 1200 dikurangi padding 40) */
  cw: number
  /** lebar kartu rail — ~29% viewport, clamp 96..180 */
  railW: number
  /** lebar kartu grid — hasil gridLayout */
  gridW: number
  /** gap grid */
  gridGap: number
  /** lebar cover hero (mobile ~26% viewport) */
  heroCoverW: number
  /** fontSize judul hero */
  heroTitle: number
}

// Padding horizontal s.wrap per sisi — SATU sumber kebenaran buat lebar konten.
// Dulu gridLayout asumsi 40px fixed padahal wrap = round(20*k) (k naik >390px),
// jadi total kartu overflow 2px+ dan kolom terakhir wrap ke baris bawah.
export function wrapPad(width: number, desktop: boolean) {
  const k = desktop ? 1.25 : Math.min(1.08, Math.max(0.85, Math.max(width, 1) / 390))
  return Math.round(20 * k)
}

export function computeUi(width: number, desktop: boolean): UiScale {
  const vw = Math.max(width, 1)
  const cw = Math.min(vw, 1200) - 2 * wrapPad(vw, desktop)
  const k = desktop ? 1.25 : Math.min(1.08, Math.max(0.85, vw / 390))
  const gridGap = vw <= 480 ? 10 : 18
  const minCard = vw <= 480 ? 100 : 160
  const cols = vw <= 480 ? (cw >= 300 ? 3 : 2) : Math.max(2, Math.floor((cw + gridGap) / (minCard + gridGap)))
  const gridW = (cw - gridGap * (cols - 1)) / cols
  const railW = desktop ? 165 : Math.min(180, Math.max(96, vw * 0.29))
  const heroCoverW = desktop
    ? Math.min(230, Math.max(150, vw * 0.22))
    : Math.min(180, Math.max(96, vw * 0.26))
  const heroTitle = desktop
    ? Math.min(57.6, Math.max(35.2, vw * 0.055))
    : Math.min(40, Math.max(24, vw * 0.075))
  return { k, cw, railW, gridW, gridGap, heroCoverW, heroTitle }
}

export function createStyles(C: Theme, ui: UiScale) {
  const k = ui.k
  // Lebar cover detail — numerik eksplisit (bukan % + aspectRatio): di parent
  // alignItems:'center' lebarnya shrink-to-fit, % jadi circular dan cover gepeng.
  const detailPosterW = Math.min(240, Math.max(150, ui.cw * 0.55))
  return StyleSheet.create({
  // ── Root ──────────────────────────────────────────────
  app: { flex: 1, backgroundColor: C.bg },
  scroll: { flex: 1 },

  wrap: { paddingHorizontal: Math.round(20 * k), width: '100%', maxWidth: 1200, alignSelf: 'center' },
  pagePad: { paddingTop: 28, paddingBottom: 64 },

  // ── Topbar (sticky → fixed di atas ScrollView) ────────
  topbar: {
    backgroundColor: C.bg,
    borderBottomWidth: 1,
    borderBottomColor: C.border,
    paddingHorizontal: Math.round(20 * k),
    paddingVertical: Math.round(10 * k),
    gap: 10,
  },
  topbarInner: {
    width: '100%', maxWidth: 1200, alignSelf: 'center',
    flexDirection: 'row', alignItems: 'center', gap: 16,
    height: 64, paddingHorizontal: 0,
  },
  topbarRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  logo: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  logoMark: {
    width: 34, height: 34, borderRadius: 10,
    alignItems: 'center', justifyContent: 'center',
    boxShadow: '0 4px 18px rgba(2,132,199,0.45)',
    elevation: 6,
  },
  logoText: { fontFamily: F.head, fontSize: 18, letterSpacing: 0.5, color: C.fg },
  // Badge "(update tersedia)" di kanan logo — kecil, merah, biar mata
  // langsung nangkep tanpa teriak. Klik → modal update nongol lagi.
  updateBadge: { fontFamily: F.bodySemibold, fontSize: 11, color: C.danger, marginLeft: -6 },
  iconBtn: {
    width: 40, height: 40, borderRadius: 20,
    alignItems: 'center', justifyContent: 'center',
  },
  tabs: { flexGrow: 0 },
  tabsInner: {
    flexDirection: 'row', gap: 4,
    backgroundColor: C.card, borderWidth: 1, borderColor: C.border,
    borderRadius: 999, padding: 4, alignSelf: 'flex-start',
  },
  tab: { height: 30, paddingHorizontal: 16, borderRadius: 999, alignItems: 'center', justifyContent: 'center', overflow: 'hidden' },
  tabFill: { position: 'absolute', top: 0, bottom: 0, left: 0, right: 0 },
  tabText: { fontFamily: F.bodyMed, fontSize: 13, color: C.fgDim },
  tabOnText: { fontFamily: F.bodyMed, fontSize: 13, color: C.white },
  searchBox: {
    flexDirection: 'row', alignItems: 'center', gap: 4,
    backgroundColor: C.card, borderWidth: 1, borderColor: C.border,
    borderRadius: 999, paddingLeft: 16, paddingRight: 4, height: 40,
  },
  // outlineStyle web: RN types cuma kenal solid/dotted/dashed — 'none' valid di CSS
  searchInput: {
    flex: 1, fontFamily: F.body, fontSize: 14, color: C.fg, paddingVertical: 0,
    ...(Platform.OS === 'web' ? { outlineStyle: 'none' as unknown as TextStyle['outlineStyle'] } : {}),
  },
  searchBtn: {
    width: 32, height: 32, borderRadius: 16,
    alignItems: 'center', justifyContent: 'center',
  },
  // Filter episode ketik (anime >24 eps) — box search yang sama, jarak ke grid di bawahnya
  epFilterBox: { marginTop: 12, marginBottom: 16, maxWidth: 480 },

  // ── Bottom nav (mobile) + sub-tabs ────────────────────
  // ponytail: paddingBottom fixed, no safe-area dep — kalo gesture-bar HP
  // nutupin label, sesuaikan di sini (Topbar pakai pola inset yg sama).
  bottomNav: {
    flexDirection: 'row', backgroundColor: C.bg,
    borderTopWidth: 1, borderTopColor: C.border,
    paddingHorizontal: 8, paddingTop: 6, paddingBottom: 10,
  },
  bottomTab: { flex: 1, alignItems: 'center', gap: 3, paddingVertical: 4 },
  bottomTabText: { fontFamily: F.bodyMed, fontSize: 11, color: C.muted },
  bottomTabTextOn: { fontFamily: F.bodyMed, fontSize: 11, color: C.primary2 },
  subTabs: { marginBottom: 16 },

  // ── Hero ──────────────────────────────────────────────
  hero: { minHeight: Math.round(480 * k), justifyContent: 'center', overflow: 'hidden' },
  heroBackdrop: { ...StyleSheet.absoluteFill },
  heroBg: { width: '100%', height: '100%' },
  heroVeilH: { ...StyleSheet.absoluteFill },
  heroVeilV: { position: 'absolute', left: 0, right: 0, bottom: 0, top: 0 },
  heroContent: {
    flexDirection: 'row', alignItems: 'flex-end',
    width: '100%', maxWidth: 1080, alignSelf: 'center',
    paddingHorizontal: Math.round(20 * k), paddingTop: Math.round(48 * k), paddingBottom: Math.round(88 * k),
  },
  heroText: { flex: 1 },
  heroChip: {
    flexDirection: 'row', alignItems: 'center', alignSelf: 'flex-start', gap: 8,
    paddingVertical: 6, paddingHorizontal: 14, borderRadius: 999,
    backgroundColor: 'rgba(2,132,199,0.14)', borderWidth: 1, borderColor: 'rgba(56,189,248,0.3)',
  },
  heroChipDot: { width: 8, height: 8, borderRadius: 4, backgroundColor: C.green, boxShadow: '0 0 8px rgba(34,197,94,1)' },
  heroChipText: { fontFamily: F.bodySemibold, fontSize: 12, letterSpacing: 1, textTransform: 'uppercase', color: C.primary2 },
  heroTitle: { fontFamily: F.head, fontSize: ui.heroTitle, lineHeight: 40, letterSpacing: -0.5, color: C.fg, marginTop: 16, marginBottom: 12 },
  heroSynopsis: { fontFamily: F.body, fontSize: 14, lineHeight: 21, color: C.fgDim, marginBottom: 24, maxWidth: '100%' },
  heroActions: { flexDirection: 'row', gap: 12, flexWrap: 'wrap' },
  heroCover: {
    width: 140, aspectRatio: 2 / 3, borderRadius: 14,
    borderWidth: 1, borderColor: C.heroCoverBorder,
    boxShadow: '0 24px 60px rgba(0,0,0,0.55), 0 0 0 1px rgba(56,189,248,0.22)',
    elevation: 12,
  },
  heroSegs: { position: 'absolute', bottom: 20, left: 0, right: 0, flexDirection: 'row', justifyContent: 'center', gap: 6 },
  heroSeg: { width: 44, height: 4, borderRadius: 2, backgroundColor: C.heroSegIdle, overflow: 'hidden' },
  heroSegFill: { width: '100%', height: '100%', backgroundColor: 'transparent' },

  // ── Hero arrows (desktop only, .hero-arrow) ───────────
  heroArrow: {
    position: 'absolute', top: '50%', marginTop: -22, zIndex: 5,
    width: 44, height: 44, borderRadius: 22,
    alignItems: 'center', justifyContent: 'center',
    backgroundColor: C.heroArrowBg, borderWidth: 1, borderColor: C.border,
  },
  heroArrowText: { fontFamily: F.body, fontSize: 22, color: C.fg },
  heroArrowLeft: { left: 16 },
  heroArrowRight: { right: 16 },

  // ── Rail arrows (desktop only, .rail-btn) ─────────────
  railBtn: {
    width: 40, height: 40, borderRadius: 20,
    alignItems: 'center', justifyContent: 'center',
    backgroundColor: C.card, borderWidth: 1, borderColor: C.border,
  },
  railBtnText: { fontFamily: F.body, fontSize: 20, color: C.fgDim, lineHeight: 24 },
  railBtnDisabled: { opacity: 0.35 },

  // ── Section ───────────────────────────────────────────
  sectionHead: { flexDirection: 'row', alignItems: 'center', gap: 12, marginBottom: 16 },
  sectionTitle: {
    fontFamily: F.headBold, fontSize: 22, letterSpacing: -0.3, color: C.fg,
  },
  sectionTitleRow: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: 10 },
  sectionIcon: {
    width: 34, height: 34, borderRadius: 10,
    alignItems: 'center', justifyContent: 'center',
    backgroundColor: 'rgba(2,132,199,0.14)', borderWidth: 1, borderColor: 'rgba(56,189,248,0.25)',
  },

  // ── Chips ─────────────────────────────────────────────
  chips: { flexDirection: 'row', gap: 8, marginBottom: 16 },
  chip: {
    height: 36, paddingHorizontal: 18, borderRadius: 999,
    alignItems: 'center', justifyContent: 'center',
    backgroundColor: C.card, borderWidth: 1, borderColor: C.border, overflow: 'hidden',
  },
  chipText: { fontFamily: F.bodyMed, fontSize: 13, color: C.fgDim },
  chipOnText: { fontFamily: F.bodyMed, fontSize: 13, color: C.white },

  // ── Cards & grids ─────────────────────────────────────
  grid: { flexDirection: 'row', flexWrap: 'wrap', rowGap: 18, columnGap: 12, marginTop: 16 },
  card: {},
  cardPoster: { position: 'relative' },
  epBadge: {
    position: 'absolute', top: 8, right: 8, zIndex: 2,
    paddingVertical: 4, paddingHorizontal: 10, borderRadius: 999, overflow: 'hidden',
    boxShadow: '0 4px 14px rgba(34,211,238,0.5)',
  },
  epBadgeText: { fontFamily: F.headBold, fontSize: 11, letterSpacing: 0.5, color: C.white },
  cardBody: { paddingHorizontal: 4, paddingTop: 10 },
  cardTitle: { fontFamily: F.bodyMed, fontSize: 14, lineHeight: 18.9, color: C.fg },
  cardSub: { fontFamily: F.body, fontSize: 12, color: C.muted, marginTop: 2 },
  cardMeta: { fontFamily: F.body, fontSize: 12, color: C.muted, marginTop: 2 },
  poster: {
    aspectRatio: 2 / 3, borderRadius: R.lg, overflow: 'hidden',
    backgroundColor: C.card, borderWidth: 1, borderColor: C.border,
  },
  posterPlaceholder: { alignItems: 'center', justifyContent: 'center' },
  posterPhText: { fontFamily: F.head, fontSize: 22, color: C.muted },

  // ── Rail ──────────────────────────────────────────────
  rail: { paddingVertical: 4, paddingBottom: 12, gap: 18 },
  railCard: { width: Math.round(ui.railW) },

  // ── Rank card ─────────────────────────────────────────
  rankCard: {
    width: '100%',
    flexDirection: 'row', alignItems: 'center', gap: 14, padding: 10,
    backgroundColor: C.card, borderWidth: 1, borderColor: C.border, borderRadius: R.lg,
  },
  popRank: { width: 40, textAlign: 'center' },
  popPoster: { width: Math.round(ui.railW * 0.39), height: Math.round(ui.railW * 0.53), position: 'relative' },
  popPlay: {
    position: 'absolute', top: 0, bottom: 0, left: 0, right: 0,
    alignItems: 'center', justifyContent: 'center',
    backgroundColor: C.popPlayBg, borderRadius: R.sm,
    // web: opacity 0 sampai hover — mobile tak ada hover, jadi sengaja disembunyikan
    opacity: 0,
  },
  popBody: { flex: 1, gap: 4 },
  popTitle: { fontFamily: F.bodyMed, fontSize: 14, color: C.fg },
  popMeta: { fontFamily: F.body, fontSize: 12, color: C.muted },
  popGo: { marginLeft: 4 },

  // ── Skeletons ─────────────────────────────────────────
  skeletonPoster: { aspectRatio: 2 / 3, borderRadius: R.lg, backgroundColor: C.card },
  skeletonLine: { height: 12, borderRadius: 6, backgroundColor: C.card, marginTop: 10 },
  skeletonLineShort: { width: '55%' },

  // ── Detail ────────────────────────────────────────────
  back: { marginBottom: 24 },
  detailHero: {
    gap: 28, padding: 24,
    backgroundColor: C.card, borderWidth: 1, borderColor: C.border, borderRadius: 20, overflow: 'hidden',
  },
  detailPosterWrap: { alignItems: 'center' },
  detailPoster: {
    // ponytail: width+height numerik, jangan %/aspectRatio — parent shrink-to-fit bikin gepeng
    width: Math.round(detailPosterW), height: Math.round(detailPosterW * 1.5), borderRadius: R.lg, overflow: 'hidden',
    borderWidth: 1, borderColor: C.border,
    boxShadow: '0 12px 40px rgba(0,0,0,0.45)',
    elevation: 10,
  },
  detailPosterPh: { alignItems: 'center', justifyContent: 'center' },
  detailPhText: { fontFamily: F.head, fontSize: 28, color: C.muted },
  detailTitle: { fontFamily: F.head, fontSize: Math.max(20, Math.round(ui.heroTitle * 0.72)), lineHeight: 32, letterSpacing: -0.4, color: C.fg, marginTop: 14, marginBottom: 10 },
  detailSynopsis: { fontFamily: F.body, fontSize: 14, lineHeight: 21, color: C.fgDim, marginBottom: 16 },
  detailMeta: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 18 },
  pill: {
    paddingVertical: 5, paddingHorizontal: 14, borderRadius: 999,
    backgroundColor: 'rgba(2,132,199,0.12)', borderWidth: 1, borderColor: 'rgba(56,189,248,0.25)',
  },
  pillText: { fontFamily: F.bodyMed, fontSize: 12, color: C.primary2 },
  detailActions: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },

  // ── Episode list ──────────────────────────────────────
  // auto-fill grid: min card 260px, wrap otomatis di semua ukuran layar
  // (desktop 4 kolom, tablet 2-3, HP 1) — pakai CSS, bukan hitung kolom manual
  eps: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  ep: {
    flexDirection: 'row', alignItems: 'center', gap: 12,
    flexGrow: 1, flexBasis: 260, flexShrink: 1, minWidth: 0,
    paddingVertical: 12, paddingHorizontal: 16, borderRadius: R.sm,
    backgroundColor: C.card, borderWidth: 1, borderColor: C.border,
  },
  epNum: { fontFamily: F.headBold, fontSize: 13, color: C.muted, width: 28 },
  epTitle: { flex: 1, fontFamily: F.body, fontSize: 14, color: C.fg },
  epGo: { marginLeft: 4 },

  // ── Modal ─────────────────────────────────────────────
  modalOverlay: { flex: 1, backgroundColor: C.scrim, justifyContent: 'center', padding: 20 },
  modalCard: {
    maxHeight: '80%', padding: 20,
    width: '100%', maxWidth: 520, alignSelf: 'center',
    backgroundColor: C.card, borderWidth: 1, borderColor: C.border, borderRadius: R.lg,
    boxShadow: '0 30px 80px rgba(0,0,0,0.6)',
    elevation: 16,
  },
  optsHead: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 14 },
  optsTitle: { fontFamily: F.headBold, fontSize: 16, color: C.fg, flex: 1 },
  modalBody: {},

  // ── Ganti resolusi mid-play ───────────────────────────
  resBar: { flexDirection: 'row', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginTop: 10 },
  resLabel: { fontFamily: F.bodySemibold, fontSize: 13, color: C.fgDim },
  resChip: {
    paddingVertical: 6, paddingHorizontal: 12, borderRadius: 999,
    backgroundColor: C.bg2, borderWidth: 1, borderColor: C.border,
  },
  resChipOn: { backgroundColor: 'rgba(2,132,199,0.16)', borderColor: C.primary },
  resChipText: { fontFamily: F.bodySemibold, fontSize: 12, color: C.fgDim },
  resChipTextOn: { color: C.primary2 },
  // Warning stream Mega (prioritas terakhir, buffering lama + full-file bg).
  megaWarn: { fontFamily: F.bodySemibold, fontSize: 12, color: C.danger },

  // ── Server options ────────────────────────────────────
  optGroup: {
    flexDirection: 'row', alignItems: 'center', gap: 10,
    paddingVertical: 10, paddingHorizontal: 12,
    backgroundColor: C.bg2, borderWidth: 1, borderColor: C.border, borderRadius: R.sm,
  },
  optGroupTitle: { flex: 0, minWidth: 52, fontFamily: F.headBold, fontSize: 13, letterSpacing: 0.5, color: C.primary2 },
  rselectBtn: {
    flex: 1, minWidth: 0,
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8,
    height: 38, paddingHorizontal: 12, backgroundColor: C.bg2,
    borderWidth: 1, borderColor: C.border, borderRadius: 10,
  },
  rselectText: { flex: 1, fontFamily: F.bodySemibold, fontSize: 13, color: C.fg },
  rselectBackdrop: { flex: 1, backgroundColor: C.scrimSoft, justifyContent: 'center', padding: 24 },
  rselectSheet: { backgroundColor: C.bg2, borderWidth: 1, borderColor: C.border, borderRadius: 12, padding: 6, overflow: 'hidden', width: '100%', maxWidth: 420, alignSelf: 'center' },
  rselectItem: { paddingVertical: 12, paddingHorizontal: 12, borderRadius: 8 },
  rselectItemOn: { backgroundColor: 'rgba(2,132,199,0.16)' },
  rselectItemText: { fontFamily: F.bodyMed, fontSize: 13, color: C.fgDim },
  rselectItemOnText: { fontFamily: F.headBold, fontSize: 13, color: C.primary2 },
  optBtns: { flexDirection: 'row', justifyContent: 'flex-end', gap: 8 },

  // ── Player ────────────────────────────────────────────
  player: {},
  video: {
    width: '100%', aspectRatio: 16 / 9, borderRadius: R.lg,
    backgroundColor: C.black, borderWidth: 1, borderColor: C.border, overflow: 'hidden',
    boxShadow: '0 12px 40px rgba(0,0,0,0.45)',
  },

  epNav: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    paddingVertical: 10, marginTop: 8, gap: 8,
  },
  epNavTitle: {
    fontFamily: F.bodyMed, fontSize: 13, color: C.fgDim,
    textAlign: 'center', flex: 1,
  },

  // ── Toasts / busy / jobs ──────────────────────────────
  toast: {
    position: 'absolute', top: 76, alignSelf: 'center', zIndex: 100, maxWidth: '92%',
    flexDirection: 'row', alignItems: 'center', gap: 12,
    paddingVertical: 12, paddingHorizontal: 16, borderRadius: 999,
    backgroundColor: C.card2, borderWidth: 1, borderColor: C.border,
    boxShadow: '0 12px 40px rgba(0,0,0,0.45)',
    elevation: 8,
  },
  toastText: { flex: 1, fontFamily: F.body, fontSize: 14, color: C.fg },
  errorToast: { borderColor: 'rgba(251,113,133,0.5)' },
  spinner: {
    width: 16, height: 16, borderRadius: 8,
    borderWidth: 2, borderColor: C.card2, borderTopColor: C.primary2,
  },
  jobToasts: { position: 'absolute', bottom: 76, left: 16, zIndex: 100, gap: 8 },
  jobToast: {
    width: '100%', maxWidth: Math.min(280, ui.cw), paddingVertical: 12, paddingHorizontal: 14,
    backgroundColor: C.card2, borderWidth: 1, borderColor: C.border, borderRadius: R.sm,
    boxShadow: '0 12px 40px rgba(0,0,0,0.45)',
    elevation: 8,
  },
  jobTitle: { fontFamily: F.bodyMed, fontSize: 13, color: C.fg, marginBottom: 8 },
  bar: { height: 6, borderRadius: 3, backgroundColor: C.bg, overflow: 'hidden' },
  barFill: { height: '100%', borderRadius: 3 },
  continueBar: { marginTop: 8 },
  epDoneBadge: { color: C.accent },
  dim: { fontFamily: F.body, fontSize: 12, color: C.muted },
  badText: { fontFamily: F.body, fontSize: 12, color: C.danger },

  // ── Misc text ─────────────────────────────────────────
  hint: { fontFamily: F.body, fontSize: 14, color: C.fgDim },
  hintCenter: { textAlign: 'center', paddingVertical: 40 },
  hintCenterBad: { color: C.danger },

  // ── Buttons ───────────────────────────────────────────
  btn: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8,
    height: 46, paddingHorizontal: 22, borderRadius: 999,
  },
  btnSmall: { height: 38, paddingHorizontal: 16 },
  btnTextSmall: { fontFamily: F.bodySemibold, fontSize: 13 },
  btnPrimary: { overflow: 'hidden', boxShadow: '0 6px 24px rgba(2,132,199,0.45)', elevation: 6 },
  btnPrimaryText: { fontFamily: F.bodySemibold, fontSize: 14, color: C.white },
  btnGhost: { backgroundColor: C.ghostBg, borderWidth: 1, borderColor: C.border },
  btnGhostText: { fontFamily: F.bodySemibold, fontSize: 14, color: C.fg },
  btnPlay: { overflow: 'hidden', boxShadow: '0 6px 24px rgba(34,211,238,0.4)', elevation: 6 },
  btnPlayText: { fontFamily: F.bodySemibold, fontSize: 13, color: C.white },
  btnDisabled: { opacity: 0.5 },

  // ── Footer ────────────────────────────────────────────
  footer: { marginTop: 48, paddingTop: 48, paddingBottom: 28, paddingHorizontal: 20, borderTopWidth: 1, borderTopColor: C.border, overflow: 'hidden' },
  footerGrid: { width: '100%', maxWidth: 1200, alignSelf: 'center' },
  footerCol: { gap: 8 },
  footerLinkText: { fontFamily: F.body, fontSize: 14, color: C.muted },
  footerTitle: { fontFamily: F.headBold, fontSize: 14, letterSpacing: 0.5, textTransform: 'uppercase', color: C.fgDim, marginBottom: 12 },
  footerCopy: { fontFamily: F.body, fontSize: 13, color: C.muted, textAlign: 'center', marginTop: 32 },
  footerCopyText: { fontFamily: F.body, fontSize: 13, color: C.muted },
  })
}