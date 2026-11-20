import { create } from 'zustand'
import type { DataPointRecord, DeviceRecord, LogRecord, RelationRecord } from './types'
import { getDataPoints, getDevices, getLogs, getRelations } from './store'

/**
 * Tab2(기기·포인트 매퍼) / Tab3(관계 빌더) 공통 데이터 스토어.
 *
 * WS 스냅샷은 실시간 값만 담으므로 CRUD 대상(기기·포인트·관계) 목록은 REST 로
 * 따로 가져온다. 두 탭이 같은 목록을 쓰므로 한 곳에서 관리한다.
 *
 * 기기 "선택" 상태는 전역 `useFieldMon.selectedDeviceId` 를 쓴다 —
 * Tab1 카드 선택과 Tab2 목록 선택이 같은 장치를 가리키는 편이 자연스럽다.
 */
export interface MapperState {
  devices: DeviceRecord[]
  points: DataPointRecord[]
  relations: RelationRecord[]
  /** 바이트 테스터용 최근 수신 로그 */
  logs: LogRecord[]
  loading: boolean
  loadError: string | null
  refresh: () => Promise<void>
  loadLogs: () => Promise<void>
}

export const useMapper = create<MapperState>((set) => ({
  devices: [],
  points: [],
  relations: [],
  logs: [],
  loading: false,
  loadError: null,

  refresh: async () => {
    set({ loading: true, loadError: null })
    try {
      const [devices, points, relations] = await Promise.all([
        getDevices(),
        getDataPoints(),
        getRelations(),
      ])
      set({ devices, points, relations, loading: false })
    } catch (err) {
      set({ loading: false, loadError: err instanceof Error ? err.message : String(err) })
    }
  },

  loadLogs: async () => {
    try {
      const logs = await getLogs(20)
      set({ logs })
    } catch (err) {
      set({ loadError: err instanceof Error ? err.message : String(err) })
    }
  },
}))

/** 기기 id → 기기 레코드. */
export function deviceById(devices: DeviceRecord[], id: number | null | undefined): DeviceRecord | undefined {
  if (id == null) return undefined
  return devices.find((d) => d.id === id)
}

/** 포인트 id → 포인트 레코드. */
export function pointById(points: DataPointRecord[], id: number | null | undefined): DataPointRecord | undefined {
  if (id == null) return undefined
  return points.find((p) => p.id === id)
}
