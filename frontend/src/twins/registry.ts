/**
 * 트윈 등록부 — "Digital Twin" 탭에 들어갈 트윈 모듈 목록.
 *
 * 새 트윈을 만들면 여기에 한 줄 추가한다. load() 는 반드시 동적 import 로 —
 * three.js·모델 파일이 첫 화면 번들에 섞이지 않고, 탭을 열 때만 내려받는다.
 *
 * 선택 규칙 (TwinRouter)
 *   1. 주소에 ?twin=<id> 가 있으면 그 모듈 (데모·테스트용)
 *   2. 사용자가 마지막으로 고른 보기 (데이터셋별로 기억)
 *   3. 현재 데이터셋과 맞는 모듈 중 example 이 아닌 것 (priority 큰 순)
 *   4. 없으면 기본 "기기 배치 뷰"
 *   맞는 모듈이 하나라도 있으면 탭 위에 보기 전환 막대가 나온다.
 */
import type { Device } from '../types'
import type { TwinRegistration } from './types'

export const TWIN_REGISTRY: TwinRegistration[] = [
  // ── 예제: factory 데이터셋 + 내장 시뮬레이터만으로 동작 (설명서 16장 Quick Start) ──
  {
    id: 'hello-twin',
    title: 'Hello Twin',
    description: 'Quick Start 예제 — 기기마다 상자 하나, 냉각팬 회전, 클릭 선택',
    datasets: ['factory'],
    example: true,
    load: () => import('./examples/hello-twin'),
  },
  {
    id: 'factory-line',
    title: '공장 라인',
    description: '참조 예제 — 절차적 3D 설비 10대, 선언형 바인딩, 관계 흐름선, 오프라인 처리',
    datasets: ['factory'],
    example: true,
    load: () => import('./examples/factory-line'),
  },

  // ── 프로젝트 트윈은 아래에 추가 ──
  // {
  //   id: 'my-plant',
  //   title: '우리 공장',
  //   datasets: ['my-plant'],
  //   load: () => import('./my-plant'),
  // },
]

/** 현재 데이터셋·기기 구성에 맞는 모듈 (priority 큰 순) */
export function matchTwins(datasetId: string | null, devices: Device[]): TwinRegistration[] {
  return TWIN_REGISTRY.filter(
    (r) => (datasetId != null && !!r.datasets?.includes(datasetId)) || (devices.length > 0 && !!r.matchDevices?.(devices)),
  ).sort((a, b) => (b.priority ?? 0) - (a.priority ?? 0))
}

export function findTwin(id: string | null | undefined): TwinRegistration | undefined {
  return id ? TWIN_REGISTRY.find((r) => r.id === id) : undefined
}
