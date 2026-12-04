import { useState } from 'react'
import type { FormEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Button, Select } from '../../ds'
import Modal from '../../components/Modal'
import { useToast } from '../../components/toast'
import { ApiError, api } from '../../api/client'
import { useT } from '../../i18n'
import { usePeopleRefs, useStructure, toId } from './api'
import type { EmployeeRow } from './api'

interface Props {
  employee: EmployeeRow
  /** Filtrdagi tashkilot/hudud (bo'lsa oldindan to'ldiriladi) */
  organization?: number | null
  region?: number | null
  onClose: () => void
}

/** Faolsiz xodimni qayta faollashtirish: tashkilot va hudud MAJBURIY (o'chirishda ular tozalangan); bo'lim va lavozim ixtiyoriy. */
export default function EmployeeActivate({ employee, organization = null, region = null, onClose }: Props) {
  const t = useT()
  const toast = useToast()
  const qc = useQueryClient()
  const refs = usePeopleRefs()
  const [form, setForm] = useState<{
    organization: number | null
    region: number | null
    department: number | null
    directorate: number | null
    division: number | null
    rank: number | null
  }>({ organization, region, department: null, directorate: null, division: null, rank: null })
  const [errors, setErrors] = useState<Record<string, string>>({})
  // Ro'yxatlar serverdan ruxsat bo'yicha keladi ('Barcha tashkilotlar'/'Barcha hududlar' bo'lmasa — faqat o'ziniki);
  // tanlov bittagina bo'lsa, u oldindan tanlab qo'yiladi
  const only = (list: { value: string | number }[]) => (list.length === 1 ? Number(list[0].value) : null)
  const data = { ...form, organization: form.organization ?? only(refs.organizationOptions), region: form.region ?? only(refs.regionOptions) }
  const structure = useStructure(data.organization, data.region, data.department, data.directorate)
  // Departament faqat tashkilot VA hudud tanlangandan keyin chiqadi
  const structureReady = !!data.organization && !!data.region

  const change = (patch: Partial<typeof form>) => {
    setForm((f) => ({ ...f, ...patch }))
    setErrors((e) => {
      const next = { ...e }
      for (const k of Object.keys(patch)) delete next[k]
      return next
    })
  }

  const activate = useMutation({
    mutationFn: () => api<EmployeeRow>(`/employees/${employee.id}/activate/`, { method: 'POST', body: JSON.stringify(data) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['people', 'employees'] })
      toast(t('{name} qayta faollashtirildi', { name: employee.full_name }))
      onClose()
    },
    onError: (e) => setErrors(e instanceof ApiError ? e.fieldErrors : {}),
  })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const missing: Record<string, string> = {}
    if (data.organization == null) missing.organization = t('Tashkilotni tanlang.')
    if (data.region == null) missing.region = t('Hududni tanlang.')
    setErrors(missing)
    if (!Object.keys(missing).length) activate.mutate()
  }

  const formError = activate.error && !Object.keys(errors).length ? activate.error.message : null
  const fieldError = (k: string) => errors[k] ?? (k === 'department' ? errors.non_field_errors : undefined)

  return (
    <Modal
      open
      onClose={onClose}
      icon="ri-user-follow-line"
      title="Xodimni faollashtirish"
      subtitle={employee.full_name}
      footer={
        <>
          <Button variant="stroke" size="lg" onClick={onClose}>
            {t('Yopish')}
          </Button>
          <Button size="lg" icon="ri-check-line" type="submit" form="employee-activate-form" loading={activate.isPending}>
            {t('Faollashtirish')}
          </Button>
        </>
      }
    >
      <form id="employee-activate-form" onSubmit={submit} noValidate>
        {formError && (
          <p className="ivs-form-error type-para-sm" role="alert">
            {formError}
          </p>
        )}
        <div className="ivs-form-grid">
          <Select
            label={t('Tashkilot *')}
            placeholder={t('Tanlang...')}
            options={refs.organizationOptions}
            value={data.organization}
            onChange={(v) => change({ organization: toId(v), department: null, directorate: null, division: null })}
            error={!!errors.organization}
            hint={errors.organization}
          />
          <Select
            label={t('Hudud *')}
            placeholder={t('Tanlang...')}
            options={refs.regionOptions}
            value={data.region}
            onChange={(v) => change({ region: toId(v), department: null, directorate: null, division: null })}
            error={!!errors.region}
            hint={errors.region}
          />
          <Select
            label={t('Departament')}
            placeholder={t(structureReady ? 'Tanlang...' : 'Avval tashkilot va hududni tanlang')}
            options={structureReady ? structure.departmentOptions : []}
            value={form.department}
            onChange={(v) => change({ department: toId(v), directorate: null, division: null })}
            disabled={!structureReady}
            error={!!fieldError('department')}
            hint={fieldError('department')}
          />
          <Select
            label={t('Boshqarma')}
            placeholder={t('Tanlang...')}
            options={structure.directorateOptions}
            value={form.directorate}
            onChange={(v) => change({ directorate: toId(v), division: null })}
            disabled={!form.department}
            error={!!errors.directorate}
            hint={errors.directorate}
          />
          <Select
            label={t("Bo'lim")}
            placeholder={t('Tanlang...')}
            options={structure.divisionOptions}
            value={form.division}
            onChange={(v) => change({ division: toId(v) })}
            disabled={!form.directorate}
            error={!!errors.division}
            hint={errors.division}
          />
          <Select label={t('Lavozim')} placeholder={t('Tanlang...')} options={refs.rankOptions} value={form.rank} onChange={(v) => change({ rank: toId(v) })} />
          <p className="is-wide ivs-form-note type-para-sm ivs-people-note">
            {t('Tashkilot va hudud majburiy. Qolganlarini keyin «Tahrirlash», ruxsatlarni «Ruxsatlar» orqali ham berish mumkin.')}
          </p>
        </div>
      </form>
    </Modal>
  )
}
