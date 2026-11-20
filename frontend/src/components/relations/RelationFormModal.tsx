import { useState } from 'react'
import type { DataPointRecord, DeviceRecord, RelationRecord } from '../../types'
import { CONDITION_OPS } from '../../types'
import { createRelation, updateRelation } from '../../store'
import { describeRelation, formatNumber } from '../../lib/relations'
import { Field, FormActions, FormHint, inputCls } from '../Form'
import { Modal } from '../Modal'

/** 관계 색상 프리셋 — 시드 데이터와 같은 계열. */
const COLOR_PRESETS = ['#22d3ee', '#f59e0b', '#ef4444', '#a78bfa', '#34d399', '#38bdf8', '#fb7185']

/**
 * 관계 추가/수정 모달.
 *
 * source/target 은 "기기.포인트" 드롭다운 2단으로 선택한다.
 * 기기를 고르면 그 기기의 포인트만 후보로 나온다.
 */
export function RelationFormModal({
  open,
  relation,
  devices,
  points,
  onClose,
  onSaved,
}: {
  open: boolean
  /** null 이면 신규, 있으면 수정 */
  relation: RelationRecord | null
  devices: DeviceRecord[]
  points: DataPointRecord[]
  onClose: () => void
  onSaved: (id: number) => void
}) {
  if (!open) return null
  // 편집 대상이 바뀌면 key 가 바뀌어 폼 상태가 통째로 초기화된다.
  return (
    <RelationForm
      key={relation?.id ?? 'new'}
      relation={relation}
      devices={devices}
      points={points}
      onClose={onClose}
      onSaved={onSaved}
    />
  )
}

