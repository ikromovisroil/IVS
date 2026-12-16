import { empLabel, esc, normalizeApostrophes, normalizeApostrophesHtml, rankCase } from '../reports/format'
import { documentBlocks } from '../reports/signers'
import type { SignerEmp } from '../reports/signers'
import type { EmployeeOption } from './types'

const toSigner = (e?: EmployeeOption | null): SignerEmp | null =>
  e ? { full_name: e.full_name, rank: e.rank_name ?? '', organization_id: e.organization_id, region_id: e.region_id } : null

/**
 * Hujjat matnidagi imzolovchi/kelishuvchiga bog'liq joylarni yaratish formasidagidek yangilaydi
 * (DocumentReport, AktReport). Svod, reestr va sarf material matnida imzolovchi yo'q — ularga tegilmaydi.
 * Matnda kerakli joy (id) bo'lmasa (qo'lda o'chirilgan) — hech narsa qilinmaydi.
 */
export function applySigners(
  root: HTMLElement,
  o: {
    status: string
    sender?: EmployeeOption | null
    receiver?: EmployeeOption | null
    agreements: EmployeeOption[]
    orgId: number | null
    regionId: number | null
    orgName: string
  },
) {
  const setText = (sel: string, text: string) =>
    root.querySelectorAll<HTMLElement>(sel).forEach((el) => (el.textContent = normalizeApostrophes(text)))
  const setHTML = (sel: string, html: string) =>
    root.querySelectorAll<HTMLElement>(sel).forEach((el) => (el.innerHTML = normalizeApostrophesHtml(html)))
  const sender = toSigner(o.sender)
  const receiver = toSigner(o.receiver)

  if (o.status === 'document') {
    setText('#sender_name', sender?.full_name ?? '')
    setText('#sender_rank', rankCase(sender?.rank))
    setText('#receiver_name', receiver?.full_name ?? '')
    setText('#receiver_comma', receiver ? ',' : '')
    setText('#receiver_rank', rankCase(receiver?.rank))
    // Tashkilot vakili sarlavhasida departament nomi bor (hujjatda saqlanmaydi) — mavjud sarlavha saqlanadi
    const heading = root.querySelector('#imv_block > div')?.innerHTML.trim() || `<b>${esc(o.orgName)} vakili:</b>`
    const { imv, ivs } = documentBlocks({
      org: o.orgId,
      myRegion: o.regionId,
      sender,
      receiver,
      agreements: o.agreements.map((e) => toSigner(e)!),
      imvHeading: heading,
    })
    setHTML('#imv_block', imv)
    setHTML('#ivs_block', ivs)
  } else if (o.status === 'act') {
    const full = sender ? empLabel({ full_name: sender.full_name, rank: sender.rank ?? '' }) : ''
    setText('#sender_name1', full || '_')
    setText('#sender_name2', sender?.full_name || full || '_')
  }
}
