// Fasl bezaklari: qishda qor, bahorda gul va yashil barg, yozda quyosh, kuzda sariq barglar.
// Fasl qurilma sanasidan aniqlanadi; foydalanuvchi sozlamalarda o'chirib qo'yishi mumkin (shu brauzerda saqlanadi).
import { useSyncExternalStore } from 'react'

export type Season = 'winter' | 'spring' | 'summer' | 'autumn'

const SEASONS: Season[] = ['winter', 'spring', 'summer', 'autumn']
const KEY = 'ivs.season'
const listeners = new Set<() => void>()

/** Dekabr–fevral qish, mart–may bahor, iyun–avgust yoz, sentabr–noyabr kuz */
export function seasonOf(date: Date): Season {
  return SEASONS[Math.floor(((date.getMonth() + 1) % 12) / 3)]
}

/** Yangi yil kunlari (15-dekabr – 14-yanvar): logotipda qor parchasi o'rniga qizil qalpoqcha */
export function isNewYear(date: Date): boolean {
  const [m, d] = [date.getMonth(), date.getDate()]
  return (m === 11 && d >= 15) || (m === 0 && d <= 14)
}

/** Joriy fasl. Dev serverda boshqasini ko'rish uchun: ?fasl=spring */
export function currentSeason(): Season {
  if (import.meta.env.DEV) {
    const forced = new URLSearchParams(window.location.search).get('fasl') as Season | null
    if (forced && SEASONS.includes(forced)) return forced
  }
  return seasonOf(new Date())
}

let enabled = readEnabled()

function readEnabled(): boolean {
  try {
    return localStorage.getItem(KEY) !== 'off'
  } catch {
    return true // brauzer xotirasi yopiq
  }
}

export function setSeasonEnabled(on: boolean) {
  enabled = on
  try {
    localStorage.setItem(KEY, on ? 'on' : 'off')
  } catch {
    /* saqlab bo'lmasa ham joriy sessiyada ishlaydi */
  }
  listeners.forEach((l) => l())
}

export function useSeasonEnabled(): boolean {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => enabled,
  )
}