function RelationForm({
  relation,
  devices,
  points,
  onClose,
  onSaved,
}: {
  relation: RelationRecord | null
  devices: DeviceRecord[]
  points: DataPointRecord[]
  onClose: () => void
  onSaved: (id: number) => void
}) {
  const initSrc = relation ? points.find((p) => p.id === relation.source_point_id) : undefined
  const initTgt = relation ? points.find((p) => p.id === relation.target_point_id) : undefined

  const [sourceDeviceId, setSourceDeviceId] = useState(initSrc ? String(initSrc.device_id) : '')
  const [sourcePointId, setSourcePointId] = useState(initSrc ? String(initSrc.id) : '')
  const [targetDeviceId, setTargetDeviceId] = useState(initTgt ? String(initTgt.device_id) : '')
  const [targetPointId, setTargetPointId] = useState(initTgt ? String(initTgt.id) : '')
  const [conditionOp, setConditionOp] = useState(relation?.condition_op ?? '>')
  const [threshold, setThreshold] = useState(relation ? String(relation.threshold) : '0')
  const [description, setDescription] = useState(relation?.description ?? '')
  const [color, setColor] = useState(relation?.color ?? '#22d3ee')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [apiError, setApiError] = useState<string | null>(null)

  const sourcePoints = points.filter((p) => p.device_id === Number(sourceDeviceId))
  const targetPoints = points.filter((p) => p.device_id === Number(targetDeviceId))

  const validate = (): boolean => {
    const next: Record<string, string> = {}
    if (sourceDeviceId === '') next.source = '소스 기기를 선택하세요'
    if (sourcePointId === '') next.source = '소스 포인트를 선택하세요'
    if (targetDeviceId === '') next.target = '대상 기기를 선택하세요'
    if (targetPointId === '') next.target = '대상 포인트를 선택하세요'
    if (sourcePointId !== '' && sourcePointId === targetPointId) {
      next.target = '소스와 대상이 같은 포인트일 수 없습니다'
    }
    if (threshold.trim() === '' || !Number.isFinite(Number(threshold))) {
      next.threshold = '임계값은 숫자여야 합니다'
    }
    setErrors(next)
    return Object.keys(next).length === 0
  }

  const handleSubmit = async () => {
    if (!validate()) return
    setBusy(true)
    setApiError(null)
    try {
      const body = {
        source_point_id: Number(sourcePointId),
        target_point_id: Number(targetPointId),
        condition_op: conditionOp,
        threshold: Number(threshold),
        description: description.trim(),
        color,
      }
      if (relation) {
        await updateRelation(relation.id, body)
        onSaved(relation.id)
      } else {
        const res = await createRelation(body)
        onSaved(res.id)
      }
      onClose()
    } catch (err) {
      setApiError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  // 프리뷰용 가상 관계 — 폼 값을 즉시 조건 요약 문자열로 보여준다.
  const preview = describeRelation(
    {
      id: relation?.id ?? -1,
      source_point_id: Number(sourcePointId) || -1,
      target_point_id: Number(targetPointId) || -1,
      condition_op: conditionOp as RelationRecord['condition_op'],
      threshold: Number(threshold) || 0,
      description,
      color,
    },
    devices,
    points,
  )

  return (
    <Modal
      open
      title={relation ? '관계 수정' : '관계 추가'}
      subtitle={relation ? relation.description || `관계 #${relation.id}` : '소스 · 조건 · 대상을 지정합니다'}
      onClose={onClose}
      width="max-w-2xl"
      footer={<FormActions onCancel={onClose} onSubmit={() => void handleSubmit()} busy={busy} />}
    >
      <div className="flex flex-col gap-3">
        {apiError ? (
          <div className="rounded border border-red-900/70 bg-red-500/10 px-2.5 py-1.5 text-[11px] text-red-300">
            {apiError}
          </div>
        ) : null}

        {/* 소스 */}
        <div className="rounded border border-fm-line bg-fm-panel-2/50 p-2.5">
          <span className="fm-label">소스 (Source)</span>
          <div className="mt-1.5 grid grid-cols-2 gap-2">
            <Field label="기기" error={errors.source}>
              <select
                value={sourceDeviceId}
                onChange={(e) => {
                  setSourceDeviceId(e.target.value)
                  setSourcePointId('')
                }}
                className={inputCls}
              >
                <option value="">선택…</option>
                {devices.map((d) => (
                  <option key={d.id} value={d.id}>
                    #{d.slave_address} {d.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="포인트" error={errors.source}>
              <select
                value={sourcePointId}
                onChange={(e) => setSourcePointId(e.target.value)}
                disabled={sourceDeviceId === ''}
                className={inputCls}
              >
                <option value="">선택…</option>
                {sourcePoints.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} (byte {p.byte_index})
                  </option>
                ))}
              </select>
            </Field>
          </div>
        </div>

        {/* 조건 */}
        <div className="rounded border border-fm-line bg-fm-panel-2/50 p-2.5">
          <span className="fm-label">조건 (Condition)</span>
          <div className="mt-1.5 grid grid-cols-2 gap-2">
            <Field label="연산자" required>
              <select value={conditionOp} onChange={(e) => setConditionOp(e.target.value)} className={inputCls}>
                {CONDITION_OPS.map((op) => (
                  <option key={op} value={op}>
                    {op}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="임계값" required error={errors.threshold}>
              <input
                type="number"
                step="any"
                value={threshold}
                onChange={(e) => setThreshold(e.target.value)}
                className={inputCls}
              />
            </Field>
          </div>
        </div>

        {/* 대상 */}
        <div className="rounded border border-fm-line bg-fm-panel-2/50 p-2.5">
          <span className="fm-label">대상 (Target)</span>
          <div className="mt-1.5 grid grid-cols-2 gap-2">
            <Field label="기기" error={errors.target}>
              <select
                value={targetDeviceId}
                onChange={(e) => {
                  setTargetDeviceId(e.target.value)
                  setTargetPointId('')
                }}
                className={inputCls}
              >
                <option value="">선택…</option>
                {devices.map((d) => (
                  <option key={d.id} value={d.id}>
                    #{d.slave_address} {d.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="포인트" error={errors.target}>
              <select
                value={targetPointId}
                onChange={(e) => setTargetPointId(e.target.value)}
                disabled={targetDeviceId === ''}
                className={inputCls}
              >
                <option value="">선택…</option>
                {targetPoints.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} (byte {p.byte_index})
                  </option>
                ))}
              </select>
            </Field>
          </div>
        </div>

        {/* 설명 + 색상 */}
        <div className="grid grid-cols-2 gap-3">
          <Field label="설명" hint="관계가 무엇을 뜻하는지 적습니다">
            <input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className={inputCls}
              placeholder="펌프 과열 시 냉각팬 가동"
            />
          </Field>

          <Field label="색상">
            <div className="flex items-center gap-1.5">
              <input
                type="color"
                value={color}
                onChange={(e) => setColor(e.target.value)}
                className="h-7 w-9 cursor-pointer rounded border border-fm-line bg-fm-panel-2 p-0.5"
                aria-label="관계 색상"
              />
              {COLOR_PRESETS.map((c) => (
                <button
                  key={c}
                  type="button"
                  onClick={() => setColor(c)}
                  title={c}
                  className={`h-5 w-5 rounded-full border-2 transition-transform hover:scale-110 ${
                    color.toLowerCase() === c ? 'border-white' : 'border-transparent'
                  }`}
                  style={{ backgroundColor: c }}
                />
              ))}
            </div>
          </Field>
        </div>

        {/* 요약 미리보기 */}
        <div className="rounded border border-cyan-900/50 bg-cyan-500/5 px-2.5 py-2">
          <span className="fm-label">조건 요약</span>
          <p className="mt-1 font-mono text-[12px] text-cyan-200">{preview}</p>
        </div>

        <FormHint>
          관계가 활성 상태가 되면 대상 기기의 해당 포인트 값이 가동(상승)됩니다.
          현재 임계값 {formatNumber(Number(threshold) || 0)} · 연산자 {conditionOp}
        </FormHint>
      </div>
    </Modal>
  )
}
