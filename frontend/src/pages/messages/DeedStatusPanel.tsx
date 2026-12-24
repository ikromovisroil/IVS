import { useState } from 'react'
import type { ReactNode } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Button, CellUser, DataTable, StatusChip } from '../../ds'
import type { DataTableColumn } from '../../ds'
import ConfirmDialog from '../../components/ConfirmDialog'
import Modal from '../../components/Modal'
import { useToast } from '../../components/toast'
import { api } from '../../api/client'
import type { Page as ApiPage } from '../../api/client'
import { avatarColor, clip, initials } from '../../lib/format'
import { useT } from '../../i18n'
import { useRefresh } from './api'
import MultiPicker from './MultiPicker'
import { CONSENT_STATUS, SIGN_STATUS, formatDateTime } from './status'
import type { Deed, DeedConsent, DeedPerson, PublicDeed, SignStatus, SignerRole } from './types'
import ClipText from '../../components/ClipText'

interface SignerRow {
  key: SignerRole
  n: number
  /** Hujjat bu imzolovchiga hali yuborilmagan (faqat kelishuvchilarda) */
  held: boolean
  person: DeedPerson | null
  status: SignStatus
  date: string | null
  message: string | null
}

function Person({ p, name }: { p: DeedPerson | null; name?: string | null }) {
  const full = p?.full_name ?? name
  // Shaxs ko'rsatilmagan (masalan, tizim yaratgan talabnoma) — bo'sh avatar emas, oddiy chiziqcha
  if (!full) return null
  return <CellUser name={full} sub={p?.rank_name ? <ClipText text={p.rank_name} /> : undefined} initials={initials(full)} color={avatarColor(p?.id ?? full)} />
}

/** Holat belgisi, ostida (bo'lsa) sana va vaqt — alohida "Sana" ustuni joy olmasin. */
function StatusDate({ chip, date }: { chip: ReactNode; date: string | null | undefined }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 4 }}>
      {chip}
      {date && <span className="type-para-xs msg-note" style={{ whiteSpace: 'nowrap' }}>{formatDateTime(date)}</span>}
    </div>
  )
}

/** Tashkilot, ostida departament / boshqarma / bo'lim — hujjat paytidagi */
function Org({ name, place }: { name?: string | null; place?: string | null }) {
  return (
    <div className="aui-cell-text">
      <div>{name || ''}</div>
      {place && <div className="aui-cell-secondary"><ClipText text={place} /></div>}
    </div>
  )
}

const note = (s: string | null | undefined) => (s ? <span className="msg-note msg-comment">{s}</span> : null)

/**
 * "Dalolatnoma holati" (contact*.html dagi holat oynasi va deed_status sahifasi): jo'natuvchi, imzolovchilar va
 * kelishuvchilar jadvallari. Yaratuvchi uchun — imzolovchiga kelishuvchi qo'shish ruxsati va kutilayotgan
 * kelishuvchini olib tashlash; ruxsati borlar uchun — kelishuvchi qo'shish.
 */
