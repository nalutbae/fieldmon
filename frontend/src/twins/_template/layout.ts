/**
 * 배치표 · 바인딩표 — 데이터만 둔다. (예제: ../examples/factory-line/layout.ts)
 *
 * 포인트 이름은 fieldmon Devices 화면(또는 GET /api/datapoints)의 이름과 글자 하나까지 같아야 한다.
 * 틀리면 트윈 머리에 빨간 "점검" 칩이 뜨고(마우스를 올리면 목록) 콘솔에도 나온다.
 */
import * as THREE from 'three'
import type { Binding } from '../runtime'

export interface MachineSpec {
  /** fieldmon 기기 국번 */
  slave: number
  /** 모델 — 움직일 부품에는 `<키>.<부품>` 이름을 붙인다 */
  build: () => THREE.Object3D
  /** 월드 위치 [x, z] (m) */
  at: [number, number]
  labelY: number
}

/** TODO: 실제 설비 모델로 교체 (GLB 면 build 대신 loadModel 결과의 노드를 쓴다) */
function placeholderMachine(key: string): THREE.Group {
  const g = new THREE.Group()
  const body = new THREE.Mesh(new THREE.BoxGeometry(1.6, 1.2, 1.2), new THREE.MeshStandardMaterial({ color: '#94a3b8' }))
  body.position.y = 0.6
  body.name = `${key}.body`
  const rotor = new THREE.Group()
  rotor.name = `${key}.rotor`
  rotor.position.set(0, 1.3, 0)
  rotor.add(new THREE.Mesh(new THREE.BoxGeometry(1.2, 0.05, 0.2), new THREE.MeshStandardMaterial({ color: '#e2e8f0' })))
  g.add(body, rotor)
  return g
}

export const MACHINES: MachineSpec[] = [
  // TODO: { slave: 국번, build: () => ..., at: [x, z], labelY: 높이 }
  { slave: 1, build: () => placeholderMachine('m1'), at: [-2, 0], labelY: 1.8 },
  { slave: 2, build: () => placeholderMachine('m2'), at: [2, 0], labelY: 1.8 },
]

export const BINDINGS: Binding[] = [
  // TODO: { target: '노드 이름', point: [국번, '포인트 이름'], effect: { type: ..., ... } }
  { target: 'm1.rotor', point: [1, '속도'], effect: { type: 'spin', axis: 'y', gain: 0.01 } },
  { target: 'm1.body', point: [1, '온도'], effect: { type: 'alarm' } },
  { target: 'm2.body', point: [2, '부하'], effect: { type: 'color', stops: [[0, '#34d399'], [80, '#f59e0b'], [100, '#ef4444']] } },
]
