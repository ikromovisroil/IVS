import { useMemo, useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Button, CellUser, DataTable, Pagination } from '../../ds'
import type { DataTableColumn } from '../../ds'
import Page from '../../layout/Page'
import DataState from '../../components/DataState'
import Modal from '../../components/Modal'
import RowClick from '../../components/RowClick'
import { ApiError, api } from '../../api/client'
import { can, useMe } from '../../auth/me'
import { useT } from '../../i18n'
import { avatarColor, formatNumber, initials } from '../../lib/format'
import { useUrlFilters } from '../../lib/useUrlFilters'
import type { CategoryCount, MyTechnics, TechnicsRow } from './api'
import { SPA } from './api'
import TechnicsDetail, { StatusTag, TechnicsCardView } from './TechnicsDetail'
import HistoryDialog from './TechnicsHistory'
import './technics.css'
import ClipText from '../../components/ClipText'

const PAGE_SIZE = 20

type Row =
  | { kind: 'tex'; id: string; n: number; tex: TechnicsRow; first: boolean }
  | { kind: 'head'; id: string }
  | { kind: 'emp'; id: string; n: number; emp: MyTechnics['employees_without_technics'][number] }

/** Jami texnika va har bir kategoriyadan nechta. Monitor kabi qo'shimcha qurilmalar jamiga kirmaydi. */
function MyStats({ stats }: { stats: MyTechnics['stats'] }) {
  const t = useT()
  const tile = (key: string, label: string, count: number) => (
    <div key={key}>
      <div className="ivs-stat-label">{label}</div>
      <div className="ivs-stat-value">
        {formatNumber(count)}
        <small>{t('dona')}</small>
      </div>
    </div>
  )
  const byCategory = (prefix: string, items: CategoryCount[]) =>
    items.map((c) => tile(`${prefix}${c.name ?? ''}`, c.name || t('Kategoriyasiz'), c.count))

  return (
    <div className="ivs-my-stats">
      <div>
        {tile('total', t('Jami texnika'), stats.total)}
        {byCategory('c', stats.categories)}
        {byCategory('d', stats.devices)}
      </div>
    </div>
  )
}

/**
 * Tafsilot oynasi. Ma'lumot va "Xizmat tarixi" — /technics/:id sahifasi bilan bir xil qoidada:
 * ko'rish doirasidagi texnika to'liq, aks holda QR kod sahifasidagi qisqa ma'lumot.
 */
function DetailModal({ item, onClose }: { item: TechnicsRow; onClose: () => void }) {
  const t = useT()
  const canView = can(useMe(), 'main.view_technics')
  const [history, setHistory] = useState(false)
  const full = useQuery({
    queryKey: ['technics', 'item', String(item.id)],
    queryFn: () => api<TechnicsRow>(`${SPA}/technics/${item.id}/`),
    enabled: canView,
    retry: (n, e) => !(e instanceof ApiError && [403, 404].includes(e.status)) && n < 2,
  })
  if (history) return <HistoryDialog item={item} onClose={() => setHistory(false)} />
  return (
    <Modal
      open
      onClose={onClose}
      icon="ri-cpu-line"
      title="Texnika tafsiloti"
      subtitle={item.name}
      width={960}
      footer={
        <>
          {full.data && (
            <Button variant="stroke" size="lg" icon="ri-history-line" onClick={() => setHistory(true)}>
              {t('Xizmat tarixi')}
            </Button>
          )}
          <Button size="lg" onClick={onClose}>
            {t('Yopish')}
          </Button>
        </>
      }
    >
      {canView && !full.isError ? <TechnicsDetail t={item} /> : <TechnicsCardView c={item} />}
    </Modal>
  )
}

