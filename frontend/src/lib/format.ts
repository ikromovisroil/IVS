// Umumiy formatlash yordamchilari (raqam, ism bosh harflari, avatar rangi)

const numberFormat = new Intl.NumberFormat('ru-RU')

/** 12345.6 → "12 345,6"; null/undefined/NaN → "0" */
export function formatNumber(value: number | string | null | undefined): string {
  const n = typeof value === 'string' ? Number(value) : value
  if (n == null || !Number.isFinite(n)) return '0'
  return numberFormat.format(n)
}

/** Uzun matnni max belgigacha qisqartiradi: "…" bilan tugaydi (lavozimlar uchun, standart 50). */
export function clip(text: string | null | undefined, max = 50): string {
  const s = (text ?? '').trim()
  return s.length > max ? `${s.slice(0, max).trimEnd()}…` : s
}

/** "Ikromov Isroil" → "II"; bitta so'z → birinchi ikki harf */
export function initials(name: string | null | undefined): string {
  const parts = (name ?? '').trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return '?'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[1][0]).toUpperCase()
}

const AVATAR_COLORS = ['blue', 'purple', 'orange', 'green', 'teal', 'red', 'pink', 'sky', 'yellow'] as const
export type AvatarColor = (typeof AVATAR_COLORS)[number]

/** Bir xil id/kalit uchun doim bir xil rang */
export function avatarColor(key: string | number | null | undefined): AvatarColor {
  const s = String(key ?? '')
  let h = 0
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0
  return AVATAR_COLORS[Math.abs(h) % AVATAR_COLORS.length]
}

/** Jadvalda uzun material nomining dastlabki 50 belgisi (to'liq nom — title/batafsil oynada). */
export const NAME_LIMIT = 50
export const shortName = (name: string) => (name.length > NAME_LIMIT ? `${name.slice(0, NAME_LIMIT).trimEnd()}…` : name)

/** Tuzilma ro'yxatlari (tashkilot, hudud, departament, boshqarma, bo'lim) — id bo'yicha, ya'ni yaratilgan tartibda. */
export function sortById<T extends { id: number }>(xs: T[] | undefined): T[] {
  return [...(xs ?? [])].sort((a, b) => a.id - b.id)
}
