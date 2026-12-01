/**
 * FieldMon 트윈 모듈 규격 (Twin Module Contract) v1
 *
 * "Digital Twin" 탭에 들어가는 3D 애니메이션은 모두 이 규격을 따르는 **트윈 모듈** 이다.
 *
 *   registry.ts 에 등록 (TwinRegistration)  →  사용자가 탭을 열면 load() 로 지연 로드
 *   → module.mount(ctx) 가 ctx.host(div) 안에 3D 를 그린다  →  탭을 떠나면 handle.dispose()
 *
 * 모듈은 React·zustand 를 몰라도 된다. fieldmon 데이터·선택·명령은 모두 TwinContext 로만 주고받는다.
 * (규격 문서: docs/content/18-twin-contract.md)
 */
import type { AlarmState, Device, DriverStatus, Relation, TagLive } from '../types'

export const TWIN_CONTRACT_VERSION = 1

// ───────────────────────── 데이터 ─────────────────────────

/** 트윈이 보는 fieldmon 실시간 데이터 — WS 스냅샷(기본 300ms) 한 건 */
export interface TwinData {
  /** 서버가 스냅샷을 만든 시각 (epoch 초). 아직 스냅샷이 없으면 0 */
  ts: number
  /** 브라우저가 마지막 스냅샷을 받은 시각 (Date.now() ms). 없으면 null */
  receivedAt: number | null
  devices: Device[]
  /** 지금 조건이 성립한 관계 */
  relations: Relation[]
  /** 태그 현재값 */
  tags: TagLive[]
  /** I/O 드라이버 상태 (폴링 프로토콜·연결·주기) */
  driver: DriverStatus | null
  /** 내장 시뮬레이터 가동 여부 */
  simulator: boolean
}

/**
 * 포인트 참조 — **기기 국번(slave) + 포인트 이름**. 바인딩의 표준 키.
 * DB id(point_id·device id) 는 데이터셋을 다시 심으면 바뀌므로 바인딩에 쓰지 않는다.
 */
export interface PointRef {
  slave: number
  point: string
}
export type PointKey = PointRef | readonly [slave: number, point: string]

/** ctx.sample() 결과 — 포인트 하나의 현재 상태 */
export interface PointSample {
  /** 표시 단위 값 (scale 적용). 기기·포인트가 없거나 아직 값이 없으면 null */
  value: number | null
  unit: string
  alarm: AlarmState
  /** 기기가 데이터셋에 있고 포인트 이름이 맞는가 (바인딩 오타 검출용) */
  found: boolean
  /** 기기 온라인 (최근 8초 안에 수신) */
  online: boolean
  /** 믿을 수 없는 값 — 기기 오프라인 또는 WS 스냅샷이 끊김. 트윈은 회색·정지로 보여야 한다 */
  stale: boolean
  deviceId: number | null
}

// ───────────────────────── 화면 (헤더 칩·버튼) ─────────────────────────

export type TwinTone = 'cyan' | 'green' | 'amber' | 'red' | 'violet' | 'slate'

/** 헤더 상태 칩 — 예: { id: 'server', label: '트윈 서버', value: '연결', tone: 'green' } */
export interface TwinChip {
  id: string
  label: string
  value: string
  tone?: TwinTone
  title?: string
}

/** 헤더 버튼 — 예: SCADA 명령. confirm 을 주면 실행 전에 확인 창을 띄운다 */
export interface TwinAction {
  id: string
  label: string
  title?: string
  tone?: 'default' | 'danger'
  disabled?: boolean
  /** 실행 전 확인 문구 (설비를 움직이는 명령은 반드시 지정) */
  confirm?: string
  run: () => void | Promise<void>
}

// ───────────────────────── 명령 ─────────────────────────

export interface TwinWriteResult {
  ok: boolean
  raw_hex?: string
}

// ───────────────────────── 컨텍스트 (fieldmon → 모듈) ─────────────────────────

export interface TwinContext {
  /** 모듈이 그릴 영역. 크기는 바뀔 수 있다 (ResizeObserver 로 따라갈 것) */
  readonly host: HTMLElement
  readonly module: { readonly id: string; readonly title: string }
  /** 모듈이 해제될 때 abort 된다 — fetch·WebSocket·타이머 정리에 쓴다 */
  readonly signal: AbortSignal

