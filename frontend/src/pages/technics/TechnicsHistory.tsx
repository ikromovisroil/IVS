import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Button, Pagination } from '../../ds'
import DataState from '../../components/DataState'
import Modal from '../../components/Modal'
import { api } from '../../api/client'
import { useLang, useT } from '../../i18n'
import { formatNumber } from '../../lib/format'
import { openPdf } from '../../lib/pdf'
import type { TechnicsHolder, TechnicsService } from './api'
import { SPA } from './api'
import { Kv } from './TechnicsDetail'

const PAGE_SIZE = 10
const DATE_TIME = { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' } as const

function Service({ s }: { s: TechnicsService }) {
  const t = useT()
  const { lang } = useLang()
  const dateTime = new Intl.DateTimeFormat(lang === 'ru' ? 'ru-RU' : 'uz-UZ', DATE_TIME)
  const person = (p: TechnicsService['sender']) =>
    p && (
      <>
        {p.name}
        {(p.rank || p.place) && <div className="ivs-muted">{[p.rank, p.place].filter(Boolean).join(' · ')}</div>}
      </>
    )
  return (
    <article className="ivs-device">
      <div className="ivs-device-head">
        <span className="type-label-sm">
          #{s.id}
          {s.goal ? ` · ${s.goal}` : ''}
        </span>
        <span className="ivs-history-acts">
          {s.acts.map((a) => (
            <Button
              key={a.id}
              variant="stroke"
              size="sm"
              icon="ri-file-pdf-2-line"
              title={[a.code, t(a.signed ? 'Imzolangan' : 'Kutilmoqda')].filter(Boolean).join(' · ')}
              onClick={() => openPdf(a.file, `${t(a.type)} ${a.code ?? ''}`)}
            >
              {t(a.type)}
            </Button>
          ))}
        </span>
      </div>
      <dl className="ivs-kvs is-compact">
        <Kv label="Ariza berdi">{person(s.sender)}</Kv>
        <Kv label="Berilgan vaqti">{dateTime.format(new Date(s.date_creat))}</Kv>
        {s.message_sender?.trim() && (
          <Kv label="Ariza matni">
            <span className="ivs-history-text">{s.message_sender.trim()}</span>
          </Kv>
        )}
        <Kv label="Arizani yopdi">{person(s.receiver)}</Kv>
        {s.date_finished && <Kv label="Yopilgan vaqti">{dateTime.format(new Date(s.date_finished))}</Kv>}
        {s.message_receiver?.trim() && (
          <Kv label="Izoh">
            <span className="ivs-history-text">{s.message_receiver.trim()}</span>
          </Kv>
        )}
        <Kv label="Yopilgan materiallar">
          {s.materials.length ? (
            s.materials.map((m) => (
              <div key={m.id} title={m.code || undefined}>
                {m.name} — <b>{formatNumber(m.number)}</b> {m.unit}
              </div>
            ))
          ) : (
            <span className="ivs-muted">{t('Material ishlatilmagan')}</span>
          )}
        </Kv>
      </dl>
    </article>
  )
}

/** "Kimda bo'lgan": egalari yangisidan eskisiga, har biri shu paytdagi lavozimi va bo'limi bilan. */
function Holders({ rows }: { rows: TechnicsHolder[] }) {
  const t = useT()
  const { lang } = useLang()
  const dateTime = new Intl.DateTimeFormat(lang === 'ru' ? 'ru-RU' : 'uz-UZ', DATE_TIME)
  const at = (d: string) => dateTime.format(new Date(d))
  return (
    <article className="ivs-device">
      <div className="ivs-device-head">
        <span className="type-label-sm">{t("Kimda bo'lgan")}</span>
      </div>
      <dl className="ivs-kvs is-compact">
        {rows.map((h) => (
          <Kv key={h.id} label={h.date_to ? 'Oldingi egasi' : 'Hozirgi egasi'}>
            {h.name || '—'}
            {(h.rank || h.place) && <div className="ivs-muted">{[h.rank, h.place].filter(Boolean).join(' · ')}</div>}
            <div className="ivs-muted">
              {h.date_from ? at(h.date_from) : t('Boshlanishi yozilmagan')} — {h.date_to ? at(h.date_to) : t('hozirgacha')}
              {h.assigned_by && ` · ${t('Biriktirgan')}: ${h.assigned_by}`}
            </div>
          </Kv>
        ))}
      </dl>
    </article>
  )
}

/** "Xizmat tarixi": texnikaga ko'rsatilgan xizmatlar — ariza, yopilgan materiallar, kim bergan, kim yopgan va akt. */
export default function HistoryDialog({ item, onClose }: { item: { id: number; name: string }; onClose: () => void }) {
  const t = useT()
  const [page, setPage] = useState(1)
  const history = useQuery({
    queryKey: ['technics', 'history', item.id, page],
    queryFn: () => api<{ count: number; holders: TechnicsHolder[]; results: TechnicsService[] }>(`${SPA}/technics/${item.id}/history/`, { query: { page } }),
    placeholderData: keepPreviousData,
  })
  const rows = history.data?.results ?? []
  const holders = history.data?.holders ?? []
  const count = history.data?.count ?? 0
  const pageCount = Math.max(1, Math.ceil(count / PAGE_SIZE))
  return (
    <Modal
      open
      onClose={onClose}
      icon="ri-history-line"
      title="Xizmat tarixi"
      width={960}
      subtitle={count ? `${item.name} · ${t('{n} ta xizmat', { n: count })}` : item.name}
      footer={
        <Button size="lg" onClick={onClose}>
          {t('Yopish')}
        </Button>
      }
    >
      {holders.length > 0 && <Holders rows={holders} />}
      <DataState
        isPending={history.isPending}
        isFetching={history.isFetching}
        error={history.error}
        empty={rows.length === 0}
        emptyText="Bu texnikaga hali xizmat ko'rsatilmagan"
        emptyDescription="Ariza yopilganda shu texnika tanlansa, xizmat shu yerda ko'rinadi."
        emptyIcon="ri-history-line"
      >
        {rows.map((s) => (
          <Service key={s.id} s={s} />
        ))}
        {pageCount > 1 && (
          <div className="ivs-pager">
            <Pagination pageCount={pageCount} page={page} onChange={setPage} />
          </div>
        )}
      </DataState>
    </Modal>
  )
}
