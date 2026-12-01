/**
 * CAD 모델 바인딩 도구 — tools/twin-cad 로 만든 GLB(CAD_ROOT 루트)를 트윈에서 다룬다 (설명서 20장).
 *
 *   const model = await loadModel(plantUrl, { signal: ctx.signal })
 *   const cad = cadSpace(model.root)                     // CAD 좌표 공간 (mm, Z-up) — 측정값을 그대로 쓴다
 *   const unmatched = applyMaterials(cad, RULES, MAT.steel) // 노드 이름 규칙으로 재질
 *   const cy1 = mover(cad, ['ACP-B106001Rod002', 'BLOCK_002'], { name: 'cy1', dir: [0, 0, -1], stroke: 60, poseExt: 1 })
 *   stage.onFrame(() => cy1.set(sim.cyl.CY1.ext))        // 0 = 후진, 1 = 전진
 *
 * 원칙 (실제 프로젝트에서 겪은 것)
 *   - 코드·데이터에는 CAD 라벨 원문을 적고 cadName() 으로 찾는다 (three.js 가 공백→_, [ ] . : / 를 지운다)
 *   - 노드를 다른 그룹으로 옮길 때는 attach (월드 유지). add 는 위치가 틀어진다
 *   - 이동부의 poseExt = CAD 에 그려진 자세의 전진량 (스토퍼가 전진 상태로 그려졌으면 1)
 *   - 절차적 부품·워크피스도 CAD 공간(mm)에 넣으면 좌표 변환은 CAD_ROOT 한 번뿐이다
 */
import * as THREE from 'three'

/** three.js GLTFLoader 의 노드 이름 정리와 같은 규칙 */
export const cadName = (label: string): string => label.replace(/\s/g, '_').replace(/[[\].:/]/g, '')

/** GLB 안의 CAD 좌표 공간 (tools/twin-cad 의 CAD_ROOT 노드). 없으면 루트 자체 */
export function cadSpace(root: THREE.Object3D): THREE.Object3D {
  return root.getObjectByName('CAD_ROOT') ?? root
}

/** CAD 라벨로 노드 찾기 — 없으면 오류 (오타를 바로 알게) */
export function cadNode(space: THREE.Object3D, label: string): THREE.Object3D {
  const o = space.getObjectByName(cadName(label))
  if (!o) throw new Error(`CAD 노드 "${label}" 없음 (three.js 이름 "${cadName(label)}")`)
  return o
}

/** CAD 공간 기준 바운딩 (mm) — 배치 측정·카메라·센서 표시 위치 계산용 */
export function cadBounds(space: THREE.Object3D, target: THREE.Object3D | string): THREE.Box3 {
  const obj = typeof target === 'string' ? cadNode(space, target) : target
  space.updateWorldMatrix(true, true)
  const inv = new THREE.Matrix4().copy(space.matrixWorld).invert()
  const box = new THREE.Box3()
  const tmp = new THREE.Box3()
  obj.traverse((o) => {
    const mesh = o as THREE.Mesh
    if (!mesh.isMesh || !mesh.geometry) return
    if (!mesh.geometry.boundingBox) mesh.geometry.computeBoundingBox()
    tmp.copy(mesh.geometry.boundingBox!).applyMatrix4(new THREE.Matrix4().multiplyMatrices(inv, mesh.matrixWorld))
    box.union(tmp)
  })
  return box
}

// ───────── 재질 규칙 ─────────

export interface MaterialRule {
  /** 메시 자신의 이름 */
  self?: RegExp
  /** 자신 또는 조상 중 하나의 이름 */
  any?: RegExp
  /** 조상 체인에 모두 있어야 함 */
  all?: RegExp[]
  material: THREE.Material
}

/**
 * 노드 이름 규칙으로 재질을 입힌다 — 위에서부터 첫 일치 (구체적인 규칙을 위에).
 * @returns 규칙에 안 걸려 fallback 을 받은 메시 이름 — 화면에 회색 덩어리가 보이면 여기서 찾는다
 */
export function applyMaterials(space: THREE.Object3D, rules: MaterialRule[], fallback: THREE.Material): string[] {
  const unmatched: string[] = []
  space.traverse((o) => {
    const mesh = o as THREE.Mesh
    if (!mesh.isMesh) return
    const chain: string[] = []
    for (let p: THREE.Object3D | null = mesh; p && p !== space.parent; p = p.parent) chain.push(p.name)
    const rule = rules.find(
      (r) =>
        (!r.self || r.self.test(chain[0])) &&
        (!r.any || chain.some((n) => r.any!.test(n))) &&
        (!r.all || r.all.every((re) => chain.some((n) => re.test(n)))),
    )
    mesh.material = rule ? rule.material : fallback
    if (!rule) unmatched.push(mesh.name)
  })
  return unmatched
}

