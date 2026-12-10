import { clip } from '../lib/format'

/** Uzun matn (masalan, lavozim) — 50 belgigacha ko'rsatiladi, to'liq matn sichqoncha ustida (title) chiqadi. */
export default function ClipText({ text, max = 50 }: { text: string; max?: number }) {
  const short = clip(text, max)
  return <span title={short === text ? undefined : text}>{short}</span>
}
