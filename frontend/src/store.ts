import { create } from 'zustand'
import type {
  DataPointRecord,
  DataPointValue,
  DatasetSummary,
  Device,
  DeviceRecord,
  LogRecord,
  Packet,
  TagLive,
  Relation,
  RelationRecord,
  SerialConfig,
  Stats,
  WsSnapshot,
} from './types'

// =====================================================================
// REST 헬퍼 (F2 기기/포인트 매퍼, F4 설정·DB 관리에서 함께 사용)
// =====================================================================

export const API_BASE = '/api'

/**
 * 공통 fetch 래퍼. FastAPI 에러 본문({detail})을 그대로 Error.message 로 승격한다.
 * 호출부가 detail 문자열을 그대로 화면에 보여줄 수 있게 한다.
 */
export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`
    try {
      const body = (await res.json()) as { detail?: unknown }
      if (typeof body.detail === 'string') detail = body.detail
      else if (body.detail != null) detail = JSON.stringify(body.detail)
    } catch {
      // 본문이 JSON 이 아닌 경우 기본 메시지를 유지한다.
    }
    throw new Error(detail)
  }
  return (await res.json()) as T
}

// ---------- 기기 ----------
export const getDevices = () => request<{ devices: DeviceRecord[] }>('/devices').then((r) => r.devices)
export const createDevice = (body: Partial<DeviceRecord>) =>
  request<{ id: number }>('/devices', { method: 'POST', body: JSON.stringify(body) })
export const updateDevice = (id: number, body: Partial<DeviceRecord>) =>
  request<{ ok: boolean }>(`/devices/${id}`, { method: 'PUT', body: JSON.stringify(body) })
export const deleteDevice = (id: number) => request<{ ok: boolean }>(`/devices/${id}`, { method: 'DELETE' })

// ---------- 데이터 포인트 ----------
export const getDataPoints = (deviceId?: number) =>
  request<{ data_points: DataPointRecord[] }>(
    deviceId == null ? '/datapoints' : `/datapoints?device_id=${deviceId}`,
  ).then((r) => r.data_points)
export const createDataPoint = (body: Partial<DataPointRecord>) =>
  request<{ id: number }>('/datapoints', { method: 'POST', body: JSON.stringify(body) })
export const updateDataPoint = (id: number, body: Partial<DataPointRecord>) =>
  request<{ ok: boolean }>(`/datapoints/${id}`, { method: 'PUT', body: JSON.stringify(body) })
export const deleteDataPoint = (id: number) =>
  request<{ ok: boolean }>(`/datapoints/${id}`, { method: 'DELETE' })

// ---------- 데이터 관계 ----------
export const getRelations = () => request<{ relations: RelationRecord[] }>('/relations').then((r) => r.relations)
export const createRelation = (body: Partial<RelationRecord>) =>
  request<{ id: number }>('/relations', { method: 'POST', body: JSON.stringify(body) })
export const updateRelation = (id: number, body: Partial<RelationRecord>) =>
  request<{ ok: boolean }>(`/relations/${id}`, { method: 'PUT', body: JSON.stringify(body) })
export const deleteRelation = (id: number) => request<{ ok: boolean }>(`/relations/${id}`, { method: 'DELETE' })

// ---------- 로그 / 통계 / 설정 ----------
export const getLogs = (limit = 50, deviceId?: number) =>
  request<{ logs: LogRecord[] }>(
    deviceId == null ? `/logs?limit=${limit}` : `/logs?limit=${limit}&device_id=${deviceId}`,
  ).then((r) => r.logs)
export const getStats = () => request<Stats>('/stats')
export const getSerialConfig = () => request<SerialConfig>('/serial/config')
export const updateSerialConfig = (body: Partial<SerialConfig>) =>
  request<SerialConfig>('/serial/config', { method: 'PUT', body: JSON.stringify(body) })
export const getSerialPorts = () => request<{ ports: SerialPortInfo[] }>('/serial/ports').then((r) => r.ports)
export const setSimulator = (enabled: boolean) =>
  request<{ simulator: boolean }>('/serial/simulator', {
    method: 'POST',
    body: JSON.stringify({ enabled }),
  })

// ---------- DB 관리 ----------

/**
 * DB 백업 파일을 브라우저 다운로드로 받는다.
 *
 * 백엔드가 `FileResponse`(바이너리)를 돌려주므로 공통 `request()` 경로를 쓸 수 없다 —
 * JSON 파싱이 실패한다. 여기서는 blob 으로 받아 임시 URL 을 클릭시킨다.
 *
 * @returns 다운로드된 파일명 (성공 시)
 */
export async function downloadDbBackup(): Promise<string> {
  const res = await fetch(`${API_BASE}/db/backup`)
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`
    try {
      const body = (await res.json()) as { detail?: unknown }
      if (typeof body.detail === 'string') detail = body.detail
    } catch {
      // 본문이 JSON 이 아닌 경우 기본 메시지를 유지한다.
    }
    throw new Error(detail)
  }
  // 서버가 준 파일명을 그대로 쓰고, 없으면 타임스탬프로 대체한다.
  const disposition = res.headers.get('content-disposition') ?? ''
  const match = /filename="?([^";]+)"?/.exec(disposition)
  const filename = match?.[1] ?? `fieldmon-backup-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '')}.db`
  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  // 클릭 후에는 해제해야 브라우저 다운로드가 취소되지 않는다.
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
  return filename
}

