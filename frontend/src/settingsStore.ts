import { create } from 'zustand'
import type { LogRecord, SerialConfig, Stats } from './types'
import { getLogs, getSerialConfig, getSerialPorts, getStats } from './store'
import type { SerialPortInfo } from './store'

/**
 * Tab 5 (설정 · DB 관리) 공통 스토어.
 *
 * Tab2/Tab3 이 `mapperStore` 로 CRUD 대상 목록을 관리하듯, Tab5 는
 * 통신 설정 · DB 통계 · 포트 목록을 여기서 한 번만 로드해 나눠 쓴다.
 *
 * WS 스냅샷에는 통신 설정이 없으므로 REST 로 따로 가져와야 한다.
 */
export interface SettingsState {
  /** 백엔드에 저장된 시리얼 설정 (DB `serial_configs` 행) */
  config: SerialConfig | null
  /** OS 에서 감지된 시리얼 포트 목록 */
  ports: SerialPortInfo[]
  /** 포트 목록 조회 중인지 (조회 버튼 스피너) */
  portsLoading: boolean
  /** 백엔드 런타임 통계 */
  stats: Stats | null
  /** 가장 최근 수신 로그 1건 — "마지막 패킷" 표시용 */
  lastLog: LogRecord | null
  loading: boolean
  loadError: string | null
  /** 마지막으로 백업/초기화 등 DB 작업을 수행한 시각 (사용자 안내용) */
  lastAction: string | null

  refresh: () => Promise<void>
  /** DB 통계·최근 로그만 갱신 (설정은 건드리지 않음) — 자동 폴링용. */
  refreshStats: () => Promise<void>
  loadPorts: () => Promise<void>
  setConfig: (config: SerialConfig) => void
  setLastAction: (message: string) => void
}

export const useSettings = create<SettingsState>((set) => ({
  config: null,
  ports: [],
  portsLoading: false,
  stats: null,
  lastLog: null,
  loading: false,
  loadError: null,
  lastAction: null,

  refresh: async () => {
    set({ loading: true, loadError: null })
    try {
      const [config, stats, logs] = await Promise.all([
        getSerialConfig(),
        getStats(),
        getLogs(1),
      ])
      set({
        config,
        stats,
        lastLog: logs[0] ?? null,
        loading: false,
      })
    } catch (err) {
      set({ loading: false, loadError: err instanceof Error ? err.message : String(err) })
    }
  },

  refreshStats: async () => {
    try {
      const [stats, logs] = await Promise.all([getStats(), getLogs(1)])
      set({ stats, lastLog: logs[0] ?? null })
    } catch (err) {
      set({ loadError: err instanceof Error ? err.message : String(err) })
    }
  },

  loadPorts: async () => {
    set({ portsLoading: true })
    try {
      const ports = await getSerialPorts()
      set({ ports, portsLoading: false })
    } catch (err) {
      set({ portsLoading: false, loadError: err instanceof Error ? err.message : String(err) })
    }
  },

  setConfig: (config) => set({ config }),
  setLastAction: (lastAction) => set({ lastAction }),
}))
