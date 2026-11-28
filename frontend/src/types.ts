/**
 * FieldMon 백엔드 스키마 타입.
 *
 * 소스: backend/app/main.py (build_snapshot) + backend/app/routes.py (REST).
 * 필드명은 백엔드가 그대로 snake_case 로 내려주므로 여기서도 그대로 유지한다.
 * 프론트에서 이름을 바꾸면 탭 간 매핑이 꼬이므로 **변경 금지**.
 */

/** 알람 상태. backend: "high" | "low" | null */
export type AlarmState = 'high' | 'low' | null

/** 기기 한 점이 갖는 실측값 스냅샷. backend: data_points[].values[] */
export interface DataPointValue {
  point_id: number
  name: string
  value: number
  unit: string
  alarm: AlarmState
  /** 하한 경보값 (alarm_min). 미설정 시 null */
  min: number | null
  /** 상한 경보값 (alarm_max). 미설정 시 null */
  max: number | null
}

/** 기기. backend: devices[] */
export interface Device {
  id: number
  slave_address: number
  name: string
  description: string
  pos_x: number
  pos_y: number
  pos_z: number
  mesh_id: string
  /** 최근 8초(`ONLINE_TIMEOUT_S`) 이내 프레임 수신 여부 */
  online: boolean
  /** 마지막 프레임 수신 epoch(초). 미수신 시 null */
  last_seen: number | null
  values: DataPointValue[]
  /** 이 기기에서 경보가 발생한 점 개수 */
  alarms: number
}

/** 활성 데이터 관계. backend: active_relations[] */
export interface Relation {
  id: number
  source_point_id: number
  target_point_id: number
  description: string
  /** HEX 색상 문자열 (예: "#22d3ee") */
  color: string
  source_device_id: number | null
  target_device_id: number | null
}

/**
 * 패킷 1건에 포함된 해석값.
 * backend: packets[].values[] — 이름·값·단위·알람 상태만 담는다.
 */
export interface PacketValue {
  /** 데이터 포인트 이름 (예: "토출 압력") */
  name: string
  /** 실측값 (표시 단위) */
  value: number
  /** 단위 (예: "bar"). 미지정 시 빈 문자열 */
  unit: string
  /** 알람 상태. "high" | "low" | null */
  alarm: AlarmState
}

/** 원시 패킷 1건. backend: packets[] */
export interface Packet {
  /** epoch(초) */
  ts: number
  /** 기기 이름 */
  device: string
  /** RS-485 슬레이브 주소 (= 국번) */
  slave: number
  /** 스페이스 구분 대문자 HEX */
  hex: string
  /** 파싱 요약 (예: "토출 압력=12.3bar, 베어링 온도=68.1°C") */
  summary: string
  /** 전체 해석값 목록 — 콘솔 '해석' 열이 이 값을 렌더링한다 */
  values?: PacketValue[]
}

/** WebSocket 스냅샷 메시지. backend: build_snapshot() */
export interface WsSnapshot {
  type: 'snapshot'
  /** epoch(초) */
  ts: number
  devices: Device[]
  active_relations: Relation[]
  /** 최신순 (deque appendleft → 앞쪽이 최신) */
  packets: Packet[]
  total_packets: number
  simulator: boolean
  uptime_s: number
  /** 태그 현재값 (SCADA 태그) */
  tags?: TagLive[]
}

// ---------- 태그 (SCADA) ----------

export type TagAlarm = 'normal' | 'warning' | 'alarm'
/**
 * 태그 값 품질.
 * - `stale`: 마지막 값은 있으나 소스 기기가 침묵 중 (온라인 타임아웃 초과).
 *   파생(수식) 태그는 입력 중 하나라도 stale 이면 stale 이 된다.
 */
export type TagQuality = 'good' | 'unbound' | 'bad' | 'stale'
export type TagKind = 'analog' | 'digital' | 'string'
export type TagSource = 'point' | 'manual' | 'expression'

/** WS 스냅샷에 실리는 태그 현재값 (경량) */
export interface TagLive {
  id: number
  name: string
  group_id: number | null
  kind: TagKind
  unit: string
  color: string
  enabled: boolean
  source: TagSource
  bound: boolean
  value: number | null
  quality: TagQuality
  alarm: TagAlarm
  ts?: string | null
}

/** GET /api/tags → 태그 전체 정보 (임계값·바인딩 포함) */
export interface TagRecord extends TagLive {
  description: string
  group_name: string | null
  device_id: number | null
  device_name: string | null
  point_id: number | null
  device_slave: number | null
  point_name: string | null
  precision: number | null
  warn_low: number | null
  warn_high: number | null
  alarm_low: number | null
  alarm_high: number | null
  deadband: number
  value_ts?: string | null
  expression?: string | null
  expression_error?: string | null
}

export interface TagGroup {
  id: number
  name: string
  description: string
  color: string
  sort_order: number
  tag_count: number
}

/** GET /api/tags/{id}/stats */
export interface TagStats {
  tag_id: number
  window: number
  count: number
  min: number | null
  max: number | null
  avg: number | null
  last: number | null
  alarm: TagAlarm
}