/**
 * DB를 **현재 활성 데이터셋** 시드로 초기화 (로그·카운터·AUTOINCREMENT 포함).
 *
 * 프런트의 "기본 공장 데이터로 리셋" 버튼은 라벨과 동작을 일치시키기 위해
 * 이 엔드포인트 대신 `loadDataset('factory')` 를 쓴다 — 라벨이 "factory" 라면
 * 실제 결과도 factory 여야 한다.
 */
export const resetDb = () =>
  request<{ ok: boolean; message: string }>('/db/reset', { method: 'POST' })

// ---------- 데이터셋 프로파일 ----------

/** 사용 가능한 데이터셋 프로파일 목록 (현재 활성 프로파일 표시 포함). */
export const getDatasets = () => request<DatasetSummary[]>('/datasets')

/**
 * 데이터셋 프로파일을 전환한다 (전체 초기화 후 재시드 — 파괴적 작업).
 *
 * 백엔드는 `confirm=true` 를 요구한다. 프런트에서 확인 다이얼로그를 거쳐
 * 호출할 때만 `true` 를 넘긴다.
 */
export const loadDataset = (name: string) =>
  request<{
    ok: boolean
    dataset: string
    message: string
    devices: number
    points: number
    relations: number
  }>('/db/load-dataset', {
    method: 'POST',
    body: JSON.stringify({ name, confirm: true }),
  })

export interface SerialPortInfo {
  device: string
  description: string
  hwid: string
}

// =====================================================================
// WebSocket 연결 관리
// =====================================================================

export type ConnectionStatus = 'idle' | 'connecting' | 'open' | 'reconnecting' | 'closed'

export type TabId = 'monitor' | 'devices' | 'relations' | 'tags' | 'alarms' | 'twin' | 'settings'

/** 백엔드가 노출하는 활성 탭 목록. App.tsx 사이드바가 이 순서를 따른다. */
export const TAB_IDS: TabId[] = ['monitor', 'devices', 'relations', 'tags', 'alarms', 'twin', 'settings']

const RECONNECT_BASE_MS = 1000
const RECONNECT_MAX_MS = 15000
const RECONNECT_FACTOR = 1.8
const PING_INTERVAL_MS = 15000

