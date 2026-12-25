// Fasl bezaklari uchun chizmalar (SeasonDecor): zarralar va kirish sahifasidagi manzara.
import type { ReactElement } from 'react'
import type { Season } from '../season'

const turn = (n: number) => Array.from({ length: n }, (_, i) => (360 / n) * i)
const at = (deg: number) => `rotate(${deg} 12 12)`

/* ───── Qor ───── */
const crystal = (spoke: string, extra?: ReactElement) => (
  <g fill="none" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeLinejoin="round">
    {turn(6).map((a) => (
      <path key={a} d={spoke} transform={at(a)} />
    ))}
    {extra}
  </g>
)
const flakeFern = crystal('M12 12V1.2M9.8 2.6 12 4.8l2.2-2.2M8.8 5.2 12 8.4l3.2-3.2')
const flakeStar = crystal('M12 12V1.5M10 4.2 12 6.2l2-2M12 1.5l-1 1.3 1 1.3 1-1.3Z', <path d="m12 8.5 3 1.75v3.5l-3 1.75-3-1.75v-3.5Z" />)
const flakePlain = crystal('M12 12V2M9.5 4.5 12 7l2.5-2.5')
const dot = (
  <>
    <circle cx="12" cy="12" r="6" fill="currentColor" opacity=".25" />
    <circle cx="12" cy="12" r="3.2" fill="currentColor" />
  </>
)

/* ───── Bahor ───── */
const SAKURA = 'M12 12C7 9.5 7.2 3.8 10.6 1.8L12 3.6l1.4-1.8C16.8 3.8 17 9.5 12 12Z'
const sakura = (
  <>
    {turn(5).map((a) => (
      <path key={a} d={SAKURA} fill="currentColor" transform={at(a)} />
    ))}
    {turn(5).map((a) => (
      <path key={a} d="M12 12V7.2" stroke="#e0457b" strokeWidth=".7" strokeLinecap="round" transform={at(a)} />
    ))}
    <circle cx="12" cy="12" r="1.9" fill="#ffd166" />
  </>
)
const daisy = (
  <>
    {turn(8).map((a) => (
      <ellipse key={a} cx="12" cy="5.8" rx="2.1" ry="4.6" fill="currentColor" stroke="rgba(120,80,200,.25)" strokeWidth=".4" transform={at(a)} />
    ))}
    <circle cx="12" cy="12" r="3" fill="#ffc93c" />
  </>
)
const petal = (
  <>
    <path d="M12 2.5c6 4 6.5 11 0 19-6.5-8-6-15 0-19Z" fill="currentColor" />
    <path d="M12 2.5c6 4 6.5 11 0 19Z" fill="rgba(255,255,255,.35)" />
  </>
)

/* ───── Barglar (yashil va kuzgi) ───── */
const leaf = (
  <>
    <path d="M21 3C10 2.5 3.5 8.5 4.5 19.5 15.5 20.5 21.5 14 21 3Z" fill="currentColor" />
    <path d="M21 3 4.5 19.5C15.5 20.5 21.5 14 21 3Z" fill="rgba(0,0,0,.12)" />
    <path d="M2.5 21.5 17 7M8 16V11M8 16h5M12 12V8M12 12h4" fill="none" stroke="rgba(255,255,255,.55)" strokeWidth=".8" strokeLinecap="round" />
  </>
)
const maple = (
  <>
    <path
      d="M12 1.5 14 6l3-1.5L16.5 9 21 8l-1.5 3 2.5 1.5-5.5 3.5.5 2-4.6-.5L12.5 22.5h-1L11.6 17.5 7 18l.5-2L2 12.5 4.5 11 3 8l4.5 1L7 4.5 10 6Z"
      fill="currentColor"
      stroke="currentColor"
      strokeWidth=".8"
      strokeLinejoin="round"
    />
    <path d="M12 21V6M12 15.5 17.5 11M12 15.5 6.5 11M12 11l2.8-3M12 11 9.2 8" fill="none" stroke="rgba(110,40,0,.35)" strokeWidth=".7" strokeLinecap="round" />
  </>
)

/* ───── Yoz ───── */
const glow = (
  <>
    <circle cx="12" cy="12" r="11" fill="currentColor" opacity=".18" />
    <circle cx="12" cy="12" r="7" fill="currentColor" opacity=".3" />
    <circle cx="12" cy="12" r="3.6" fill="currentColor" />
  </>
)
const fluff = (
  <g stroke="currentColor" strokeWidth=".7" strokeLinecap="round" fill="none">
    <path d="M12 21v-9M12 12 5 6M12 12 8 3.5M12 12V2.5M12 12l4-8.5M12 12l7-6" />
    <path d="M12 19v3" strokeWidth="1.8" />
  </g>
)

