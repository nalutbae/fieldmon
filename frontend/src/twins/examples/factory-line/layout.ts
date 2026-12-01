/**
 * 공장 라인 예제 — 배치표 · 바인딩표 (데이터만 있는 파일).
 *
 * 트윈을 고칠 때 가장 자주 손대는 곳이다. 코드(index.ts)는 이 표를 읽어 장면을 만들고 움직일 뿐이다.
 *   MACHINES : 어느 fieldmon 기기(국번)를 어떤 모델로 어디에 놓는가
 *   FLOWS    : 배관 흐름 표시
 *   BINDINGS : 어느 노드가 어느 포인트 값으로 어떻게 움직이는가
 *
 * 포인트는 [국번, 포인트 이름] 으로 적는다 — factory 데이터셋 기준 (Devices 화면의 이름과 똑같이).
 */
import type * as THREE from 'three'
import { GRADIENTS, type Binding } from '../../runtime'
import * as M from './machines'

export interface MachineSpec {
  /** fieldmon 기기 국번 (slave_address) */
  slave: number
  /** 모델 생성 함수 — 노드 이름 접두어가 바인딩표와 맞아야 한다 */
  build: () => THREE.Group
  /** 월드 위치 [x, z] (m) — 트윈 배치는 모듈이 소유한다 (fieldmon 의 기기 3D 좌표는 기기 배치 뷰용) */
  at: [number, number]
  rotY?: number
  /** 라벨에 보여 줄 대표 포인트 */
  primary: string
  /** 라벨 높이 (m) */
  labelY: number
}

export const CONVEYOR = { slave: 4, length: 11, at: [-2, 0.5] as [number, number], beltY: 0.965, slots: 8 }

export const MACHINES: MachineSpec[] = [
  { slave: 1, build: M.pump, at: [-9, -5], primary: '토출 압력', labelY: 2.5 },
  { slave: 3, build: M.compressor, at: [-3.5, -5], primary: '토출 압력', labelY: 2.3 },
  { slave: 5, build: M.boiler, at: [2.5, -5], primary: '드럼 온도', labelY: 4.6 },
  { slave: 7, build: M.generator, at: [9, -5], primary: '수전력', labelY: 2.6 },
  { slave: CONVEYOR.slave, build: () => M.conveyor(CONVEYOR.length), at: CONVEYOR.at, primary: '컨베이어 속도', labelY: 1.7 },
  { slave: 8, build: M.packer, at: [6, 0.5], primary: '진공도', labelY: 2.7 },
  { slave: 2, build: M.fan, at: [-9, 5.5], primary: '팬 RPM', labelY: 2.7 },
  { slave: 6, build: M.hvac, at: [-3.5, 5.5], primary: '풍량', labelY: 2.2 },
  { slave: 9, build: M.chiller, at: [2.5, 5.5], primary: '냉수 출구', labelY: 1.9 },
  { slave: 10, build: M.switchboard, at: [9, 5.5], primary: '메인 전류', labelY: 2.6 },
]

/** 배관 — 점들을 지나는 관. point 가 살아 있을 때(stale 아님) 줄무늬가 흐른다 */
export interface FlowSpec {
  name: string
  points: [number, number, number][]
  color: string
  point: [number, string]
  /** 흐름 속도 (m/s) = 기본 + 값 × gain */
  speed: (v: number) => number
}

export const FLOWS: FlowSpec[] = [
  {
    name: 'flow.coolant',
    points: [[0.15, 0.85, 5.9], [-0.4, 2.6, 5.9], [-1.2, 3.2, 3.4], [-6.6, 3.2, -2.4], [-8.1, 2.8, -4.4], [-8.15, 1.4, -5.0]],
    color: '#38bdf8',
    point: [9, '냉수 출구'],
    speed: () => 1.2,
  },
  {
    name: 'flow.air',
    points: [[-2.6, 1.3, -4.6], [-2.0, 3.0, -3.4], [4.4, 3.0, -0.6], [5.4, 2.4, 0.3]],
    color: '#e2e8f0',
    point: [3, '토출 압력'],
    speed: (bar) => 0.3 + bar * 0.12,
  },
]

const STALE_SPEED = 0
/** 배관 줄무늬 흐름 — custom 효과 예시 (텍스처 offset 을 직접 움직인다) */
const flowEffect = (f: FlowSpec): Binding => ({
  target: f.name,
  point: f.point,
  effect: {
    type: 'custom',
    apply: (o, s) => {
      const map = ((o as THREE.Mesh).material as THREE.MeshStandardMaterial).map
      if (map) map.offset.x -= (s.dt * (s.stale ? STALE_SPEED : f.speed(s.value))) / 0.6
    },
  },
})

/** 포장기 프레스 — 온라인이면 2초 주기로 왕복, 진공이 깊을수록 깊게 누른다 */
const pressEffect: Binding = {
  target: 'packer.head',
  point: [8, '진공도'],
  effect: {
    type: 'custom',
    apply: (o, s) => {
      const baseY = (o.userData.baseY ??= o.position.y) as number
      const depth = Math.min(0.55, Math.max(0.2, (-s.value - 50) / 90))
      const k = s.stale ? 0 : Math.max(0, Math.sin(s.time * Math.PI))
      o.position.y = baseY - k * depth
    },
  },
}

