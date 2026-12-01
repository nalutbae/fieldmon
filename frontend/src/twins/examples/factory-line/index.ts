/**
 * 공장 라인 — 패턴 A(텔레메트리 트윈) 참조 예제. factory 데이터셋 + 내장 시뮬레이터로 동작한다.
 *
 * 보여 주는 것
 *   - 배치표·바인딩표(layout.ts)와 코드(이 파일)의 분리
 *   - 선언형 바인딩: 회전·각도·수위·색·램프·알람 맥동 + custom (배관 흐름·프레스·떨림)
 *   - 개수가 바뀌는 물체(컨베이어 상자)·입자(보일러 증기)는 모듈 코드로
 *   - 기기 상태 링·값 라벨, 활성 관계 흐름선, 오프라인(stale) 처리
 *   - 3D 클릭 ↔ fieldmon 선택 동기화, 헤더 칩·버튼(setChips / setActions)
 */
import * as THREE from 'three'
import type { Device, Relation } from '../../../types'
import type { TwinContext, TwinModule } from '../../types'
import {
  STATE_LABEL,
  TWIN_COLORS,
  Travel,
  bind,
  createStage,
  deviceState,
  escapeHtml,
  type Stage,
  type StageLabel,
} from '../../runtime'
import { BINDINGS, CONVEYOR, FLOWS, MACHINES, type FlowSpec, type MachineSpec } from './layout'
import { carton, stripeTexture } from './machines'

interface MachineNode {
  spec: MachineSpec
  group: THREE.Group
  ring: THREE.Mesh
  fill: THREE.Mesh
  label: StageLabel
  topY: number
}

const factoryLine: TwinModule = {
  id: 'factory-line',
  title: '공장 라인',
  version: '1.0.0',
  kind: 'telemetry',
  contract: 1,
  description: 'factory 데이터셋 참조 트윈',

  mount(ctx) {
    const stage = createStage(ctx.host, { camera: [10.5, 13.5, 17.5], target: [0.3, 0.4, 1.1], grid: { size: 36, divisions: 36 } })
    const plant = new THREE.Group()
    plant.name = 'plant'
    stage.scene.add(plant)
    plant.add(hallMarkings())

    // ── 설비 배치
    const machines = new Map<number, MachineNode>()
    for (const spec of MACHINES) machines.set(spec.slave, placeMachine(stage, plant, spec))
    for (const f of FLOWS) plant.add(flowPipe(f))

    // ── 움직임
    const bindings = bind(ctx, plant, BINDINGS)
    const conveyor = createConveyor(ctx, plant)
    const steam = createSteam(ctx, plant)
    const arcs = createArcs(plant, machines)

    // ── 스냅샷마다: 기기 id 연결, 상태 링·라벨, 관계 흐름선, 헤더 칩
    let lastChips = ''
    const sync = () => {
      const { devices, relations } = ctx.data()
      const bySlave = new Map(devices.map((d) => [d.slave_address, d]))
      for (const node of machines.values()) {
        const d = bySlave.get(node.spec.slave)
        node.group.userData.deviceId = d?.id
        const state = deviceState(d, relations)
        const color = TWIN_COLORS[state]
        ;(node.ring.material as THREE.MeshBasicMaterial).color.set(color)
        ;(node.fill.material as THREE.MeshBasicMaterial).color.set(color)
        node.label.setHtml(labelHtml(ctx, node.spec, d, state, color))
      }
      arcs.sync(relations, devices)
      // 바인딩 오타는 bind() 가 머리의 "점검" 칩으로 자동 보고한다 — 모듈은 자기 칩만 올린다
      const chips = [
        {
          id: 'flows',
          label: '관계 흐름',
          value: String(relations.length),
          tone: relations.length ? ('violet' as const) : ('slate' as const),
          title: '지금 조건이 성립한 관계 (Relations)',
        },
      ]
      const key = JSON.stringify(chips)
      if (key !== lastChips) {
        lastChips = key
        ctx.setChips(chips)
      }
    }
    sync()
    ctx.onData(sync)

    // ── 헤더 버튼 (설비를 움직이지 않는 화면 조작 예시)
    let labelsOn = true
    const setLabelAction = () =>
      ctx.setActions([
        {
          id: 'labels',
          label: labelsOn ? '라벨 끄기' : '라벨 켜기',
          run: () => {
            labelsOn = !labelsOn
            for (const n of machines.values()) n.label.setVisible(labelsOn)
            setLabelAction()
          },
        },
      ])
    setLabelAction()

    // ── 프레임
    let selected: number | null = null
    stage.onFrame((dt, t) => {
      bindings.update(dt, t)
      conveyor.update(dt)
      steam.update(dt, t)
      arcs.update(t)
      for (const n of machines.values()) {
        const isSel = selected != null && n.group.userData.deviceId === selected
        ;(n.ring.material as THREE.MeshBasicMaterial).opacity = isSel ? 0.65 + 0.35 * Math.sin(t * 5) : 0.9
        if (isSel) (n.ring.material as THREE.MeshBasicMaterial).color.set(TWIN_COLORS.selected)
      }
    })

    // ── 선택
    stage.onClick((hit) => ctx.selectDevice(hit?.deviceId ?? null))

    return {
      focusDevice(id) {
        selected = id
        sync() // 링 색을 즉시 되돌리거나 바꾼다
        const node = [...machines.values()].find((n) => id != null && n.group.userData.deviceId === id)
        if (node) stage.flyTo(node.group)
      },
      resetView: () => stage.resetView(),
      dispose() {
        bindings.dispose()
        stage.dispose()
      },
    }
  },
}

