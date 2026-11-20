import { useState } from 'react'
import type { DeviceRecord } from '../../types'
import { createDevice, updateDevice } from '../../store'
import { Field, FormActions, FormHint, inputCls } from '../Form'
import { Modal } from '../Modal'

/**
 * 기기 추가/수정 모달.
 *
 * 검증은 백엔드와 같은 규칙을 프런트에서 먼저 적용한다 —
 * 그래야 사용자가 왕복을 마친 뒤에야 400 을 보지 않는다.
 *
 * 폼 초기화는 `key` 로 재마운트해서 처리한다 (effect + setState 는 렌더 2회차를 만든다).
 */
export function DeviceFormModal({
  open,
  device,
  onClose,
  onSaved,
}: {
  open: boolean
  /** null 이면 신규 등록, 있으면 수정 */
  device: DeviceRecord | null
  onClose: () => void
  onSaved: (id: number) => void
}) {
  if (!open) return null
  // 대상이 바뀌면 key 가 바뀌어 폼 상태가 통째로 초기화된다.
  return <DeviceForm key={device?.id ?? 'new'} device={device} onClose={onClose} onSaved={onSaved} />
}

function DeviceForm({
  device,
  onClose,
  onSaved,
}: {
  device: DeviceRecord | null
  onClose: () => void
  onSaved: (id: number) => void
}) {
  const [slave, setSlave] = useState(device ? String(device.slave_address) : '')
  const [name, setName] = useState(device?.name ?? '')
  const [description, setDescription] = useState(device?.description ?? '')
  const [posX, setPosX] = useState(String(device?.pos_x ?? 0))
  const [posY, setPosY] = useState(String(device?.pos_y ?? 0))
  const [posZ, setPosZ] = useState(String(device?.pos_z ?? 0))
  const [meshId, setMeshId] = useState(device?.mesh_id ?? 'box')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [apiError, setApiError] = useState<string | null>(null)

  const validate = (): boolean => {
    const next: Record<string, string> = {}

    const slaveNum = Number(slave.trim())
    if (slave.trim() === '') {
      next.slave = '슬레이브 주소를 입력하세요'
    } else if (!Number.isInteger(slaveNum)) {
      next.slave = '슬레이브 주소는 정수여야 합니다'
    } else if (slaveNum < 1 || slaveNum > 247) {
      next.slave = '슬레이브 주소는 1~247 범위여야 합니다'
    }

    if (name.trim() === '') next.name = '기기 이름을 입력하세요'

    for (const [key, value] of [
      ['pos_x', posX],
      ['pos_y', posY],
      ['pos_z', posZ],
    ] as const) {
      if (value.trim() === '') continue
      if (!Number.isFinite(Number(value))) next[key] = '숫자여야 합니다'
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
        slave_address: Number(slave.trim()),
        name: name.trim(),
        description: description.trim(),
        pos_x: Number(posX || 0),
        pos_y: Number(posY || 0),
        pos_z: Number(posZ || 0),
        mesh_id: meshId.trim() || 'box',
      }
      if (device) {
        await updateDevice(device.id, body)
        onSaved(device.id)
      } else {
        const res = await createDevice(body)
        onSaved(res.id)
      }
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
      title={device ? '기기 수정' : '기기 추가'}
      subtitle={device ? `#${device.slave_address} ${device.name}` : '새 기기를 등록합니다'}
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

        <div className="grid grid-cols-2 gap-3">
          <Field label="슬레이브 주소" required error={errors.slave} hint="1~247 (RS-485 노드 주소)">
            <input
              type="number"
              min={1}
              max={247}
              value={slave}
              onChange={(e) => setSlave(e.target.value)}
              className={inputCls}
              placeholder="1"
            />
          </Field>

          <Field label="메시 그룹" hint="3D 트윈 그룹 ID (F3)">
            <input
              value={meshId}
              onChange={(e) => setMeshId(e.target.value)}
              className={inputCls}
              placeholder="box"
            />
          </Field>
        </div>

        <Field label="기기 이름" required error={errors.name}>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            className={inputCls}
            placeholder="사출성형 펌프 A"
          />
        </Field>

        <Field label="설명">
          <input
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            className={inputCls}
            placeholder="설치 위치 · 역할"
          />
        </Field>

        <div>
          <span className="fm-label">3D 좌표 (pos_x / pos_y / pos_z)</span>
          <div className="mt-1 grid grid-cols-3 gap-3">
            <Field label="X" error={errors.pos_x}>
              <input
                type="number"
                step="0.1"
                value={posX}
                onChange={(e) => setPosX(e.target.value)}
                className={inputCls}
              />
            </Field>
            <Field label="Y" error={errors.pos_y}>
              <input
                type="number"
                step="0.1"
                value={posY}
                onChange={(e) => setPosY(e.target.value)}
                className={inputCls}
              />
            </Field>
            <Field label="Z" error={errors.pos_z}>
              <input
                type="number"
                step="0.1"
                value={posZ}
                onChange={(e) => setPosZ(e.target.value)}
                className={inputCls}
              />
            </Field>
          </div>
        </div>

        <FormHint>
          슬레이브 주소는 유니크해야 하며, 수정 시 중복이면 백엔드가 409 로 거절합니다.
          좌표는 3D 디지털 트윈(F3)에서 기기 배치를 그릴 때 쓰입니다.
        </FormHint>
      </div>
    </Modal>
  )
}