  // 데이터
  /** 지금 데이터 (언제 불러도 된다 — 애니메이션 프레임에서 읽어도 비용이 작다) */
  data(): TwinData
  /** 스냅샷이 올 때마다 호출. 반환값을 부르면 구독 해제 (dispose 때 자동 해제됨) */
  onData(fn: (data: TwinData) => void): () => void
  /** 포인트 현재값 */
  sample(ref: PointKey): PointSample
  /** 국번으로 기기 찾기 */
  device(slave: number): Device | undefined
  /** 이름으로 태그 찾기 */
  tag(name: string): TagLive | undefined
  /** 바인딩 점검 — 데이터셋에 없는 기기·포인트 목록 (빈 배열이면 정상) */
  validate(refs: readonly PointKey[]): string[]

  // 선택 (라이브 모니터·기기 매퍼와 공유)
  selectedDeviceId(): number | null
  /** 3D 에서 기기를 눌렀을 때 호출. 같은 id 를 다시 주면 선택 해제 */
  selectDevice(id: number | null): void

  // 화면
  setChips(chips: TwinChip[]): void
  setActions(actions: TwinAction[]): void
  /**
   * 설정 문제(노드·포인트 이름 오타 등)를 머리의 빨간 "점검" 칩으로 보인다.
   * 같은 source 로 다시 부르면 교체, 빈 배열이면 지운다. bind() 는 자동으로 'bindings' 로 보고한다.
   */
  reportIssues(source: string, issues: string[]): void
  toast(message: string, tone?: 'success' | 'error' | 'info'): void

  // 명령 (선택 기능 — 백엔드에 POST /api/io/write 가 있어야 한다)
  /** Modbus 레지스터 쓰기 (FC06 / FC16). 지원하지 않는 백엔드면 오류를 던진다 */
  write(slave: number, address: number, value: number | number[]): Promise<TwinWriteResult>

  /** 개발용 로그 (모듈 id 접두어) */
  log(...args: unknown[]): void
}

// ───────────────────────── 모듈 (모듈 → fieldmon) ─────────────────────────

export interface TwinHandle {
  /** 렌더 루프·리스너·WebGL 자원을 모두 정리 (필수) */
  dispose(): void
  /** 다른 화면이나 3D 클릭으로 선택 기기가 바뀌면 호출된다 — 강조·카메라 이동 */
  focusDevice?(deviceId: number | null): void
  /** 헤더 "시점" 버튼 */
  resetView?(): void
}

export type TwinKind =
  /** 패턴 A — fieldmon 텔레메트리만으로 움직인다 (브라우저 안에서 완결) */
  | 'telemetry'
  /** 패턴 B — 별도 트윈 서버(시뮬레이션·실제 PLC 섀도)의 상태를 받아 그린다 */
  | 'server'

export interface TwinModule {
  id: string
  title: string
  /** 모듈 자체 버전 (semver) */
  version: string
  kind: TwinKind
  /** 이 모듈이 따르는 규격 버전 (TWIN_CONTRACT_VERSION) */
  contract: number
  description?: string
  mount(ctx: TwinContext): TwinHandle | Promise<TwinHandle>
}

// ───────────────────────── 등록 ─────────────────────────

export interface TwinRegistration {
  /** 모듈 id 와 같게 (영문 소문자·숫자·하이픈) */
  id: string
  /** 보기 전환 버튼에 나오는 이름 */
  title: string
  description?: string
  /** 이 트윈을 쓸 데이터셋 프로파일 id (GET /api/datasets 의 current) */
  datasets?: string[]
  /** 데이터셋 id 로 알 수 없을 때(직접 만든 DB) 기기 구성으로 판단 */
  matchDevices?: (devices: Device[]) => boolean
  /** 예제 — 자동으로 열리지 않고 보기 전환 버튼에만 나온다 */
  example?: boolean
  /** 여러 모듈이 맞을 때 기본으로 열 순서 (큰 값 우선) */
  priority?: number
  /** 지연 로드 — 반드시 동적 import (three.js·모델이 다른 탭 번들에 섞이지 않게) */
  load: () => Promise<{ default: TwinModule }>
}
