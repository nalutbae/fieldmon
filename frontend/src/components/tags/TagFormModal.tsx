import { useMemo, useState } from 'react'
import type { DataPointRecord, DeviceRecord, TagGroup, TagRecord } from '../../types'
import type { TagCreatePayload } from '../../tagsApi'
import { Field, FormActions, FormHint, inputCls } from '../Form'
import { Modal } from '../Modal'

/** 태그 색상 프리셋 — 시드 데이터와 같은 계열. */
const COLOR_PRESETS = ['#22d3ee', '#f59e0b', '#ef4444', '#a78bfa', '#34d399', '#38bdf8', '#fb7185']

/** kind 선택지. */
const KINDS = [
  { value: 'analog', label: 'analog — 연속값 (온도·압력)' },
  { value: 'digital', label: 'digital — 0/1 (ON·OFF)' },
  { value: 'string', label: 'string — 문자열' },
] as const

/**
 * 태그 추가/편집 모달.
 *
 * 소스(`source`)는 1단계 범위에서 **포인트 바인딩(1:1)** 이다 —
 * 계측 포인트 하나에 태그 하나를 붙인다. `manual` 소스는 값 직접 입력용이다.
 *
 * 기기를 고르면 그 기기의 포인트만 후보로 나온다 (관계 모달과 같은 흐름).
 */
export function TagFormModal({
  open,
  tag,
  groups,
  devices,
  points,
  allTags,
  busy,
  onClose,
  onSubmit,
}: {
  open: boolean
  /** null 이면 신규, 있으면 수정 */
  tag: TagRecord | null
  groups: TagGroup[]
  devices: DeviceRecord[]
  points: DataPointRecord[]
  allTags: TagRecord[]
  busy: boolean
  onClose: () => void
  onSubmit: (payload: TagCreatePayload) => Promise<void>
}) {
  if (!open) return null
  // 편집 대상이 바뀌면 key 가 바뀌어 폼 상태가 통째로 초기화된다.
  return (
    <TagForm
      key={tag?.id ?? 'new'}
      tag={tag}
      groups={groups}
      devices={devices}
      points={points}
      allTags={allTags}
      busy={busy}
      onClose={onClose}
      onSubmit={onSubmit}
    />
  )
}