export default factoryLine

// ───────────────────────── 배치 ─────────────────────────

function placeMachine(stage: Stage, plant: THREE.Group, spec: MachineSpec): MachineNode {
  const group = spec.build()
  group.position.set(spec.at[0], 0, spec.at[1])
  group.rotation.y = spec.rotY ?? 0
  group.userData.slave = spec.slave
  plant.add(group)

  // 바닥 상태 테두리 — 설비 바닥 크기에 맞춘 둥근 사각형 (상태색은 톤매핑 없이 정확하게)
  const box = new THREE.Box3().setFromObject(group)
  const size = box.getSize(new THREE.Vector3())
  const w = size.x + 0.7
  const d = size.z + 0.7
  const outline = roundedRect(w + 0.24, d + 0.24, 0.47)
  outline.holes.push(roundedRect(w, d, 0.35))
  const ring = new THREE.Mesh(
    new THREE.ShapeGeometry(outline, 8),
    new THREE.MeshBasicMaterial({ color: TWIN_COLORS.offline, transparent: true, opacity: 0.9, toneMapped: false }),
  )
  const fill = new THREE.Mesh(
    new THREE.ShapeGeometry(roundedRect(w, d, 0.35), 8),
    new THREE.MeshBasicMaterial({ color: TWIN_COLORS.offline, transparent: true, opacity: 0.08, depthWrite: false, toneMapped: false }),
  )
  const center = box.getCenter(new THREE.Vector3())
  for (const m of [ring, fill]) {
    m.rotation.x = -Math.PI / 2
    m.position.set(center.x, 0.015, center.z)
    m.userData.slave = spec.slave
    plant.add(m)
  }
  const label = stage.label(group, '', [0, spec.labelY, 0])
  return { spec, group, ring, fill, label, topY: box.max.y }
}

function roundedRect(w: number, d: number, r: number): THREE.Shape {
  const s = new THREE.Shape()
  const x = -w / 2
  const y = -d / 2
  s.moveTo(x + r, y)
  s.lineTo(x + w - r, y)
  s.quadraticCurveTo(x + w, y, x + w, y + r)
  s.lineTo(x + w, y + d - r)
  s.quadraticCurveTo(x + w, y + d, x + w - r, y + d)
  s.lineTo(x + r, y + d)
  s.quadraticCurveTo(x, y + d, x, y + d - r)
  s.lineTo(x, y + r)
  s.quadraticCurveTo(x, y, x + r, y)
  return s
}