/** Har fasl uchun shakl va rang juftliklari (navbat bilan ishlatiladi) */
export const SHAPES: Record<Season, [shape: ReactElement, color: string][]> = {
  winter: [
    [flakeFern, 'var(--ivs-snow)'],
    [dot, 'var(--ivs-snow)'],
    [flakeStar, 'var(--ivs-snow)'],
    [dot, 'var(--ivs-snow)'],
    [flakePlain, 'var(--ivs-snow)'],
  ],
  spring: [
    [sakura, '#ff9ec2'],
    [petal, '#ff86b0'],
    [leaf, '#5cc46a'],
    [daisy, '#ffffff'],
    [petal, '#ffb7d0'],
    [sakura, '#ffc2d8'],
    [leaf, '#93d65a'],
  ],
  summer: [
    [glow, '#ffc02e'],
    [glow, '#ffd75e'],
    [fluff, 'var(--ivs-fluff)'],
    [glow, '#ffab2e'],
  ],
  autumn: [
    [maple, '#e8622c'],
    [leaf, '#f0a51e'],
    [maple, '#f2b01e'],
    [leaf, '#c8662f'],
    [maple, '#c93f2b'],
    [leaf, '#dcb521'],
  ],
}

/* ───── Manzara (faqat kirish sahifasidagi panel, pastki qismi) ───── */
const fir = (x: number, y: number, s: number) => (
  <g key={x} transform={`translate(${x} ${y}) scale(${s})`}>
    <path d="M-3 0h6v10h-6Z" fill="#3a5bb8" />
    <path d="M0-78 17-48H9L25-22H14L32 2h-64L-14-22h-11L-9-48h-8Z" fill="#dfeaff" />
    <path d="M0-78 17-48H9L25-22H14L32 2H0Z" fill="#b9cffb" />
  </g>
)
const tree = (x: number, y: number, s: number, [light, dark]: [string, string], trunk = '#7a4a2b') => (
  <g key={x} transform={`translate(${x} ${y}) scale(${s})`}>
    <path d="M-4 4-2-40h4L4 4Z" fill={trunk} />
    <path d="M0-30-14-46M0-24 13-40" stroke={trunk} strokeWidth="3" strokeLinecap="round" />
    <circle cx="-16" cy="-52" r="17" fill={dark} />
    <circle cx="17" cy="-50" r="16" fill={dark} />
    <circle cx="0" cy="-68" r="21" fill={light} />
    <circle cx="-4" cy="-48" r="15" fill={light} />
  </g>
)
const hills = (back: string, front: string) => [
  <path key="b" d="M0 190C140 120 270 150 400 175S660 110 800 160V300H0Z" fill={back} />,
  <path key="f" d="M0 245C170 200 330 235 480 235S700 195 800 215V300H0Z" fill={front} />,
]
const blossoms = (color: string) =>
  [40, 120, 210, 330, 420, 505, 580, 655, 730, 780].map((x, i) => (
    <g key={x} transform={`translate(${x} ${252 + ((i * 17) % 34)})`}>
      <path d="M0 0v12" stroke="#2f8f4a" strokeWidth="2" />
      <circle r="4.5" fill={i % 2 ? color : '#ffffff'} />
      <circle r="1.8" fill="#ffc93c" />
    </g>
  ))

export const SCENES: Record<Season, ReactElement> = {
  winter: (
    <>
      {hills('#bcd0ff', '#eef4ff')}
      {[fir(592, 158, 0.7), fir(700, 146, 0.8), fir(768, 164, 1), fir(640, 238, 1.3)]}
    </>
  ),
  spring: (
    <>
      {hills('#7ed08a', '#55b868')}
      {[tree(735, 160, 1, ['#ffc4da', '#ff9dc0']), tree(635, 235, 1.4, ['#ffd3e3', '#ffa9c8'])]}
      {blossoms('#ff86b0')}
    </>
  ),
  summer: (
    <>
      {hills('#8fd16a', '#5fb84a')}
      {[tree(735, 160, 1, ['#3f9f49', '#2f8640']), tree(635, 235, 1.4, ['#4aad4f', '#35903f'])]}
      {blossoms('#ff6b57')}
    </>
  ),
  autumn: (
    <>
      {hills('#e9b45a', '#d98a3a')}
      {[tree(735, 160, 1, ['#f0a51e', '#d9771f']), tree(635, 235, 1.4, ['#ea6a2e', '#c94a28'])]}
    </>
  ),
}