/** 팬 하우징 떨림 — 진동(mm/s) 만큼 흔들린다 */
const shakeEffect: Binding = {
  target: 'fan.housing',
  point: [2, '진동'],
  effect: {
    type: 'custom',
    apply: (o, s) => {
      const baseX = (o.userData.baseX ??= o.position.x) as number
      o.position.x = baseX + (s.stale ? 0 : Math.sin(s.time * 47) * s.value * 0.006)
    },
  },
}

const LOAD_A: readonly (readonly [number, string])[] = [[0, '#34d399'], [380, '#f59e0b'], [450, '#ef4444']]
const LOAD_KW: readonly (readonly [number, string])[] = [[0, '#34d399'], [260, '#f59e0b'], [330, '#ef4444']]

export const BINDINGS: Binding[] = [
  // 1 사출성형 펌프 A
  { target: 'pump.coupling', point: [1, '모터 전류'], effect: { type: 'spin', axis: 'x', gain: 0.3 } },
  { target: 'pump.body', point: [1, '베어링 온도'], effect: { type: 'color', stops: GRADIENTS.temperature(40, 90) } },
  { target: 'pump.body', point: [1, '베어링 온도'], effect: { type: 'alarm' } },
  { target: 'pump.needle', point: [1, '토출 압력'], effect: { type: 'rotate', axis: 'z', input: [0, 25], angle: [2.2, -2.2] } },
  // 2 냉각팬
  { target: 'fan.rotor', point: [2, '팬 RPM'], effect: { type: 'spin', axis: 'z', gain: 0.012 } },
  shakeEffect,
  { target: 'fan.housing', point: [2, '진동'], effect: { type: 'alarm' } },
  // 3 공기 컴프레서
  { target: 'comp.tank', point: [3, '토출 온도'], effect: { type: 'color', stops: GRADIENTS.temperature(40, 120) } },
  { target: 'comp.tank', point: [3, '토출 압력'], effect: { type: 'alarm' } },
  { target: 'comp.needle', point: [3, '토출 압력'], effect: { type: 'rotate', axis: 'z', input: [0, 12], angle: [2.2, -2.2] } },
  // 4 컨베이어 — 벨트·상자는 index.ts (개수가 바뀌는 물체는 모듈 코드로)
  // 5 보일러
  { target: 'boiler.water', point: [5, '수위'], effect: { type: 'level', input: [0, 100] }, smooth: 0.6 },
  { target: 'boiler.band', point: [5, '드럼 온도'], effect: { type: 'color', stops: GRADIENTS.temperature(120, 200), emissive: 0.35 } },
  { target: 'boiler.band', point: [5, '드럼 온도'], effect: { type: 'alarm' } },
  // 6 공조기
  { target: 'hvac.rotor', point: [6, '풍량'], effect: { type: 'spin', axis: 'y', gain: 0.0025 } },
  { target: 'hvac.band', point: [6, '배기 온도'], effect: { type: 'color', stops: GRADIENTS.temperature(10, 45) } },
  // 7 발전기
  { target: 'gen.power', point: [7, '수전력'], effect: { type: 'level', input: [0, 900] } },
  { target: 'gen.lampOk', point: [7, '주파수'], effect: { type: 'lamp', color: '#22c55e', when: (hz) => hz >= 59.5 && hz <= 60.5 }, smooth: 0 },
  { target: 'gen.lampBad', point: [7, '주파수'], effect: { type: 'lamp', color: '#ef4444', when: (hz) => hz < 59.5 || hz > 60.5 }, smooth: 0 },
  // 8 진공 포장기
  pressEffect,
  { target: 'packer.needle', point: [8, '진공도'], effect: { type: 'rotate', axis: 'z', input: [0, -100], angle: [2.2, -2.2] } },
  // 9 칠러
  { target: 'chiller.pipeIn', point: [9, '냉수 입구'], effect: { type: 'color', stops: [[10, '#38bdf8'], [18, '#a3e635'], [26, '#f59e0b']] } },
  { target: 'chiller.pipeOut', point: [9, '냉수 출구'], effect: { type: 'color', stops: [[4, '#2563eb'], [8, '#38bdf8'], [12, '#f59e0b']] } },
  { target: 'chiller.rotor', point: [9, '냉수 입구'], effect: { type: 'spin', axis: 'y', gain: 0.4 } },
  // 10 배전반
  { target: 'mdb.current', point: [10, '메인 전류'], effect: { type: 'level', input: [0, 550] } },
  { target: 'mdb.current', point: [10, '메인 전류'], effect: { type: 'color', stops: LOAD_A, emissive: 0.35 } },
  { target: 'mdb.power', point: [10, '유효 전력'], effect: { type: 'level', input: [0, 350] } },
  { target: 'mdb.power', point: [10, '유효 전력'], effect: { type: 'color', stops: LOAD_KW, emissive: 0.35 } },
  { target: 'mdb.lamp', point: [10, '메인 전류'], effect: { type: 'lamp', color: '#ef4444', when: (a) => a > 450 }, smooth: 0 },
  // 배관 흐름
  ...FLOWS.map(flowEffect),
]
