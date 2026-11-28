import { useState } from 'react'
import type { ByteOrder, DataPointRecord } from '../../types'
import { BYTE_ORDERS, BYTE_ORDER_LABEL, DATA_TYPES, DATA_TYPE_BYTES } from '../../types'
import { maxBitIndex } from '../../lib/bytes'
import { createDataPoint, updateDataPoint } from '../../store'
import { Field, FormActions, FormHint, inputCls } from '../Form'
import { Modal } from '../Modal'

/** 바이트 테스터에서 새 포인트 폼을 미리 채울 때 쓰는 프리필. */
export interface PointPrefill {
  byte_index: number
  byte_length?: number
  data_type?: string
  byte_order?: ByteOrder
  device_id?: number
}

/**
 * 데이터 포인트 추가/수정 모달.
 *
 * `byte_length` 는 `data_type` 의 자연 길이와 같아야 한다 (백엔드 400 규칙).
 * 그래서 타입을 바꾸면 길이를 자동 갱신하고, 사용자가 직접 바꾼 경우
 * 불일치를 즉시 알려준다 — 서버 왕복 전에.
 */
export function DataPointFormModal({
  open,
  deviceId,
  point,
  prefill,
  onClose,
  onSaved,
}: {
  open: boolean
  /** 이 기기에 소속된 포인트를 만든다 (수정 모드에서는 무시) */
  deviceId: number | null
  /** null 이면 신규, 있으면 수정 */
  point: DataPointRecord | null
  prefill?: PointPrefill | null
  onClose: () => void
  onSaved: (id: number) => void
}) {
  if (!open) return null
  // 편집 대상/프리필이 바뀌면 key 가 바뀌어 폼 상태가 초기화된다.
  const key = point ? `edit-${point.id}` : `new-${prefill?.byte_index ?? 'x'}-${prefill?.data_type ?? 'd'}`
  return (
    <DataPointForm
      key={key}
      deviceId={deviceId}
      point={point}
      prefill={prefill ?? null}
      onClose={onClose}
      onSaved={onSaved}
    />
  )
}

