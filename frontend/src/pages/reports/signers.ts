import { esc, rankCase, shortenFullName } from './format'

/** Hujjatdagi imzolovchi/kelishuvchi (yaratish formasi va tahrirlash sahifasi uchun umumiy). */
export interface SignerEmp {
  full_name: string
  rank?: string | null
  organization_id?: number | null
  region_id?: number | null
}

export const IVS_BLOCK_HEADING = '<b>O‘zbekiston Respublikasi Iqtisodiyot va moliya vazirligi huzuridagi ATM vakillari:</b>'

const row = (e: SignerEmp) =>
  `<tr><td style="border:1px solid #fff;padding:4px 8px;vertical-align:top;line-height:2;">${esc(rankCase(e.rank ?? ''))}</td><td style="border:1px solid #fff;padding:4px 8px;vertical-align:top;line-height:2;">${esc(shortenFullName(e.full_name))}</td></tr>`

const block = (heading: string, rows: string) =>
  rows
    ? `<div>${heading}</div><div><table style="border-collapse:collapse;width:100%;"><colgroup><col style="width:50%;"><col style="width:50%;"></colgroup><tbody>${rows}</tbody></table></div>`
    : ''

/**
 * Dalolatnoma (buildAgreementTables): imv_block — tashkilot vakili + shu tashkilot kelishuvchilari;
 * ivs_block — ATM vakili + joriy foydalanuvchi hududidagi kelishuvchilar (boshqalari chiqmaydi).
 */
export function documentBlocks(o: {
  org: number | null
  myRegion: number | null
  sender?: SignerEmp | null
  receiver?: SignerEmp | null
  agreements: SignerEmp[]
  imvHeading: string
}): { imv: string; ivs: string } {
  let imv = o.receiver?.full_name ? row(o.receiver) : ''
  let ivs = o.sender?.full_name ? row(o.sender) : ''
  o.agreements.forEach((e) => {
    if (o.org && e.organization_id && e.organization_id === o.org) imv += row(e)
    else if (o.myRegion && e.region_id && e.region_id === o.myRegion) ivs += row(e)
  })
  return { imv: block(o.imvHeading, imv), ivs: block(IVS_BLOCK_HEADING, ivs) }
}