export default function DeedStatusPanel({ deed, readOnly = false }: { deed: Deed | PublicDeed; readOnly?: boolean }) {
  const full = !readOnly && 'can_manage_consents' in deed ? deed : null
  // Kelishuvchini olib tashlash: yaratuvchi — har qanday, boshqalar — o'zi qo'shganini (server: can_remove)
  const canRemoveAny = !!full && deed.consents.some((c) => c.can_remove)
  const canAdd = !!full?.can_add_consents
  // Yaratuvchi hali yubormagan imzolovchilar — har birining qatorida alohida tugma (main/deed_flow.py)
  const sendRoles: SignerRole[] = full?.send_roles ?? []
  const t = useT()
  const toast = useToast()
  const refresh = useRefresh()
  const [removing, setRemoving] = useState<DeedConsent | null>(null)
  const [adding, setAdding] = useState(false)
  const [sending, setSending] = useState<SignerRow | null>(null)

  const remove = useMutation({
    mutationFn: (c: DeedConsent) => api(`/deed-consents/${c.id}/`, { method: 'DELETE' }),
    onSuccess: () => {
      toast('Kelishuvchi olib tashlandi')
      setRemoving(null)
      refresh()
    },
    onError: (e) => toast(e.message, 'error'),
  })

  const send = useMutation({
    mutationFn: (role: SignerRole) => api(`/deeds/${deed.id}/send-to-sign/`, { method: 'POST', body: JSON.stringify({ role }) }),
    onSuccess: () => {
      toast('Imzolashga yuborildi')
      setSending(null)
      refresh()
    },
    onError: (e) => toast(e.message, 'error'),
  })

  const signers: SignerRow[] = [
    {
      key: 'sender',
      n: 1,
      held: deed.sender_sent === false,
      person: deed.sender_info,
      status: deed.status_sender,
      date: deed.date_sender,
      message: deed.message_sender,
    },
  ]
  if (deed.receiver) {
    signers.push({
      key: 'receiver',
      n: 2,
      held: deed.receiver_sent === false,
      person: deed.receiver_info,
      status: deed.status_receiver,
      date: deed.date_receiver,
      message: deed.message_receiver,
    })
  }

  const signerColumns: DataTableColumn<SignerRow>[] = [
    { key: 'n', label: t('T/R'), width: 56, render: (r) => r.n },
    { key: 'org', label: t('Tashkilot'), width: '32%', render: (r) => <Org name={r.person?.organization_name} place={r.person?.place_name} /> },
    { key: 'fio', label: t('F.I.O'), width: '30%', render: (r) => <Person p={r.person} /> },
    {
      key: 'status',
      label: t('Holati / Sana'),
      width: 160,
      render: (r) =>
        r.held && r.status === 'viewed' ? (
          <StatusChip status="absent">{t('Yuborilmagan')}</StatusChip>
        ) : (
          <StatusDate chip={<StatusChip status={SIGN_STATUS[r.status].chip}>{t(SIGN_STATUS[r.status].label)}</StatusChip>} date={r.status === 'viewed' ? null : r.date} />
        ),
    },
    { key: 'msg', label: t('Izoh'), render: (r) => note(r.message) },
  ]
  if (sendRoles.length) {
    signerColumns.push({
      key: 'send',
      label: '',
      width: 56,
      align: 'right',
      render: (r) =>
        sendRoles.includes(r.key) && (
          <Button variant="ghost" size="sm" icon="ri-send-plane-line" iconOnly aria-label={t('Imzolashga yuborish')} title={t('Imzolashga yuborish')} onClick={() => setSending(r)} />
        ),
    })
  }
  const held = signers.some((r) => r.held && r.status === 'viewed')
  const consentColumns: DataTableColumn<DeedConsent>[] = [
    { key: 'n', label: t('T/R'), width: 56, render: (r) => deed.consents.indexOf(r) + 1 },
    { key: 'org', label: t('Tashkilot'), width: '32%', render: (r) => <Org name={r.employee_organization} place={r.employee_place} /> },
    {
      key: 'fio',
      label: t('F.I.O'),
      width: '30%',
      render: (r) => (
        <CellUser name={r.employee_name || '—'} sub={r.employee_rank ? <ClipText text={r.employee_rank} /> : undefined} initials={initials(r.employee_name || '?')} color={avatarColor(r.employee ?? 0)} />
      ),
    },
    {
      key: 'status',
      label: t('Holati / Sana'),
      width: 160,
      render: (r) => <StatusDate chip={<StatusChip status={CONSENT_STATUS[r.status].chip}>{t(CONSENT_STATUS[r.status].label)}</StatusChip>} date={r.status === 'viewed' ? null : r.date_edit} />,
    },
    { key: 'msg', label: t('Izoh'), render: (r) => note(r.message) },
  ]
  if (canRemoveAny) {
    consentColumns.push({
      key: 'rm',
      label: '',
      width: 56,
      align: 'right',
      render: (r) =>
        r.can_remove && (
          <Button variant="ghost" size="sm" icon="ri-delete-bin-line" iconOnly aria-label={t('Olib tashlash')} title={t('Olib tashlash')} onClick={() => setRemoving(r)} />
        ),
    })
  }

  const sender = deed.user_info
  return (
    <div className="msg-status">
      <section>
        <div className="msg-section-head">
          <h3 className="type-label-md msg-section-title">{t("Jo'natuvchi")}</h3>
          {canAdd && (
            <Button size="md" icon="ri-user-add-line" onClick={() => setAdding(true)}>
              {t("Kelishuvchi qo'shish")}
            </Button>
          )}
        </div>
        <div className="msg-sender">
          <Person p={sender} />
          <div className="msg-kv">
            <span>{t('Tashkilot')}</span>
            <b>{sender?.organization_name || ''}</b>
          </div>
          {sender?.place_name && (
            <div className="msg-kv">
              <span>{t("Bo'lim")}</span>
              <b>{sender.place_name}</b>
            </div>
          )}
          <div className="msg-kv">
            <span>{t('Sana')}</span>
            <b>{formatDateTime(deed.date_creat)}</b>
          </div>
          <div className="msg-kv">
            <span>{t('Izoh')}</span>
            <b>{deed.message_user || ''}</b>
          </div>
        </div>
      </section>

      <section>
        <div className="msg-section-head">
          <h3 className="type-label-md msg-section-title">{t('Imzolovchilar holati')}</h3>
        </div>
        {held && (
          <p className="type-para-sm msg-muted">
            {t("«Yuborilmagan» imzolovchi hujjatni hali ko'rmaydi. U hujjatni o'z qatoridagi yuborish belgisi bosilgandan keyin oladi.")}
          </p>
        )}
        <DataTable rows={signers} columns={signerColumns} getRowId={(r) => r.key} rowHeight={60} minWidth={0} caption={t('Imzolovchilar holati')} />
      </section>

      {(deed.consents.length > 0 || canAdd) && (
        <section>
          <h3 className="type-label-md msg-section-title">{t('Kelishuvchilar holati')}</h3>
          {deed.consents.length > 0 ? (
            <DataTable rows={deed.consents} columns={consentColumns} getRowId={(r) => r.id} rowHeight={60} minWidth={0} caption={t('Kelishuvchilar holati')} />
          ) : (
            <p className="type-para-sm msg-muted">{t("Kelishuvchilar yo'q.")}</p>
          )}
        </section>
      )}

      {adding && <AddConsentsModal deedId={deed.id} onClose={() => setAdding(false)} />}

      {sending && (
        <ConfirmDialog
          title="Imzolashga yuborish"
          message={<>{sending.person?.full_name || t('Imzolovchi')} — {t('imzolashga yuborishni tasdiqlang?')}</>}
          confirmLabel="Yuborish"
          loading={send.isPending}
          onConfirm={() => send.mutate(sending.key)}
          onClose={() => setSending(null)}
        />
      )}

      {removing && (
        <ConfirmDialog
          title="Kelishuvchini olib tashlaysizmi?"
          message={<>{removing.employee_name}</>}
          confirmLabel="Olib tashlash"
          danger
          loading={remove.isPending}
          onConfirm={() => remove.mutate(removing)}
          onClose={() => setRemoving(null)}
        />
      )}
    </div>
  )
}