function DataPointForm({
  deviceId,
  point,
  prefill,
  onClose,
  onSaved,
}: {
  deviceId: number | null
  point: DataPointRecord | null
  prefill: PointPrefill | null
  onClose: () => void
  onSaved: (id: number) => void
}) {
  const initialType = point?.data_type ?? prefill?.data_type ?? 'UINT16'
  const [name, setName] = useState(point?.name ?? '')
  const [byteIndex, setByteIndex] = useState(String(point?.byte_index ?? prefill?.byte_index ?? 0))
  const [byteLength, setByteLength] = useState(
    String(point?.byte_length ?? prefill?.byte_length ?? DATA_TYPE_BYTES[initialType] ?? 2),
  )
  const [dataType, setDataType] = useState(initialType)
  const [scale, setScale] = useState(String(point?.scale ?? 1))
  const [unit, setUnit] = useState(point?.unit ?? '')
  const [alarmMin, setAlarmMin] = useState(point?.alarm_min == null ? '' : String(point.alarm_min))
  const [alarmMax, setAlarmMax] = useState(point?.alarm_max == null ? '' : String(point.alarm_max))
  const [byteOrder, setByteOrder] = useState<ByteOrder>(point?.byte_order ?? prefill?.byte_order ?? 'DCBA')
  const [bitIndex, setBitIndex] = useState(point?.bit_index == null ? '' : String(point.bit_index))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [apiError, setApiError] = useState<string | null>(null)

  const naturalLength = DATA_TYPE_BYTES[dataType]
  const bitLimit = maxBitIndex(dataType)
  /** 1바이트 타입은 바이트 순서가 의미 없다 */
  const orderMatters = (naturalLength ?? 1) > 1

  const handleTypeChange = (next: string) => {
    setDataType(next)
    if (maxBitIndex(next) == null) setBitIndex('')
    // 타입이 바뀌면 길이를 자연 길이로 맞춰준다 (백엔드와 동일한 규칙).
    setByteLength(String(DATA_TYPE_BYTES[next] ?? 2))
  }

  const validate = (): boolean => {
    const next: Record<string, string> = {}

    if (name.trim() === '') next.name = '포인트 이름을 입력하세요'

    const idx = Number(byteIndex)
    if (byteIndex.trim() === '' || !Number.isInteger(idx) || idx < 0) {
      next.byte_index = '시작 바이트는 0 이상의 정수여야 합니다'
    }

    const len = Number(byteLength)
    if (!Number.isInteger(len) || len < 1) {
      next.byte_length = '바이트 길이는 1 이상의 정수여야 합니다'
    } else if (naturalLength != null && len !== naturalLength) {
      next.byte_length = `${dataType} 의 길이는 ${naturalLength} 바이트여야 합니다`
    }

    if (scale.trim() !== '' && !Number.isFinite(Number(scale))) {
      next.scale = '스케일은 숫자여야 합니다'
    }

    for (const [key, value] of [
      ['alarm_min', alarmMin],
      ['alarm_max', alarmMax],
    ] as const) {
      if (value.trim() !== '' && !Number.isFinite(Number(value))) {
        next[key] = '숫자여야 합니다'
      }
    }

    if (bitIndex.trim() !== '') {
      const bit = Number(bitIndex)
      if (bitLimit == null) next.bit_index = `${dataType} 는 비트를 지정할 수 없습니다 — 비워 두세요`
      else if (!Number.isInteger(bit) || bit < 0 || bit > bitLimit) {
        next.bit_index = `0~${bitLimit} 범위의 정수여야 합니다`
      }
    }

    if (alarmMin.trim() !== '' && alarmMax.trim() !== '') {
      if (Number(alarmMin) > Number(alarmMax)) {
        next.alarm_min = '최솟값이 최댓값보다 클 수 없습니다'
      }
    }

    setErrors(next)
    return Object.keys(next).length === 0
  }

  const handleSubmit = async () => {
    if (!validate()) return
    if (point) {
      setBusy(true)
      setApiError(null)
      try {
        await updateDataPoint(point.id, {
          name: name.trim(),
          byte_index: Number(byteIndex),
          byte_length: Number(byteLength),
          data_type: dataType,
          scale: scale.trim() === '' ? 1 : Number(scale),
          unit: unit.trim(),
          // null 로 보내면 백엔드가 경계를 해제한다 (PUT 은 null 을 허용).
          alarm_min: alarmMin.trim() === '' ? null : Number(alarmMin),
          alarm_max: alarmMax.trim() === '' ? null : Number(alarmMax),
          byte_order: byteOrder,
          bit_index: bitIndex.trim() === '' ? null : Number(bitIndex),
        })
        onSaved(point.id)
        onClose()
      } catch (err) {
        setApiError(err instanceof Error ? err.message : String(err))
      } finally {
        setBusy(false)
      }
      return
    }

    if (deviceId == null) {
      setApiError('기기를 먼저 선택하세요')
      return
    }
    setBusy(true)
    setApiError(null)
    try {
      const res = await createDataPoint({
        device_id: deviceId,
        name: name.trim(),
        byte_index: Number(byteIndex),
        byte_length: Number(byteLength),
        data_type: dataType,
        scale: scale.trim() === '' ? 1 : Number(scale),
        unit: unit.trim(),
        alarm_min: alarmMin.trim() === '' ? null : Number(alarmMin),
        alarm_max: alarmMax.trim() === '' ? null : Number(alarmMax),
        byte_order: byteOrder,
        bit_index: bitIndex.trim() === '' ? null : Number(bitIndex),
      })
      onSaved(res.id)
      onClose()
    } catch (err) {
      setApiError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      open
      title={point ? '포인트 수정' : '데이터 포인트 추가'}
      subtitle={point ? point.name : '바이트 오프셋과 해석 규칙을 정의합니다'}
      onClose={onClose}
      width="max-w-xl"
      footer={<FormActions onCancel={onClose} onSubmit={() => void handleSubmit()} busy={busy} />}
    >
      <div className="flex flex-col gap-3">
        {apiError ? (
          <div className="rounded border border-red-900/70 bg-red-500/10 px-2.5 py-1.5 text-[11px] text-red-300">
            {apiError}
          </div>
        ) : null}

        <Field label="포인트 이름" required error={errors.name}>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            className={inputCls}
            placeholder="베어링 온도"
          />
        </Field>

        <div className="grid grid-cols-3 gap-3">
          <Field label="시작 바이트" required error={errors.byte_index} hint="페이로드 기준 오프셋">
            <input
              type="number"
              min={0}
              value={byteIndex}
              onChange={(e) => setByteIndex(e.target.value)}
              className={inputCls}
            />
          </Field>

          <Field label="바이트 길이" required error={errors.byte_length} hint={`${dataType} 고정 ${naturalLength}B`}>
            <input
              type="number"
              min={1}
              value={byteLength}
              onChange={(e) => setByteLength(e.target.value)}
              className={inputCls}
            />
          </Field>

          <Field label="데이터 타입" required>
            <select value={dataType} onChange={(e) => handleTypeChange(e.target.value)} className={inputCls}>
              {DATA_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t} ({DATA_TYPE_BYTES[t]}B)
                </option>
              ))}
            </select>
          </Field>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <Field
            label="바이트 순서"
            hint={orderMatters ? 'Modbus 장비는 보통 ABCD, 워드 스왑 PLC 는 CDAB' : '1바이트 타입은 순서 영향 없음'}
          >
            <select
              value={byteOrder}
              onChange={(e) => setByteOrder(e.target.value as ByteOrder)}
              disabled={!orderMatters}
              className={inputCls}
            >
              {BYTE_ORDERS.map((o) => (
                <option key={o} value={o}>
                  {BYTE_ORDER_LABEL[o]}
                </option>
              ))}
            </select>
          </Field>

          <Field
            label="비트 (bit_index)"
            error={errors.bit_index}
            hint={bitLimit == null ? `${dataType} 는 비트 지정 불가` : `비우면 값 전체 · 0~${bitLimit} (0 = LSB)`}
          >
            <input
              type="number"
              min={0}
              max={bitLimit ?? undefined}
              value={bitIndex}
              onChange={(e) => setBitIndex(e.target.value)}
              disabled={bitLimit == null}
              className={inputCls}
              placeholder="상태 워드 비트"
            />
          </Field>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <Field label="스케일" error={errors.scale} hint="실측값 = 원시값 × 스케일">
            <input
              type="number"
              step="any"
              value={scale}
              onChange={(e) => setScale(e.target.value)}
              className={inputCls}
              placeholder="0.1"
            />
          </Field>

          <Field label="단위">
            <input
              value={unit}
              onChange={(e) => setUnit(e.target.value)}
              className={inputCls}
              placeholder="bar"
            />
          </Field>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <Field label="알람 하한" error={errors.alarm_min} hint="비우면 해제">
            <input
              type="number"
              step="any"
              value={alarmMin}
              onChange={(e) => setAlarmMin(e.target.value)}
              className={inputCls}
              placeholder="1.0"
            />
          </Field>

          <Field label="알람 상한" error={errors.alarm_max} hint="비우면 해제">
            <input
              type="number"
              step="any"
              value={alarmMax}
              onChange={(e) => setAlarmMax(e.target.value)}
              className={inputCls}
              placeholder="25.0"
            />
          </Field>
        </div>

        <FormHint>
          시작 바이트는 페이로드(데이터 영역) 기준 오프셋입니다 — 프레임 헤더와 CRC 는 포함하지 않습니다.
          Modbus 폴링에서는 기기의 폴링 시작 주소가 0번 바이트이며, 레지스터 r 은
          byte_index = (r − 시작 주소) × 2, 코일 n 은 byte_index = n ÷ 8 · 비트 = n mod 8 입니다.
        </FormHint>
      </div>
    </Modal>
  )
}
