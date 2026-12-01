/**
 * 선언형 바인딩 — "어느 3D 노드가 어느 포인트 값으로 어떻게 움직이는가" 를 표로 적는다.
 *
 *   const bindings = bind(ctx, model, [
 *     { target: 'fan_rotor',  point: [2, '팬 RPM'],   effect: { type: 'spin', axis: 'z', gain: 0.02 } },
 *     { target: 'tank_level', point: [5, '수위'],     effect: { type: 'level', input: [0, 100] } },
 *     { target: 'pump_body',  point: [1, '베어링 온도'], effect: { type: 'color', stops: GRADIENTS.temperature(40, 90) } },
 *     { target: 'pump_body',  point: [1, '베어링 온도'], effect: { type: 'alarm' } },
 *   ])
 *   stage.onFrame((dt, t) => bindings.update(dt, t))
 *
 * 공통 규칙 (모든 효과)
 *   - 값은 smooth(초) 시간상수로 부드럽게 따라간다 (기본 0.25s).
 *   - 값을 믿을 수 없으면(기기 오프라인·WS 끊김 = stale) 움직임은 멈추고 색은 회색이 된다.
 *   - 노드 이름·포인트 이름이 틀리면 problems() 에 모이고 콘솔에 한 번 경고한다.
 */
import * as THREE from 'three'
import type { PointKey, PointSample, TwinContext } from '../types'
import { gradient, TWIN_COLORS } from './status'
import { Smoothed, Spinner, mapRange } from './smooth'

export type Axis = 'x' | 'y' | 'z'
export type Range = readonly [number, number]

export type BindingEffect =
  /** 연속 회전 — 회전 속도(rad/s) = 값 × gain (팬·모터·펌프 축) */
  | { type: 'spin'; axis?: Axis; gain: number; max?: number }
  /** 각도 — 값 input 범위를 angle(rad) 범위로 (계기 바늘·밸브·댐퍼) */
  | { type: 'rotate'; axis?: Axis; input: Range; angle: Range }
  /** 이동 — 값 input 범위를 시작 위치 기준 offset(m) 범위로 (실린더·리프트·서보축) */
  | { type: 'slide'; axis?: Axis; input: Range; offset: Range }
  /** 높이(스케일) — 값 input 범위를 0~1 배로 (탱크 수위·막대 그래프). 노드 원점이 바닥에 있어야 한다 */
  | { type: 'level'; axis?: Axis; input: Range; min?: number }
  /** 색 — 값 → 색 그라데이션 (온도·부하). emissive 를 주면 그만큼 자체 발광 */
  | { type: 'color'; stops: readonly (readonly [number, string])[]; emissive?: number }
  /** 램프 — 조건이 참이면 color 로 발광 (기본 조건: 값 ≠ 0) */
  | { type: 'lamp'; color: string; when?: (v: number) => boolean; intensity?: number }
  /** 보이기 — 조건이 참일 때만 보인다 (기본 조건: 값 ≠ 0) */
  | { type: 'visible'; when?: (v: number) => boolean }
  /** 알람 — 포인트가 알람 상한/하한을 넘으면 빨갛게 맥동 */
  | { type: 'alarm'; color?: string }
  /** 직접 구현 — 위 효과로 안 되는 움직임 */
  | { type: 'custom'; apply: (target: THREE.Object3D, s: BindingState) => void }

export interface Binding {
  /** 3D 노드 이름(모델 안의 Object3D.name) 또는 객체 */
  target: string | THREE.Object3D
  /** 값 원본 — [국번, 포인트 이름] */
  point: PointKey
  effect: BindingEffect
  /** 값 따라가기 시간상수 (초). 기본 0.25, 0 = 즉시 */
  smooth?: number
  /** stale 일 때 값: 'hold' 마지막 값 유지(기본) | 'zero' 0 으로. spin 은 항상 멈춘다 */
  onStale?: 'hold' | 'zero'
}

export interface BindingState {
  sample: PointSample
  /** 다듬어진 값 */
  value: number
  stale: boolean
  dt: number
  time: number
}

export interface BindingSet {
  /** 매 프레임 호출 */
  update(dt: number, time: number): void
  /** 틀린 노드·포인트 목록 (빈 배열 = 정상) */
  problems(): string[]
  dispose(): void
}

type ColorMat = THREE.Material & { color?: THREE.Color; emissive?: THREE.Color; emissiveIntensity?: number }

interface Live {
  b: Binding
  obj: THREE.Object3D | null
  base: { pos: THREE.Vector3; rot: THREE.Euler; scale: THREE.Vector3 }
  smooth: Smoothed
  spinner: Spinner | null
  mats: ColorMat[]
  primed: boolean
}

const OFFLINE = new THREE.Color(TWIN_COLORS.offline)
const tmp = new THREE.Color()

