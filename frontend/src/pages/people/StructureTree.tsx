import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Button, DataTable } from '../../ds'
import type { DataTableColumn } from '../../ds'
import DataState from '../../components/DataState'
import { api } from '../../api/client'
import { formatNumber } from '../../lib/format'
import { useT } from '../../i18n'
import './people.css'

type Level = 'department' | 'directorate' | 'division'

interface StructureItem {
  key: string
  level: Level
  id: number
  parent: string | null
  name: string
  employees: number
}

interface StructureResponse {
  needs_organization: boolean
  results: StructureItem[]
}

interface Node extends StructureItem {
  depth: number
  kids: Node[]
}

/** Tanlangan tugun: yuqoridagi filtrlar (departament, boshqarma, bo'lim) shu zanjirdan olinadi. */
export interface StructurePick {
  department: number | null
  directorate: number | null
  division: number | null
}

function buildTree(rows: StructureItem[]): Node[] {
  const byKey = new Map<string, Node>(rows.map((r) => [r.key, { ...r, depth: 0, kids: [] }]))
  const roots: Node[] = []
  for (const n of byKey.values()) {
    const parent = n.parent ? byKey.get(n.parent) : undefined
    if (parent) parent.kids.push(n)
    else roots.push(n)
  }
  const setDepth = (n: Node, d: number) => {
    n.depth = d
    n.kids.forEach((k) => setDepth(k, d + 1))
  }
  roots.forEach((r) => setDepth(r, 0))
  return roots
}

/**
 * "Tuzilma": departament → boshqarma → bo'lim daraxti, har birida xodimlar soni (api/spa/people.py: StructureView).
 * Faqat ko'rish. Nomni bossangiz, yuqoridagi xodimlar jadvali shu bo'linma bo'yicha filtrlanadi.
 */
export default function StructureTree({
  organization,
  region,
  selected,
  onPick,
}: {
  organization: string
  region: string
  selected: StructurePick
  onPick: (pick: StructurePick) => void
}) {
  const t = useT()
  const q = useQuery({
    queryKey: ['people', 'structure', organization, region],
    queryFn: () => api<StructureResponse>('/spa/people/structure/', { query: { organization, region } }),
  })
  const tree = useMemo(() => buildTree(q.data?.results ?? []), [q.data])
  const [expanded, setExpanded] = useState<Set<string>>(new Set())

  const flat = useMemo(() => {
    const out: Node[] = []
    const walk = (n: Node) => {
      out.push(n)
      if (expanded.has(n.key)) n.kids.forEach(walk)
    }
    tree.forEach(walk)
    return out
  }, [tree, expanded])

  const expandable = useMemo(() => {
    const rows = q.data?.results ?? []
    return rows.filter((r) => rows.some((c) => c.parent === r.key)).map((r) => r.key)
  }, [q.data])
  const toggle = (key: string) =>
    setExpanded((s) => {
      const n = new Set(s)
      if (n.has(key)) n.delete(key)
      else n.add(key)
      return n
    })

  // Tugun → filtr zanjiri (ota-onalari bilan)
  const byKey = useMemo(() => new Map((q.data?.results ?? []).map((r) => [r.key, r])), [q.data])
  const pickOf = (n: Node): StructurePick => {
    const pick: StructurePick = { department: null, directorate: null, division: null }
    let cur: StructureItem | undefined = n
    while (cur) {
      pick[cur.level] = cur.id
      cur = cur.parent ? byKey.get(cur.parent) : undefined
    }
    return pick
  }
  const isSelected = (n: Node) => {
    const id = n.level === 'department' ? selected.department : n.level === 'directorate' ? selected.directorate : selected.division
    const deeper = n.level === 'department' ? selected.directorate || selected.division : n.level === 'directorate' ? selected.division : null
    return id === n.id && !deeper
  }

  const levelName: Record<Level, string> = {
    department: t('Departament'),
    directorate: t('Boshqarma'),
    division: t("Bo'lim"),
  }

  const columns: DataTableColumn<Node>[] = [
    {
      key: 'name',
      label: t('Nomi'),
      render: (r) => (
        <div className="ivs-struct-cell" style={{ paddingLeft: r.depth * 28 }}>
          {r.kids.length > 0 ? (
            <button
              type="button"
              className="ivs-struct-toggle"
              aria-expanded={expanded.has(r.key)}
              aria-label={expanded.has(r.key) ? t('Yopish') : t("Ichkarisini ko'rsatish")}
              onClick={() => toggle(r.key)}
            >
              <i className={expanded.has(r.key) ? 'ri-subtract-line' : 'ri-add-line'} aria-hidden="true" />
            </button>
          ) : (
            <span className="ivs-struct-dot" aria-hidden="true" />
          )}
          <button
            type="button"
            className={`ivs-struct-name${r.depth === 0 ? ' is-root' : ''}${isSelected(r) ? ' is-selected' : ''}`}
            title={t("Xodimlarni shu bo'linma bo'yicha ko'rsatish")}
            onClick={() => onPick(isSelected(r) ? { department: null, directorate: null, division: null } : pickOf(r))}
          >
            {r.name}
          </button>
        </div>
      ),
    },
    { key: 'level', label: t('Daraja'), width: 140, render: (r) => <span className="ivs-struct-level">{levelName[r.level]}</span> },
    { key: 'employees', label: t('Xodimlar'), width: 120, align: 'right', render: (r) => <span className="ivs-struct-count">{formatNumber(r.employees)}</span> },
  ]

  return (
    <section className="ivs-struct" aria-label={t('Tuzilma')}>
      <div className="ivs-struct-head">
        <h2 className="type-label-lg">{t('Tuzilma')}</h2>
        {expandable.length > 0 && (
          <Button
            variant="stroke"
            size="sm"
            icon={expanded.size ? 'ri-contract-up-down-line' : 'ri-expand-up-down-line'}
            onClick={() => setExpanded(expanded.size ? new Set() : new Set(expandable))}
          >
            {expanded.size ? t('Hammasini yopish') : t('Hammasini ochish')}
          </Button>
        )}
      </div>
      {q.data?.needs_organization ? (
        <div className="ivs-empty">{t("Tuzilmani ko'rish uchun yuqorida tashkilotni tanlang.")}</div>
      ) : (
        <DataState isPending={q.isPending} isFetching={q.isFetching} error={q.error} empty={tree.length === 0} emptyText="Tuzilma topilmadi.">
          <DataTable rows={flat} columns={columns} getRowId={(r) => r.key} rowHeight={52} minWidth={560} caption={t('Tuzilma')} />
        </DataState>
      )}
    </section>
  )
}