/** GET /api/tags/{id}/history */
export interface TagHistoryPoint {
  ts: string
  value: number
  quality: string
}

// ---------- REST 응답 모델 ----------

/** backend: GET /api/devices → devices[] (캐시 row, 실시간 필드 없음) */
export interface DeviceRecord {
  id: number
  slave_address: number
  name: string
  description: string
  pos_x: number
  pos_y: number
  pos_z: number
  mesh_id: string
}

/** backend: GET /api/datapoints → data_points[] */
export interface DataPointRecord {
  id: number
  device_id: number
  name: string
  byte_index: number
  byte_length: number
  data_type: string
  scale: number
  unit: string
  alarm_min: number | null
  alarm_max: number | null
}

/** backend: GET /api/relations → relations[] */
export interface RelationRecord {
  id: number
  source_point_id: number
  target_point_id: number
  condition_op: string
  threshold: number
  description: string
  color: string
}

/** backend: GET /api/logs → logs[] */
export interface LogRecord {
  id: number
  ts: string
  device_id: number | null
  device_name: string | null
  raw_hex: string
  /** 파싱된 측정값 목록 — 백엔드가 각 항목에 `device` 를 덧붙여 내려준다. */
  parsed: (DataPointValue & { device?: string })[]
}

/** backend: GET /api/serial/config */
export interface SerialConfig {
  id: number
  port: string
  baudrate: number
  data_bits: number
  parity: string
  stop_bits: number
  frame_timeout_ms: number
  /** 1 = 시뮬레이터 활성 */
  simulator: number
  updated_at: string
}

/**
 * 데이터셋 프로파일 요약. backend: GET /api/datasets → DatasetSummary[]
 *
 * `devices` / `points` / `relations` 는 프로파일이 **심어질** 건수다
 * (현재 DB 건수가 아니라 프로파일 정의 기준).
 */
export interface DatasetSummary {
  /** 프로파일 id (예: "factory" / "water" / "building" / "blank") */
  id: string
  /** 표시 이름 (예: "공장 설비") */
  name: string
  /** 한 줄 설명 */
  description: string
  /** 기기 수 */
  devices: number
  /** 데이터 포인트 수 */
  points: number
  /** 데이터 관계 수 */
  relations: number
  /** 현재 활성 프로파일 여부 */
  current: boolean
}

/** backend: GET /api/stats */
export interface Stats {
  total_packets: number
  devices_online: number
  devices_total: number
  relations_active: number
  simulator: boolean
  alarms: number
  telemetry_logs: number
  /** 마지막 패킷 수신 시각 (SQLite datetime 문자열) */
  last_packet_ts: string | null
}

/** 지원 데이터 타입 (backend decode_value 기준 + UI 확장) */
export const DATA_TYPES = [
  'INT16',
  'UINT16',
  'UINT32',
  'INT32',
  'FLOAT32',
  'BIT',
  'UINT8',
] as const

export type DataType = (typeof DATA_TYPES)[number]

/**
 * 데이터 타입별 자연 바이트 길이 — backend `engine.DATA_TYPE_BYTES` 미러.
 *
 * 백엔드는 `byte_length` 가 이 값과 다르면 400 으로 거절한다.
 * 프런트도 같은 규칙으로 1차 검증해 서버 왕복 전에 사용자에게 알려준다.
 */
export const DATA_TYPE_BYTES: Record<string, number> = {
  INT8: 1,
  UINT8: 1,
  BIT: 1,
  INT16: 2,
  UINT16: 2,
  INT32: 4,
  UINT32: 4,
  FLOAT32: 4,
}

/** 관계 조건 연산자 (backend compare() 지원 목록) */
export const CONDITION_OPS = ['>', '<', '>=', '<=', '==', '!='] as const

export type ConditionOp = (typeof CONDITION_OPS)[number]

// ---------- 알람 액션 (T3) ----------

export type AlarmTrigger = 'alarm' | 'warning' | 'recovered' | 'any'
export type AlarmActionType = 'webhook' | 'set_tag'

/** GET /api/alarm-rules → alarm_rules 행 (+ tag_name) */
export interface AlarmRule {
  id: number
  name: string
  description: string
  enabled: boolean
  tag_id: number
  tag_name: string | null
  trigger: AlarmTrigger
  action_type: AlarmActionType
  action_target: string
  action_payload: string | null
  cooldown_s: number
  last_fired_at: string | null
  last_result: string | null
  created_at: string
  updated_at: string
}

export interface AlarmRulePayload {
  name: string
  description?: string
  enabled?: boolean
  tag_id: number
  trigger: AlarmTrigger
  action_type: AlarmActionType
  action_target: string
  action_payload?: string | null
  cooldown_s?: number
}

/** GET /api/alarm-events */
export interface AlarmEvent {
  id: number
  ts: string
  tag_id: number | null
  tag_name: string
  from_alarm: string
  to_alarm: string
  value: number | null
}

/** GET /api/alarm-actions */
export interface AlarmAction {
  id: number
  ts: string
  rule_id: number | null
  rule_name: string
  tag_id: number | null
  tag_name: string
  action_type: string
  target: string
  result: string
  test: boolean
}