function labelHtml(ctx: TwinContext, spec: MachineSpec, d: Device | undefined, state: ReturnType<typeof deviceState>, color: string): string {
  const name = escapeHtml(d?.name ?? `국번 ${spec.slave}`)
  const s = ctx.sample([spec.slave, spec.primary])
  const value = state === 'offline' || s.value == null ? STATE_LABEL.offline : `${fmt(s.value)} ${escapeHtml(s.unit)}`
  return (
    `<span style="color:${color}">●</span> ${name} ` +
    `<span style="font:500 10px ui-monospace,Menlo,monospace;color:${s.alarm ? '#fca5a5' : '#94a3b8'}">${value}</span>`
  )
}

function fmt(v: number): string {
  const a = Math.abs(v)
  return a >= 1000 ? v.toFixed(0) : a >= 100 ? v.toFixed(0) : a >= 10 ? v.toFixed(1) : v.toFixed(2)
}

/** 바닥 통로 표시 */
function hallMarkings(): THREE.Group {
  const g = new THREE.Group()
  const mat = new THREE.MeshBasicMaterial({ color: '#a16207', transparent: true, opacity: 0.55 })
  for (const z of [-2.4, 3.2]) {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(26, 0.1), mat)
    m.rotation.x = -Math.PI / 2
    m.position.set(0, 0.01, z)
    g.add(m)
  }
  g.traverse((o) => (o.userData.pickable = false))
  return g
}

/** 배관 — 줄무늬 텍스처가 흐르는 관 (custom 바인딩이 offset 을 움직인다) */
function flowPipe(f: FlowSpec): THREE.Mesh {
  const curve = new THREE.CatmullRomCurve3(f.points.map((p) => new THREE.Vector3(...p)))
  const len = curve.getLength()
  const map = stripeTexture('#0f172a', f.color, len / 0.6)
  const pipe = new THREE.Mesh(
    new THREE.TubeGeometry(curve, Math.ceil(len * 6), 0.07, 10, false),
    new THREE.MeshStandardMaterial({ map, emissive: f.color, emissiveIntensity: 0.12, roughness: 0.5, metalness: 0.2 }),
  )
  pipe.name = f.name
  pipe.userData.pickable = false
  return pipe
}

// ───────────────────────── 컨베이어 ─────────────────────────

/** 상자 수 = 적재 하중(%) 비례, 이동 속도 = 컨베이어 속도(m/s). 벨트 줄무늬도 같은 거리만큼 */
function createConveyor(ctx: TwinContext, plant: THREE.Group) {
  const belt = plant.getObjectByName('conv.belt') as THREE.Mesh
  const conv = belt.parent as THREE.Group
  const map = (belt.material as THREE.MeshStandardMaterial).map!
  const L = CONVEYOR.length - 0.6
  const items = Array.from({ length: CONVEYOR.slots }, () => {
    const c = carton()
    c.position.y = CONVEYOR.beltY + 0.18
    conv.add(c)
    return c
  })
  const travel = new Travel(0.6)
  return {
    update(dt: number) {
      const speed = ctx.sample([CONVEYOR.slave, '컨베이어 속도'])
      const load = ctx.sample([CONVEYOR.slave, '적재 하중'])
      const d = travel.step(dt, speed.stale ? 0 : (speed.value ?? 0))
      map.offset.x = -d / 0.5
      const n = load.value == null ? 0 : Math.round((load.value / 100) * CONVEYOR.slots)
      items.forEach((c, i) => {
        c.visible = i < n
        c.position.x = -L / 2 + ((((i * L) / CONVEYOR.slots + d) % L) + L) % L
      })
    },
  }
}