/** "Texnikalarim" (main/views.py:technics_get): o'z texnikalari, boss_employee bo'lsa bo'limdagi barcha texnikalar. */
export default function MyTechnicsPage() {
  const t = useT()
  const me = useMe()
  const { page, setPage } = useUrlFilters([])
  const [opened, setOpened] = useState<TechnicsRow | null>(null)
  const data = useQuery({
    queryKey: ['technics', 'mine', page],
    queryFn: () => api<MyTechnics>(`${SPA}/technics/mine/`, { query: { page } }),
    placeholderData: keepPreviousData,
  })
  const pageCount = Math.max(1, Math.ceil((data.data?.count ?? 0) / PAGE_SIZE))

  const rows = useMemo<Row[]>(() => {
    const list = data.data?.results ?? []
    const out: Row[] = []
    // T/r — har bir texnikada (sahifalar bo'ylab uzluksiz); F.I.O faqat xodimning birinchi texnikasida
    list.forEach((t, i) => {
      const first = i === 0 || (list[i - 1].employee ?? 0) !== (t.employee ?? 0)
      out.push({ kind: 'tex', id: `t${t.id}`, n: (page - 1) * PAGE_SIZE + i + 1, tex: t, first })
    })
    // Texnikasi yo'q xodimlar — faqat oxirgi sahifada, o'z raqami bilan 1 dan
    const without = data.data?.employees_without_technics ?? []
    if (page >= pageCount && without.length) {
      out.push({ kind: 'head', id: 'head' })
      without.forEach((e, i) => out.push({ kind: 'emp', id: `e${e.id}`, n: i + 1, emp: e }))
    }
    return out
  }, [data.data, page, pageCount])

  const person = (name: string, rank: string | null, id: number) => <CellUser name={name} sub={rank ? <ClipText text={`"${rank}"`} /> : undefined} initials={initials(name)} color={avatarColor(id)} />

  const columns: DataTableColumn<Row>[] = [
    {
      key: 'n',
      label: t('T/r'),
      width: '6%',
      render: (r) => (r.kind === 'head' ? '' : r.n),
    },
    {
      key: 'fio',
      label: t('F.I.O'),
      width: '28%',
      render: (r) =>
        r.kind === 'head' ? (
          <span className="type-label-sm ivs-muted ivs-noact">{t("Texnikasi yo'q xodimlar")}</span>
        ) : r.kind === 'emp' ? (
          person(r.emp.full_name, r.emp.rank_name, r.emp.id)
        ) : !r.first ? null : r.tex.employee_name ? (
          person(r.tex.employee_name, r.tex.employee_rank, r.tex.employee ?? 0)
        ) : (
          <CellUser name={t('Biriktirilmagan#ombor')} initials="—" color="gray" />
        ),
    },
    {
      key: 'name',
      label: t('Texnika nomi'),
      width: '28%',
      render: (r) =>
        r.kind === 'emp' ? (
          <span className="ivs-muted ivs-noact">{t('Texnika biriktirilmagan')}</span>
        ) : r.kind === 'tex' ? (
          <div className="aui-cell-text">
            <div className="aui-cell-primary">{r.tex.name}</div>
            <div className="ivs-device-lines">
              {r.tex.extra_devices.map((d) => (
                <div key={d.id}>
                  {d.category_name ? `${d.category_name} / ` : ''}
                  {d.name}
                </div>
              ))}
            </div>
          </div>
        ) : null,
    },
    {
      key: 'inventory',
      label: t('I/R'),
      width: '14%',
      render: (r) =>
        r.kind === 'tex' ? (
          <div className="ivs-mono">
            {r.tex.inventory || ''}
            <div className="ivs-device-lines">
              {r.tex.extra_devices.map((d) => (
                <div key={d.id}>{d.inventory || ''}</div>
              ))}
            </div>
          </div>
        ) : null,
    },
    {
      key: 'serial',
      label: t('S/R'),
      width: '14%',
      render: (r) =>
        r.kind === 'tex' ? (
          <div className="ivs-mono">
            {r.tex.serial || ''}
            <div className="ivs-device-lines">
              {r.tex.extra_devices.map((d) => (
                <div key={d.id}>{d.serial || ''}</div>
              ))}
            </div>
          </div>
        ) : null,
    },
    { key: 'status', label: t('Holati'), render: (r) => (r.kind === 'tex' ? <StatusTag status={r.tex.status} label={r.tex.status_display} /> : null) },
  ]

  return (
    <Page
      icon="ri-macbook-line"
      title="Texnikalarim"
      subtitle={data.data?.is_boss ? "Bo'limingizdagi texnikalar va ularning egalari." : me.employee?.full_name || 'Sizga biriktirilgan texnikalar.'}
    >
      <DataState isPending={data.isPending} isFetching={data.isFetching} error={data.error} empty={rows.length === 0} emptyText="Sizga texnika biriktirilmagan" emptyDescription="Ombor sizga texnika biriktirganda u shu yerda ko‘rinadi." emptyIcon="ri-macbook-line">
        {!!data.data?.stats.total && <MyStats stats={data.data.stats} />}
        <RowClick rows={rows} onOpen={(r) => r.kind === 'tex' && setOpened(r.tex)}>
          <DataTable rows={rows} columns={columns} getRowId={(r) => r.id} rowHeight={64} minWidth={860} caption={t('Texnikalarim')} />
        </RowClick>
        {pageCount > 1 && (
          <div className="ivs-pager">
            <Pagination pageCount={pageCount} page={page} onChange={setPage} />
          </div>
        )}
      </DataState>
      {opened && <DetailModal item={opened} onClose={() => setOpened(null)} />}
    </Page>
  )
}
