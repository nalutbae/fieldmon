/**
 * TwinContext 구현 — fieldmon 스토어(WS 스냅샷·선택·토스트)를 트윈 모듈 규격으로 감싼다.
 * React 에 의존하지 않으므로 모듈 쪽에서는 순수 TypeScript 로만 다루면 된다.
 */
import type { DataPointValue, Device } from '../types'
import { API_BASE, useFieldMon } from '../store'
import { useToast } from '../toastStore'
import type { PointKey, PointSample, TwinAction, TwinChip, TwinContext, TwinData, TwinWriteResult } from './types'

/** WS 스냅샷이 이 시간 넘게 오지 않으면 모든 값을 stale 로 본다 (스냅샷 주기 300ms × 10) */
export const SNAPSHOT_STALE_MS = 3000

export interface TwinUiSink {
  setChips(chips: TwinChip[]): void
  setActions(actions: TwinAction[]): void
  setIssues(issues: string[]): void
}

interface Index {
  devices: Device[]
  bySlave: Map<number, Device>
  byPoint: Map<string, { device: Device; point: DataPointValue }>
}

const keyOf = (ref: PointKey): [number, string] =>
  Array.isArray(ref) ? [ref[0] as number, ref[1] as string] : [(ref as { slave: number }).slave, (ref as { point: string }).point]

export function createTwinContext(
  host: HTMLElement,
  module: { id: string; title: string },
  ui: TwinUiSink,
): { ctx: TwinContext; destroy: () => void } {
  const controller = new AbortController()
  const listeners = new Set<(d: TwinData) => void>()
  const issues = new Map<string, string[]>()
  let index: Index | null = null
  let cached: { snap: unknown; at: number | null; data: TwinData } | null = null

  const getIndex = (): Index => {
    const devices = useFieldMon.getState().devices
    if (index && index.devices === devices) return index
    const bySlave = new Map<number, Device>()
    const byPoint = new Map<string, { device: Device; point: DataPointValue }>()
    for (const d of devices) {
      bySlave.set(d.slave_address, d)
      for (const p of d.values) byPoint.set(`${d.slave_address}|${p.name}`, { device: d, point: p })
    }
    index = { devices, bySlave, byPoint }
    return index
  }

  const data = (): TwinData => {
    const s = useFieldMon.getState()
    if (cached && cached.snap === s.snapshot && cached.at === s.lastMessageAt) return cached.data
    const d: TwinData = {
      ts: s.snapshot?.ts ?? 0,
      receivedAt: s.lastMessageAt,
      devices: s.devices,
      relations: s.activeRelations,
      tags: s.tagsLive,
      driver: s.snapshot?.serial ?? null,
      simulator: s.simulator,
    }
    cached = { snap: s.snapshot, at: s.lastMessageAt, data: d }
    return d
  }

  const linkStale = () => {
    const s = useFieldMon.getState()
    return s.status !== 'open' || s.lastMessageAt == null || Date.now() - s.lastMessageAt > SNAPSHOT_STALE_MS
  }

  const unsubscribe = useFieldMon.subscribe((s, prev) => {
    if (s.snapshot === prev.snapshot) return
    const d = data()
    for (const fn of listeners) {
      try {
        fn(d)
      } catch (err) {
        console.error(`[twin:${module.id}] onData 처리 중 오류`, err)
      }
    }
  })

  const ctx: TwinContext = {
    host,
    module,
    signal: controller.signal,

    data,
    onData(fn) {
      listeners.add(fn)
      return () => listeners.delete(fn)
    },
    sample(ref) {
      const [slave, name] = keyOf(ref)
      const idx = getIndex()
      const hit = idx.byPoint.get(`${slave}|${name}`)
      const dev = hit?.device ?? idx.bySlave.get(slave)
      const online = !!dev?.online
      const sample: PointSample = {
        value: hit ? hit.point.value : null,
        unit: hit?.point.unit ?? '',
        alarm: hit?.point.alarm ?? null,
        found: !!hit,
        online,
        stale: !online || linkStale(),
        deviceId: dev?.id ?? null,
      }
      return sample
    },
    device(slave) {
      return getIndex().bySlave.get(slave)
    },
    tag(name) {
      return useFieldMon.getState().tagsLive.find((t) => t.name === name)
    },
    validate(refs) {
      const idx = getIndex()
      if (idx.devices.length === 0) return [] // 아직 스냅샷 전 — 판단 보류
      const out: string[] = []
      for (const ref of refs) {
        const [slave, name] = keyOf(ref)
        const dev = idx.bySlave.get(slave)
        if (!dev) out.push(`국번 ${slave} 기기 없음 (포인트 "${name}")`)
        // 값이 아직 한 번도 안 온 포인트는 devices[].values 에 없다 — 기기가 오프라인이면 판단하지 않는다
        else if (dev.online && !idx.byPoint.has(`${slave}|${name}`)) out.push(`국번 ${slave} "${dev.name}" 에 포인트 "${name}" 없음`)
      }
      return out
    },

    selectedDeviceId: () => useFieldMon.getState().selectedDeviceId,
    selectDevice(id) {
      const cur = useFieldMon.getState().selectedDeviceId
      useFieldMon.getState().selectDevice(id != null && id === cur ? null : id)
    },

    setChips: (chips) => ui.setChips(chips),
    setActions: (actions) => ui.setActions(actions),
    reportIssues(source, list) {
      if (list.length) issues.set(source, [...list])
      else issues.delete(source)
      ui.setIssues([...issues.values()].flat())
    },
    toast: (message, tone = 'info') => useToast.getState().push(message, tone),

    async write(slave, address, value): Promise<TwinWriteResult> {
      const values = Array.isArray(value) ? value : [value]
      const res = await fetch(`${API_BASE}/io/write`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ slave, address, values }),
        signal: controller.signal,
      })
      if (res.status === 404 || res.status === 405)
        throw new Error('이 fieldmon 백엔드에는 쓰기 API(POST /api/io/write)가 없습니다 — 설명서 24장 "명령 쓰기 기능 추가" 참고')
      const body = (await res.json().catch(() => ({}))) as { detail?: unknown; ok?: boolean; raw_hex?: string }
      if (!res.ok) throw new Error(typeof body.detail === 'string' ? body.detail : `${res.status} ${res.statusText}`)
      return { ok: body.ok ?? true, raw_hex: body.raw_hex }
    },

    log: (...args) => console.info(`[twin:${module.id}]`, ...args),
  }

  return {
    ctx,
    destroy() {
      controller.abort()
      listeners.clear()
      unsubscribe()
      ui.setChips([])
      ui.setActions([])
      ui.setIssues([])
    },
  }
}