/** vite 프록시(/ws → ws://127.0.0.1:8710) 경유. 배포 시엔 VITE_WS_URL 로 오버라이드. */
function resolveWsUrl(): string {
  const override = import.meta.env.VITE_WS_URL
  if (override) return override
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${window.location.host}/ws/telemetry`
}

// 모듈 스코프 — React 리렌더와 무관하게 소켓 수명 주기를 관리한다.
let socket: WebSocket | null = null
let reconnectTimer: number | null = null
let pingTimer: number | null = null
let reconnectAttempt = 0
let shouldReconnect = false

function clearTimers() {
  if (reconnectTimer !== null) {
    window.clearTimeout(reconnectTimer)
    reconnectTimer = null
  }
  if (pingTimer !== null) {
    window.clearInterval(pingTimer)
    pingTimer = null
  }
}

/** 콘솔 히스토리 최대 행 수. */
export const PACKET_HISTORY_MAX = 300

/**
 * Raw Hex 콘솔 폰트 크기 단계 (px).
 * A- / A+ 버튼이 이 배열 안에서만 이동한다 (0 = 가장 작게).
 */
export const CONSOLE_FONT_STEPS = [9, 10, 11, 12, 14, 16] as const

/** 기본 콘솔 폰트 크기 단계 (11px = 기존 값). */
export const CONSOLE_FONT_STEP_DEFAULT = 2

/**
 * 패킷 중복 제거 키.
 * 스냅샷은 매번 최근 30건을 담아오므로 같은 패킷이 반복으로 들어온다.
 */
function packetKey(p: Packet): string {
  return `${p.ts.toFixed(4)}|${p.slave}|${p.hex}`
}

// 누적 히스토리 + 이미 반영한 패킷 키 집합 (모듈 스코프 — 소켓과 같은 수명주기).
let packetHistory: Packet[] = []
let seenPacketKeys = new Set<string>()

/**
 * 패킷 누적 정지 여부.
 * 콘솔에서 "일시정지"를 누르면 스토어 accumulation 이 멈춘다.
 */
let packetsPaused = false

function mergePackets(incoming: Packet[]): Packet[] {
  if (packetsPaused) return packetHistory
  if (incoming.length === 0) return packetHistory

  const fresh: Packet[] = []
  for (const p of incoming) {
    const key = packetKey(p)
    if (seenPacketKeys.has(key)) continue
    seenPacketKeys.add(key)
    fresh.push(p)
  }
  if (fresh.length === 0) return packetHistory

  // fresh 는 최신순(내림차순) — 앞에 붙이면 내림차순이 유지된다.
  packetHistory = [...fresh, ...packetHistory]
  if (packetHistory.length > PACKET_HISTORY_MAX) {
    packetHistory = packetHistory.slice(0, PACKET_HISTORY_MAX)
  }

  // 키 집합이 무한 증가하지 않도록, 잘려나간 만큼만 정리한다.
  if (seenPacketKeys.size > PACKET_HISTORY_MAX * 4) {
    seenPacketKeys = new Set(packetHistory.map(packetKey))
  }
  return packetHistory
}

/** 콘솔 버퍼 비우기. */
function resetPacketHistory(): Packet[] {
  packetHistory = []
  seenPacketKeys = new Set()
  return packetHistory
}

/**
 * 패킷 throughput 계산용 롤링 윈도우 (최근 RATE_WINDOW_S 초).
 *
 * 백엔드는 시뮬레이터 패킷을 0.45초마다, 스냅샷을 0.3초마다 방송한다.
 * 두 주기가 어긋나므로 스냅샷 2회 차분만 보면 0 ↔ 3.3pps 로 톱니처럼 출렁인다.
 * 넓은 윈도우(4초 ≈ 9패킷)로 평균을 내면 흔들림 없는 숫자가 나온다.
 */
const RATE_WINDOW_S = 4

let rateSamples: { ts: number; total: number }[] = []

function computeRate(snap: WsSnapshot): number {
  rateSamples.push({ ts: snap.ts, total: snap.total_packets })

  // 백엔드 재시작으로 total_packets 이 감소하면 윈도우를 버리고 다시 채운다.
  const last = rateSamples[rateSamples.length - 1]
  const prev = rateSamples[rateSamples.length - 2]
  if (prev && last.total < prev.total) {
    rateSamples = [last]
    return 0
  }

  const cutoff = snap.ts - RATE_WINDOW_S
  while (rateSamples.length > 2 && rateSamples[0].ts < cutoff) rateSamples.shift()

  const first = rateSamples[0]
  const dt = last.ts - first.ts
  if (dt <= 0.05) return 0
  const dPackets = last.total - first.total
  if (dPackets < 0) return 0
  return dPackets / dt
}

function applySnapshot(snap: WsSnapshot) {
  const rate = computeRate(snap)

  // 서버가 총 패킷 카운터를 되돌린 경우(재시작 · 데이터셋 전환)에는
  // 이전 세션의 패킷이 누적 버퍼에 남아 새 데이터와 섞여 보인다 → 버퍼를 비운다.
  // 스냅샷이 만들어진 시점과 도착 시점이 달라 "전환 직전" 스냅샷이 뒤늦게
  // 도착할 수 있으므로, 다음 스냅샷의 카운터 감소로 한 번 더 정리된다.
  if (snap.total_packets < useFieldMon.getState().totalPackets) {
    resetPacketHistory()
  }

  useFieldMon.setState({
    snapshot: snap,
    devices: snap.devices,
    activeRelations: snap.active_relations,
    packets: mergePackets(snap.packets),
    totalPackets: snap.total_packets,
    simulator: snap.simulator,
    uptimeS: snap.uptime_s,
    packetsPerSecond: rate,
    lastMessageAt: Date.now(),
    tagsLive: snap.tags ?? [],
  })
}

function scheduleReconnect() {
  if (!shouldReconnect) return
  reconnectAttempt += 1
  const backoff = Math.min(RECONNECT_BASE_MS * RECONNECT_FACTOR ** (reconnectAttempt - 1), RECONNECT_MAX_MS)
  // 지터 — 여러 탭이 동시에 재연결할 때 백엔드에 쏠리지 않게.
  const delay = backoff * (0.75 + Math.random() * 0.5)
  useFieldMon.setState({ status: 'reconnecting', reconnectAttempt })

  reconnectTimer = window.setTimeout(() => {
    reconnectTimer = null
    openSocket()
  }, delay)
}

function openSocket() {
  if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) return

  const url = resolveWsUrl()
  useFieldMon.setState((s) => ({
    status: s.status === 'open' ? 'reconnecting' : 'connecting',
    wsUrl: url,
  }))

  let ws: WebSocket
  try {
    ws = new WebSocket(url)
  } catch (err) {
    useFieldMon.setState({ status: 'reconnecting', lastError: err instanceof Error ? err.message : String(err) })
    scheduleReconnect()
    return
  }
  socket = ws

  ws.onopen = () => {
    reconnectAttempt = 0
    // 재연결 시 이전 세션의 rate 윈도우는 버린다 — 새 연결 직후 첫 수치가 튀지 않도록.
    rateSamples = []
    useFieldMon.setState({ status: 'open', reconnectAttempt: 0, lastError: null })
    if (pingTimer !== null) window.clearInterval(pingTimer)
    pingTimer = window.setInterval(() => {
      if (ws.readyState === WebSocket.OPEN) ws.send('ping')
    }, PING_INTERVAL_MS)
  }

  ws.onmessage = (ev) => {
    if (typeof ev.data !== 'string') return
    try {
      const parsed = JSON.parse(ev.data) as WsSnapshot
      if (parsed?.type === 'snapshot') applySnapshot(parsed)
    } catch {
      // 서버는 'ping' 등 문자열도 받을 수 있으므로 JSON 이 아니면 무시한다.
    }
  }

  ws.onerror = () => {
    useFieldMon.setState({ lastError: 'WebSocket 연결 오류' })
  }

  ws.onclose = () => {
    if (pingTimer !== null) {
      window.clearInterval(pingTimer)
      pingTimer = null
    }
    if (socket === ws) socket = null
    if (!shouldReconnect) {
      useFieldMon.setState({ status: 'closed' })
      return
    }
    scheduleReconnect()
  }
}

// =====================================================================
// Store
// =====================================================================

export interface FieldMonState {
  // 연결 상태
  status: ConnectionStatus
  wsUrl: string
  reconnectAttempt: number
  lastMessageAt: number | null
  lastError: string | null

  // 스냅샷 원본
  snapshot: WsSnapshot | null
  devices: Device[]
  activeRelations: Relation[]
  /** 최신 패킷 30건 (최신순) */
  packets: Packet[]
  totalPackets: number
  simulator: boolean
  uptimeS: number
  packetsPerSecond: number

  // UI
  activeTab: TabId
  selectedDeviceId: number | null
  /** Raw Hex 콘솔 일시정지 여부 */
  packetsPaused: boolean
  /** Raw Hex 콘솔 텍스트 필터 */
  consoleFilter: string
  /** 태그 현재값 (WS 스냅샷) */
  tagsLive: TagLive[]
  /** Raw Hex 콘솔 전체화면(오버레이) 확대 여부 */
  consoleExpanded: boolean
  /** Raw Hex 콘솔 폰트 크기 단계 인덱스 (CONSOLE_FONT_STEPS 기준) */
  consoleFontStep: number

  // 액션
  connect: () => void
  disconnect: () => void
  reconnectNow: () => void
  setActiveTab: (tab: TabId) => void
  selectDevice: (id: number | null) => void
  toggleSimulator: (enabled: boolean) => Promise<void>
  setPacketsPaused: (paused: boolean) => void
  setConsoleFilter: (filter: string) => void
  setConsoleExpanded: (expanded: boolean) => void
  /**
   * 콘솔 폰트 크기 단계 변경.
   * 함수형 갱신도 받는다 — 연속 클릭 시 이전 렌더의 값을 읽어 한 단계만 이동하는 버그를 막는다.
   */
  setConsoleFontStep: (step: number | ((prev: number) => number)) => void
  clearPackets: () => void
}

export const useFieldMon = create<FieldMonState>((set, get) => ({
  status: 'idle',
  wsUrl: '',
  reconnectAttempt: 0,
  lastMessageAt: null,
  lastError: null,

  snapshot: null,
  devices: [],
  activeRelations: [],
  packets: [],
  totalPackets: 0,
  simulator: false,
  uptimeS: 0,
  packetsPerSecond: 0,

  activeTab: 'monitor',
  selectedDeviceId: null,
  packetsPaused: false,
  consoleFilter: '',
  tagsLive: [],
  consoleExpanded: false,
  consoleFontStep: CONSOLE_FONT_STEP_DEFAULT,

  connect: () => {
    shouldReconnect = true
    if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) return
    openSocket()
  },

  disconnect: () => {
    shouldReconnect = false
    clearTimers()
    reconnectAttempt = 0
    if (socket) {
      const ws = socket
      socket = null
      ws.onclose = null
      ws.close()
    }
    set({ status: 'closed', reconnectAttempt: 0 })
  },

  reconnectNow: () => {
    clearTimers()
    reconnectAttempt = 0
    if (socket) {
      const ws = socket
      socket = null
      ws.onclose = null
      ws.close()
    }
    shouldReconnect = true
    openSocket()
  },

  setActiveTab: (tab) => set({ activeTab: tab }),

  selectDevice: (id) => set({ selectedDeviceId: id }),

  toggleSimulator: async (enabled) => {
    // 낙관적 반영 — WS 스냅샷이 오면 서버 실제 값으로 덮어써진다.
    set({ simulator: enabled })
    try {
      await setSimulator(enabled)
    } catch (err) {
      set({ simulator: get().simulator })
      throw err
    }
  },

  setPacketsPaused: (paused) => {
    packetsPaused = paused
    set({ packetsPaused: paused })
  },

  setConsoleFilter: (filter) => set({ consoleFilter: filter }),

  setConsoleExpanded: (expanded) => set({ consoleExpanded: expanded }),

  setConsoleFontStep: (step) =>
    set((s) => {
      const next = typeof step === 'function' ? step(s.consoleFontStep) : step
      return {
        consoleFontStep: Math.max(0, Math.min(CONSOLE_FONT_STEPS.length - 1, next)),
      }
    }),

  clearPackets: () => {
    set({ packets: resetPacketHistory() })
  },
}))

// ---------- 셀렉터 (파생 값) ----------

export const selectOnlineCount = (s: FieldMonState) => s.devices.reduce((n, d) => n + (d.online ? 1 : 0), 0)
export const selectAlarmCount = (s: FieldMonState) => s.devices.reduce((n, d) => n + d.alarms, 0)

/**
 * 기기 id → 최신 측정값 목록.
 * F3(3D 디지털 트윈)에서 메시 배치 색상/라벨에 쓴다.
 */
export function selectLatestValues(devices: Device[]): Map<number, DataPointValue[]> {
  const map = new Map<number, DataPointValue[]>()
  for (const d of devices) map.set(d.id, d.values)
  return map
}