export function bind(ctx: TwinContext, root: THREE.Object3D, bindings: readonly Binding[]): BindingSet {
  const problems: string[] = []
  const owned = new Map<THREE.Object3D, ColorMat[]>()
  const clones: THREE.Material[] = []

  /** 바인딩 대상 재질을 복제해 소유 — GLB 재질은 여러 메시가 공유하므로 그대로 바꾸면 엉뚱한 부품까지 물든다 */
  const ownMaterials = (obj: THREE.Object3D): ColorMat[] => {
    const hit = owned.get(obj)
    if (hit) return hit
    const out: ColorMat[] = []
    obj.traverse((o) => {
      const mesh = o as THREE.Mesh
      if (!mesh.isMesh) return
      const list = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
      const copy = list.map((m) => {
        const c = m.clone()
        clones.push(c)
        return c
      })
      mesh.material = Array.isArray(mesh.material) ? copy : copy[0]
      for (const c of copy) if ((c as ColorMat).color) out.push(c as ColorMat)
    })
    owned.set(obj, out)
    return out
  }

  const live: Live[] = bindings.map((b) => {
    const obj = typeof b.target === 'string' ? root.getObjectByName(b.target) ?? null : b.target
    if (!obj) problems.push(`3D 노드 "${String(b.target)}" 없음`)
    const needsMat = b.effect.type === 'color' || b.effect.type === 'lamp' || b.effect.type === 'alarm'
    return {
      b,
      obj,
      base: obj
        ? { pos: obj.position.clone(), rot: obj.rotation.clone(), scale: obj.scale.clone() }
        : { pos: new THREE.Vector3(), rot: new THREE.Euler(), scale: new THREE.Vector3(1, 1, 1) },
      smooth: new Smoothed(0, b.smooth ?? 0.25),
      spinner: b.effect.type === 'spin' ? new Spinner(Math.max(0.2, b.smooth ?? 0.6)) : null,
      mats: obj && needsMat ? ownMaterials(obj) : [],
      primed: false,
    }
  })
  if (problems.length) {
    console.warn(`[twin:${ctx.module.id}] 바인딩 문제\n  ${problems.join('\n  ')}`)
    ctx.reportIssues('bindings', problems)
  }

  // 포인트 이름 점검은 기기 목록이 들어온 뒤 한 번
  let pointsChecked = false
  const checkPoints = () => {
    if (pointsChecked || ctx.data().devices.length === 0) return
    pointsChecked = true
    const bad = ctx.validate(bindings.map((b) => b.point))
    if (bad.length) {
      problems.push(...bad)
      console.warn(`[twin:${ctx.module.id}] 포인트 문제\n  ${bad.join('\n  ')}`)
      ctx.reportIssues('bindings', problems)
    }
  }

  const update = (dt: number, time: number) => {
    checkPoints()
    for (const l of live) {
      const { b, obj } = l
      if (!obj) continue
      const sample = ctx.sample(b.point)
      const stale = sample.stale || sample.value == null
      if (!stale) {
        if (!l.primed) {
          l.smooth.snap(sample.value as number)
          l.primed = true
        } else l.smooth.set(sample.value as number)
      } else if (b.onStale === 'zero') l.smooth.set(0)
      const v = l.smooth.step(dt)
      const e = b.effect
      const axis = ('axis' in e && e.axis) || 'y'
      switch (e.type) {
        case 'spin': {
          const speed = stale ? 0 : Math.min(e.max ?? Infinity, v * e.gain)
          obj.rotation[axis] = l.base.rot[axis] + l.spinner!.step(dt, speed)
          break
        }
        case 'rotate':
          obj.rotation[axis] = l.base.rot[axis] + mapRange(v, e.input[0], e.input[1], e.angle[0], e.angle[1])
          break
        case 'slide':
          obj.position[axis] = l.base.pos[axis] + mapRange(v, e.input[0], e.input[1], e.offset[0], e.offset[1])
          break
        case 'level':
          obj.scale[axis] = l.base.scale[axis] * mapRange(v, e.input[0], e.input[1], e.min ?? 0.001, 1)
          break
        case 'color': {
          if (stale) tmp.copy(OFFLINE)
          else tmp.set(gradient(v, e.stops))
          for (const m of l.mats) {
            m.color?.copy(tmp)
            if (m.emissive && e.emissive) m.emissive.copy(tmp).multiplyScalar(stale ? 0 : e.emissive)
          }
          break
        }
        case 'lamp': {
          const on = !stale && (e.when ? e.when(v) : Math.abs(v) > 1e-9)
          for (const m of l.mats) {
            if (m.emissive) m.emissive.set(on ? e.color : '#000000')
            if (m.emissiveIntensity != null) m.emissiveIntensity = on ? (e.intensity ?? 2) : 0
          }
          break
        }
        case 'visible':
          if (!stale) obj.visible = e.when ? e.when(v) : Math.abs(v) > 1e-9
          break
        case 'alarm': {
          const k = !stale && sample.alarm ? 0.55 + 0.45 * Math.sin(time * 6) : 0
          for (const m of l.mats) {
            if (!m.emissive) continue
            if (k > 0) {
              m.emissive.set(e.color ?? TWIN_COLORS.critical)
              if (m.emissiveIntensity != null) m.emissiveIntensity = k * 1.4
            } else if (m.userData.alarmLit) {
              m.emissive.set('#000000')
            }
            m.userData.alarmLit = k > 0
          }
          break
        }
        case 'custom':
          e.apply(obj, { sample, value: v, stale, dt, time })
          break
      }
    }
  }

  return {
    update,
    problems: () => [...problems],
    dispose() {
      for (const m of clones) m.dispose()
      owned.clear()
      ctx.reportIssues('bindings', [])
    },
  }
}