function TagForm({
  tag,
  groups,
  devices,
  points,
  allTags,
  busy,
  onClose,
  onSubmit,
}: {
  tag: TagRecord | null
  groups: TagGroup[]
  devices: DeviceRecord[]
  points: DataPointRecord[]
  allTags: TagRecord[]
  busy: boolean
  onClose: () => void
  onSubmit: (payload: TagCreatePayload) => Promise<void>
}) {
  const editing = tag != null

  // 편집 시 바인딩된 포인트의 기기를 먼저 복원한다 (point_id → device_id).
  const initDeviceId = useMemo(() => {
    if (!tag?.point_id) return ''
    const pt = points.find((p) => p.id === tag.point_id)
    return pt ? String(pt.device_id) : ''
  }, [tag, points])

  const [name, setName] = useState(tag?.name ?? '')
  const [description, setDescription] = useState(tag?.description ?? '')
  const [groupId, setGroupId] = useState(tag?.group_id != null ? String(tag.group_id) : '')
  const [kind, setKind] = useState(tag?.kind ?? 'analog')
  const [source, setSource] = useState<'point' | 'manual' | 'expression'>(tag?.source ?? 'point')
  const [expression, setExpression] = useState(tag?.expression ?? '')
  const [deviceId, setDeviceId] = useState(initDeviceId)
  const [pointId, setPointId] = useState(tag?.point_id != null ? String(tag.point_id) : '')
  const [unit, setUnit] = useState(tag?.unit ?? '')
  const [precision, setPrecision] = useState(tag?.precision != null ? String(tag.precision) : '2')
  const [warnLow, setWarnLow] = useState(tag?.warn_low != null ? String(tag.warn_low) : '')
  const [warnHigh, setWarnHigh] = useState(tag?.warn_high != null ? String(tag.warn_high) : '')
  const [alarmLow, setAlarmLow] = useState(tag?.alarm_low != null ? String(tag.alarm_low) : '')
  const [alarmHigh, setAlarmHigh] = useState(tag?.alarm_high != null ? String(tag.alarm_high) : '')
  const [deadband, setDeadband] = useState(tag ? String(tag.deadband ?? 0) : '0')
  const [color, setColor] = useState(tag?.color ?? '#22d3ee')
  const [enabled, setEnabled] = useState(tag ? tag.enabled : true)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [apiError, setApiError] = useState<string | null>(null)

  const devicePoints = points.filter((p) => p.device_id === Number(deviceId))

  /** 임계값 문자열 → 숫자 | null (빈칸 = 미설정). */
  const numOrNull = (s: string): number | null => {
    const t = s.trim()
    if (t === '') return null
    const n = Number(t)
    return Number.isFinite(n) ? n : null
  }

  const validate = (): boolean => {
    const next: Record<string, string> = {}
    if (name.trim() === '') next.name = '태그 이름을 입력하세요'
    if (source === 'point' && pointId === '') next.point = '계측 포인트를 선택하세요'
    if (source === 'expression' && expression.trim() === '') next.expression = '수식을 입력하세요'
    const wl = numOrNull(warnLow)
    const wh = numOrNull(warnHigh)
    const al = numOrNull(alarmLow)
    const ah = numOrNull(alarmHigh)
    // 경고 구간이 경보 구간을 넘어가면 경보가 절대 발동하지 않는다 → 1단계에서 막는다.
    if (wl != null && wh != null && wl >= wh) next.warn = '경고 하한이 상한보다 크거나 같습니다'
    if (al != null && ah != null && al >= ah) next.alarm = '경보 하한이 상한보다 크거나 같습니다'
    if (wh != null && ah != null && ah < wh) next.alarm = '경보 상한이 경고 상한보다 작습니다'
    if (wl != null && al != null && al > wl) next.alarm = '경보 하한이 경고 하한보다 큽니다'
    const p = Number(precision)
    if (!Number.isInteger(p) || p < 0 || p > 6) next.precision = '정밀도는 0~6 정수여야 합니다'
    setErrors(next)
    return Object.keys(next).length === 0
  }

  const handleSubmit = async () => {
    if (!validate()) return
    setApiError(null)
    const payload: TagCreatePayload = {
      name: name.trim(),
      description: description.trim(),
      group_id: groupId === '' ? null : Number(groupId),
      kind,
      source,
      point_id: source === 'point' ? Number(pointId) : null,
      expression: source === 'expression' ? expression.trim() : null,
      unit: unit.trim(),
      precision: precision.trim() === '' ? null : Number(precision),
      warn_low: numOrNull(warnLow),
      warn_high: numOrNull(warnHigh),
      alarm_low: numOrNull(alarmLow),
      alarm_high: numOrNull(alarmHigh),
      deadband: Number(deadband) || 0,
      color,
      enabled,
    }
    try {
      await onSubmit(payload)
      onClose()
    } catch (err) {
      setApiError(err instanceof Error ? err.message : String(err))
    }
  }

  return (
    <Modal
      open
      title={editing ? '태그 수정' : '태그 추가'}
      subtitle={editing ? tag?.name : '계측 포인트에 이름을 붙여 태그를 만듭니다'}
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

        {/* 기본 정보 */}
        <div className="grid grid-cols-2 gap-3">
          <Field label="이름" required error={errors.name}>
            <input value={name} onChange={(e) => setName(e.target.value)} className={inputCls} placeholder="펌프A 베어링 온도" />
          </Field>
          <Field label="설명">
            <input value={description} onChange={(e) => setDescription(e.target.value)} className={inputCls} placeholder="과열 감시용" />
          </Field>
        </div>

        {/* 소스 선택 */}
        <div className="rounded border border-fm-line bg-fm-panel-2/50 p-2.5">
          <span className="fm-label">소스 유형</span>
          <div className="mt-1.5 flex overflow-hidden rounded border border-fm-line">
            {([
              ['point', '포인트 바인딩'],
              ['manual', '수동 입력'],
              ['expression', '파생(수식)'],
            ] as const).map(([v, label]) => (
              <button
                key={v}
                type="button"
                disabled={editing}
                onClick={() => setSource(v)}
                className={`flex-1 px-2 py-1.5 text-[11px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${
                  source === v ? 'bg-cyan-600/25 text-cyan-300' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          {editing ? <p className="mt-1 text-[9px] text-slate-600">소스는 생성 후 변경할 수 없습니다.</p> : null}

          {source === 'point' && (
          <div className="mt-2 grid grid-cols-2 gap-2">
            <Field label="기기" error={errors.point}>
              <select
                value={deviceId}
                onChange={(e) => {
                  setDeviceId(e.target.value)
                  setPointId('')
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
            <Field label="포인트" error={errors.point}>
              <select
                value={pointId}
                onChange={(e) => setPointId(e.target.value)}
                disabled={deviceId === ''}
                className={inputCls}
              >
                <option value="">선택…</option>
                {devicePoints.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} (byte {p.byte_index})
                  </option>
                ))}
              </select>
            </Field>
          </div>
          )}

          {source === 'manual' && (
            <p className="mt-2 rounded border border-fm-line bg-fm-panel/60 px-2.5 py-2 text-[11px] text-slate-400">
              수동 입력 태그입니다. 생성 후 상세 화면의 <span className="text-slate-200">“값 설정”</span>으로 값을 직접 넣습니다.
            </p>
          )}

          {source === 'expression' && (
            <div className="mt-2">
              <Field label="수식" required error={errors.expression} hint="{태그명} 으로 다른 태그를 참조합니다. 예: {컴프레서 토출 압력} * 10">
                <textarea
                  value={expression}
                  onChange={(e) => setExpression(e.target.value)}
                  rows={2}
                  spellCheck={false}
                  className={`${inputCls} font-mono`}
                  placeholder="{보일러 드럼 온도} - 25"
                />
              </Field>
              <p className="mt-1.5 text-[9px] leading-relaxed text-slate-500">
                연산자 + - * / % · 괄호 · 비교연산 · 함수 min/max/avg/abs/sqrt/floor/ceil/round/pow/clamp/if ·
                아래 태그를 클릭하면 수식 끝에 참조가 추가됩니다.
              </p>
              <div className="mt-1 flex max-h-16 flex-wrap gap-1 overflow-y-auto">
                {allTags.filter((t) => t.id !== tag?.id).map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setExpression((e) => `${e}{${t.name}}`)}
                    className="rounded border border-fm-line px-1.5 py-0.5 text-[9px] text-slate-400 transition-colors hover:border-cyan-600 hover:text-cyan-300"
                    title={t.unit ? `단위: ${t.unit}` : undefined}
                  >
                    {t.name}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* 종류 · 그룹 · 단위 · 정밀도 */}
        <div className="grid grid-cols-2 gap-3">
          <Field label="종류 (kind)">
            <select value={kind} onChange={(e) => setKind(e.target.value as TagRecord['kind'])} className={inputCls}>
              {KINDS.map((k) => (
                <option key={k.value} value={k.value}>
                  {k.label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="그룹">
            <select value={groupId} onChange={(e) => setGroupId(e.target.value)} className={inputCls}>
              <option value="">그룹 없음</option>
              {groups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name} ({g.tag_count})
                </option>
              ))}
            </select>
          </Field>
          <Field label="단위">
            <input value={unit} onChange={(e) => setUnit(e.target.value)} className={inputCls} placeholder="℃" />
          </Field>
          <Field label="정밀도 (소수 자릿수)" error={errors.precision}>
            <input
              type="number"
              min={0}
              max={6}
              value={precision}
              onChange={(e) => setPrecision(e.target.value)}
              className={inputCls}
            />
          </Field>
        </div>

        {/* 알람 임계값 */}
        <div className="rounded border border-fm-line bg-fm-panel-2/50 p-2.5">
          <span className="fm-label">알람 임계값</span>
          <div className="mt-1.5 grid grid-cols-2 gap-2">
            <Field label="경고 하한 (warn_low)" error={errors.warn}>
              <input type="number" step="any" value={warnLow} onChange={(e) => setWarnLow(e.target.value)} className={inputCls} />
            </Field>
            <Field label="경고 상한 (warn_high)">
              <input type="number" step="any" value={warnHigh} onChange={(e) => setWarnHigh(e.target.value)} className={inputCls} />
            </Field>
            <Field label="경보 하한 (alarm_low)" error={errors.alarm}>
              <input type="number" step="any" value={alarmLow} onChange={(e) => setAlarmLow(e.target.value)} className={inputCls} />
            </Field>
            <Field label="경보 상한 (alarm_high)">
              <input type="number" step="any" value={alarmHigh} onChange={(e) => setAlarmHigh(e.target.value)} className={inputCls} />
            </Field>
          </div>
          <div className="mt-2 grid grid-cols-2 gap-2">
            <Field label="데드밴드 (deadband)" hint="값이 이 폭 안에서 오가면 알람이 유지됩니다">
              <input type="number" step="any" min={0} value={deadband} onChange={(e) => setDeadband(e.target.value)} className={inputCls} />
            </Field>
            <Field label="활성">
              <select value={enabled ? '1' : '0'} onChange={(e) => setEnabled(e.target.value === '1')} className={inputCls}>
                <option value="1">활성</option>
                <option value="0">비활성</option>
              </select>
            </Field>
          </div>
        </div>

        {/* 색상 */}
        <Field label="색상">
          <div className="flex items-center gap-1.5">
            <input
              type="color"
              value={color}
              onChange={(e) => setColor(e.target.value)}
              className="h-7 w-9 cursor-pointer rounded border border-fm-line bg-fm-panel-2 p-0.5"
              aria-label="태그 색상"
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

        <FormHint>
          임계값을 비워두면 해당 구간은 경보하지 않습니다. 데이터셋을 전환하면 포인트 태그는
          (슬레이브·포인트명) 기준으로 재바인딩되고, 파생 태그는 이름으로 참조를 다시 해석합니다.
        </FormHint>
      </div>
    </Modal>
  )
}