// ───────────────────────── 보일러 증기 ─────────────────────────

function createSteam(ctx: TwinContext, plant: THREE.Group) {
  const top = plant.getObjectByName('boiler.stackTop')!
  const origin = top.getWorldPosition(new THREE.Vector3())
  const puffs = Array.from({ length: 10 }, (_, i) => {
    const m = new THREE.Mesh(
      new THREE.SphereGeometry(0.22, 12, 8),
      new THREE.MeshBasicMaterial({ color: '#e2e8f0', transparent: true, opacity: 0, depthWrite: false }),
    )
    m.userData = { phase: i / 10, pickable: false }
    plant.add(m)
    return m
  })
  let k = 0
  return {
    update(dt: number, t: number) {
      const p = ctx.sample([5, '증기 압력'])
      const active = !p.stale && (p.value ?? 0) > 0.78
      k += ((active ? 1 : 0) - k) * Math.min(1, dt * 2)
      for (const m of puffs) {
        const ph = (t * 0.35 + (m.userData.phase as number)) % 1
        m.position.set(origin.x + Math.sin(ph * 7 + m.userData.phase * 9) * 0.25 * ph, origin.y + ph * 2.4, origin.z + ph * 0.6)
        m.scale.setScalar(0.5 + ph * 1.6)
        ;(m.material as THREE.MeshBasicMaterial).opacity = k * 0.45 * (1 - ph)
      }
    },
  }
}

// ───────────────────────── 관계 흐름선 ─────────────────────────

/** 활성 관계(Relations) — 원인 설비 → 결과 설비로 휘어진 선과 이동하는 점 */
function createArcs(plant: THREE.Group, machines: Map<number, MachineNode>) {
  const arcs = new Map<number, { curve: THREE.QuadraticBezierCurve3; line: THREE.Mesh; dot: THREE.Mesh }>()
  const top = (slave: number) => {
    const n = machines.get(slave)
    return n ? new THREE.Vector3(n.spec.at[0], n.topY + 0.3, n.spec.at[1]) : null
  }
  const remove = (id: number) => {
    const a = arcs.get(id)
    if (!a) return
    for (const m of [a.line, a.dot]) {
      m.removeFromParent()
      m.geometry.dispose()
      ;(m.material as THREE.Material).dispose()
    }
    arcs.delete(id)
  }
  return {
    sync(relations: Relation[], devices: Device[]) {
      const slaveOf = new Map(devices.map((d) => [d.id, d.slave_address]))
      const alive = new Set<number>()
      for (const r of relations) {
        const a = r.source_device_id == null ? null : top(slaveOf.get(r.source_device_id) ?? -1)
        const b = r.target_device_id == null ? null : top(slaveOf.get(r.target_device_id) ?? -1)
        if (!a || !b || a.equals(b)) continue
        alive.add(r.id)
        if (arcs.has(r.id)) continue
        const mid = a.clone().add(b).multiplyScalar(0.5)
        mid.y += 2.5 + a.distanceTo(b) * 0.15
        const curve = new THREE.QuadraticBezierCurve3(a, mid, b)
        const color = /^#[0-9a-f]{6}$/i.test(r.color) ? r.color : TWIN_COLORS.flow
        const line = new THREE.Mesh(new THREE.TubeGeometry(curve, 48, 0.035, 6, false), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.85, toneMapped: false }))
        const dot = new THREE.Mesh(new THREE.SphereGeometry(0.13, 12, 8), new THREE.MeshBasicMaterial({ color, toneMapped: false }))
        line.userData.pickable = dot.userData.pickable = false
        plant.add(line, dot)
        arcs.set(r.id, { curve, line, dot })
      }
      for (const id of [...arcs.keys()]) if (!alive.has(id)) remove(id)
    },
    update(t: number) {
      for (const a of arcs.values()) a.dot.position.copy(a.curve.getPoint((t * 0.6) % 1))
    },
  }
}
