import { useState } from 'react'
import type { ReactNode } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Avatar, Button, Pagination } from '../../ds'
import DataState from '../../components/DataState'
import Modal from '../../components/Modal'
import { api } from '../../api/client'
import { useT } from '../../i18n'
import { avatarColor, formatNumber, initials } from '../../lib/format'
import { openPdf } from '../../lib/pdf'
import { formatDateTime } from '../messages/status'
import type { TechnicsHolder, TechnicsService } from './api'
import { SPA } from './api'
import './technics.css'

const PAGE_SIZE = 10
/** formatDateTime — "06.10.2026 15:12" */
const date = (d: string) => formatDateTime(d).split(' ')[0]

/** Arizaning bir tomoni: kim, qachon, nima deb yozgan */
function Side({ label, icon, person, at, message }: { label: string; icon: string; person: TechnicsService['sender']; at: string | null; message: string | null }) {
  const t = useT()
  const place = [person?.rank, person?.place].filter(Boolean).join(' · ')
  return (
    <div className="ivs-hist-side">
      <div className="ivs-hist-label">
        <i className={icon} aria-hidden /> {t(label)}
      </div>
      {person && (
        <div className="ivs-hist-person">
          <Avatar size={36} name={person.name} initials={initials(person.name)} color={avatarColor(person.name)} />
          <div>
            <div className="ivs-hist-name">{person.name}</div>
            {place && <div className="ivs-hist-sub">{place}</div>}
          </div>
        </div>
      )}
      {message?.trim() && <blockquote>{message.trim()}</blockquote>}
      {at && <time dateTime={at}>{formatDateTime(at)}</time>}
    </div>
  )
}

function Service({ s }: { s: TechnicsService }) {
  const t = useT()
  return (
    <li>
      <span className="ivs-hist-dot">
        <i className="ri-tools-line" aria-hidden />
      </span>
      <article className="ivs-hist-card">
        <header>
          <div className="ivs-hist-title">
            <span className="ivs-hist-num">#{s.id}</span>
            <b>{s.goal || t('Xizmat')}</b>
            <span className="ivs-hist-sub">{date(s.date_finished ?? s.date_creat)}</span>
          </div>
          {s.acts.length > 0 && (
            <div className="ivs-hist-acts">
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
            </div>
          )}
        </header>
        <div className="ivs-hist-sides">
          <Side label="Ariza berdi" icon="ri-send-plane-line" person={s.sender} at={s.date_creat} message={s.message_sender} />
          <Side label="Arizani yopdi" icon="ri-checkbox-circle-line" person={s.receiver} at={s.date_finished} message={s.message_receiver} />
        </div>
        <footer>
          <div className="ivs-hist-label">
            <i className="ri-stack-line" aria-hidden /> {t('Yopilgan materiallar')}
          </div>
          {s.materials.length ? (
            <ul className="ivs-hist-mats">
              {s.materials.map((m) => (
                <li key={m.id} title={m.code || undefined}>
                  {m.name}
                  <b>
                    {formatNumber(m.number)} {m.unit}
                  </b>
                </li>
              ))}
            </ul>
          ) : (
            <span className="ivs-hist-sub">{t('Material ishlatilmagan')}</span>
          )}
        </footer>
      </article>
    </li>
  )
}

/** "Kimda bo'lgan": egalari yangisidan eskisiga, har biri shu paytdagi lavozimi va bo'limi bilan. */
function Holder({ h }: { h: TechnicsHolder }) {
  const t = useT()
  const place = [h.rank, h.place].filter(Boolean).join(' · ')
  return (
    <li>
      <span className="ivs-hist-ava">
        <Avatar size={36} name={h.name ?? undefined} initials={h.name ? initials(h.name) : '—'} color={h.name ? avatarColor(h.name) : 'gray'} />
      </span>
      <article className="ivs-hist-card ivs-hist-holder">
        <div>
          <div className="ivs-hist-name ivs-hist-owner">
            {h.name || t('Xodimga biriktirilmagan')}
            <span className={h.date_to ? 'ivs-hist-tag' : 'ivs-hist-tag is-now'}>{t(h.date_to ? 'Oldingi egasi' : 'Hozirgi egasi')}</span>
          </div>
          {place && <div className="ivs-hist-sub">{place}</div>}
        </div>
        <div className="ivs-hist-when">
          <div>
            <i className="ri-calendar-line" aria-hidden /> {h.date_from ? formatDateTime(h.date_from) : t('Boshlanishi yozilmagan')} — {h.date_to ? formatDateTime(h.date_to) : t('hozirgacha')}
          </div>
          {h.assigned_by && (
            <div>
              <i className="ri-user-follow-line" aria-hidden /> {t('Biriktirgan')}: {h.assigned_by}
            </div>
          )}
        </div>
      </article>
    </li>
  )
}

function Section({ icon, title, count, children }: { icon: string; title: string; count?: number; children: ReactNode }) {
  const t = useT()
  return (
    <section className="ivs-hist">
      <h3>
        <i className={icon} aria-hidden /> {t(title)}
        {!!count && <span>{formatNumber(count)}</span>}
      </h3>
      {children}
    </section>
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
      {holders.length > 0 && (
        <Section icon="ri-user-shared-line" title="Kimda bo'lgan" count={holders.length}>
          <ol className="ivs-hist-line">
            {holders.map((h) => (
              <Holder key={h.id} h={h} />
            ))}
          </ol>
        </Section>
      )}
      <Section icon="ri-tools-line" title="Ko'rsatilgan xizmatlar" count={count}>
        <DataState
          isPending={history.isPending}
          isFetching={history.isFetching}
          error={history.error}
          empty={rows.length === 0}
          emptyText="Bu texnikaga hali xizmat ko'rsatilmagan"
          emptyDescription="Ariza yopilganda shu texnika tanlansa, xizmat shu yerda ko'rinadi."
          emptyIcon="ri-history-line"
        >
          <ol className="ivs-hist-line">
            {rows.map((s) => (
              <Service key={s.id} s={s} />
            ))}
          </ol>
          {pageCount > 1 && (
            <div className="ivs-pager">
              <Pagination pageCount={pageCount} page={page} onChange={setPage} />
            </div>
          )}
        </DataState>
      </Section>
    </Modal>
  )
}