interface Candidate {
  id: number
  full_name: string
  organization_name: string | null
  rank_name: string | null
}

/** "Kelishuvchi qo'shish" oynasi (deedconsent_add) — nomzodlar: /api/v1/deeds/{id}/consent-candidates/ */
function AddConsentsModal({ deedId, onClose }: { deedId: number; onClose: () => void }) {
  const [ids, setIds] = useState<number[]>([])
  const t = useT()
  const toast = useToast()
  const refresh = useRefresh()

  const candidates = useQuery({
    queryKey: ['messages', 'candidates', deedId],
    // Server sahifasi 100 tadan oshmaydi — hammasi yig'iladi, shunda qidiruvda hamma xodim topiladi
    queryFn: async () => {
      const all: Candidate[] = []
      for (let page = 1; page <= 50; page++) {
        const r = await api<ApiPage<Candidate>>(`/deeds/${deedId}/consent-candidates/`, { query: { page_size: 100, page } })
        all.push(...r.results)
        if (!r.next) break
      }
      return all
    },
  })

  const add = useMutation({
    mutationFn: () => api(`/deeds/${deedId}/consents/`, { method: 'POST', body: JSON.stringify({ employees: ids }) }),
    onSuccess: () => {
      toast(t("Kelishuvchi qo'shildi: {n} ta", { n: ids.length }))
      refresh()
      onClose()
    },
    onError: (e) => toast(e.message, 'error'),
  })

  const options = (candidates.data ?? []).map((c) => ({
    value: c.id,
    label: c.rank_name ? `${c.full_name} — ${clip(c.rank_name)}` : c.full_name,
  }))

  return (
    <Modal
      open
      onClose={onClose}
      icon="ri-user-add-line"
      title="Kelishuvchi qo'shish"
      width={640}
      footer={
        <>
          <Button variant="stroke" size="lg" onClick={onClose}>
            {t('Yopish')}
          </Button>
          <Button size="lg" icon="ri-add-line" disabled={!ids.length} loading={add.isPending} onClick={() => add.mutate()}>
            {t("Qo'shish")}
          </Button>
        </>
      }
    >
      <div className="msg-add-body">
        <MultiPicker label={t('Kelishuvchilar')} placeholder={t('Xodimni qidiring...')} options={options} value={ids} onChange={setIds} />
      </div>
    </Modal>
  )
}