// ───────── 이동부 ─────────

export interface Mover {
  group: THREE.Group
  /** 전진량 0(후진) ~ 1(전진) */
  set(ext: number): void
}

/**
 * 여러 CAD 노드(로드·너트·블록 …)를 한 그룹으로 모아 직선으로 움직인다.
 * dir 은 CAD 좌표 방향(전진 방향 단위벡터), stroke 는 mm, poseExt 는 CAD 에 그려진 자세의 전진량.
 */
export function mover(
  space: THREE.Object3D,
  labels: string[],
  opts: { name: string; dir: [number, number, number]; stroke: number; poseExt: number },
): Mover {
  const group = new THREE.Group()
  group.name = opts.name
  space.add(group)
  space.updateWorldMatrix(true, true)
  for (const l of labels) group.attach(cadNode(space, l)) // attach = 월드 위치 유지
  const dir = new THREE.Vector3(...opts.dir).normalize()
  return {
    group,
    set(ext) {
      group.position.copy(dir).multiplyScalar((ext - opts.poseExt) * opts.stroke)
    },
  }
}

/** 회전부 — 노드들을 축(CAD 좌표의 점·방향) 기준으로 돌리는 그룹 */
export function rotor(
  space: THREE.Object3D,
  labels: string[],
  opts: { name: string; pivot: [number, number, number]; axis: [number, number, number] },
): { group: THREE.Group; set(angle: number): void } {
  const group = new THREE.Group()
  group.name = opts.name
  group.position.set(...opts.pivot)
  space.add(group)
  space.updateWorldMatrix(true, true)
  for (const l of labels) group.attach(cadNode(space, l))
  const axis = new THREE.Vector3(...opts.axis).normalize()
  return {
    group,
    set(angle) {
      group.quaternion.setFromAxisAngle(axis, angle)
    },
  }
}

// ───────── 센서 표시 ─────────

/**
 * 미러형(반사판) 광센서의 광축 — 두 노드의 바운딩 중심 사이 원기둥 (높이 z 는 CAD mm).
 * set(true) = 물체 감지(빛 가림)
 */
export function beam(
  space: THREE.Object3D,
  fromLabel: string,
  toLabel: string,
  opts: { z?: number; radius?: number; idle?: string; hit?: string } = {},
): { mesh: THREE.Mesh; set(hit: boolean): void } {
  const a = cadBounds(space, fromLabel).getCenter(new THREE.Vector3())
  const b = cadBounds(space, toLabel).getCenter(new THREE.Vector3())
  if (opts.z != null) a.z = b.z = opts.z
  const len = a.distanceTo(b)
  const idle = new THREE.MeshBasicMaterial({ color: opts.idle ?? '#ef4444', transparent: true, opacity: 0.35, toneMapped: false })
  const hit = new THREE.MeshBasicMaterial({ color: opts.hit ?? '#facc15', transparent: true, opacity: 0.9, toneMapped: false })
  const mesh = new THREE.Mesh(new THREE.CylinderGeometry(opts.radius ?? 1.2, opts.radius ?? 1.2, len, 8, 1, true), idle)
  mesh.position.copy(a).add(b).multiplyScalar(0.5)
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), b.clone().sub(a).normalize())
  mesh.userData.pickable = false
  space.add(mesh)
  let last = false
  return {
    mesh,
    set(on) {
      if (on === last) return // 값이 바뀔 때만 재질 교체
      last = on
      mesh.material = on ? hit : idle
    },
  }
}

/** 발광 표시 — 노드(오토스위치·표시등) 재질을 켜짐/꺼짐으로 교체 */
export function indicator(
  space: THREE.Object3D,
  label: string,
  onColor: string,
): { set(on: boolean): void } {
  const node = cadNode(space, label)
  const meshes: THREE.Mesh[] = []
  node.traverse((o) => (o as THREE.Mesh).isMesh && meshes.push(o as THREE.Mesh))
  const offMats = meshes.map((m) => m.material)
  const on = new THREE.MeshStandardMaterial({ color: onColor, emissive: onColor, emissiveIntensity: 1.6, toneMapped: false })
  let last = false
  return {
    set(v) {
      if (v === last) return
      last = v
      meshes.forEach((m, i) => (m.material = v ? on : offMats[i]))
    },
  }
}
