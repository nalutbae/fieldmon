/**
 * 공장 라인 예제 — 설비 10대의 절차적(코드로 만든) 3D 모델.
 *
 * 실제 프로젝트에서는 CAD → GLB 모델로 바꾸게 되므로, 여기서도 GLB 와 같은 규칙을 지킨다.
 *   - 움직이는 부품은 이름을 붙인 노드: `<설비키>.<부품>` (예: pump.coupling) — 바인딩 표가 이 이름을 쓴다
 *   - 회전 부품은 회전축이 노드 원점에, 높이(level) 부품은 바닥이 노드 원점에 오도록 감싼다
 *   - 단위 m, Y 위, 설비 원점 = 바닥 중심
 */
import * as THREE from 'three'

// ───────── 재질 ─────────
const steel = () => new THREE.MeshStandardMaterial({ color: '#a3b1c2', metalness: 0.75, roughness: 0.32 })
const dark = () => new THREE.MeshStandardMaterial({ color: '#1e293b', metalness: 0.4, roughness: 0.6 })
const paint = (color: string, rough = 0.45) => new THREE.MeshStandardMaterial({ color, metalness: 0.25, roughness: rough })
const glow = (color: string) => new THREE.MeshStandardMaterial({ color: '#111827', emissive: color, emissiveIntensity: 0 })

// ───────── 기본 도형 ─────────
function box(w: number, h: number, d: number, mat: THREE.Material, x = 0, y = 0, z = 0): THREE.Mesh {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat)
  m.position.set(x, y, z)
  return m
}
function cyl(r: number, len: number, mat: THREE.Material, axis: 'x' | 'y' | 'z' = 'y', seg = 32): THREE.Mesh {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, len, seg), mat)
  if (axis === 'x') m.rotation.z = Math.PI / 2
  if (axis === 'z') m.rotation.x = Math.PI / 2
  return m
}
function named<T extends THREE.Object3D>(o: T, name: string): T {
  o.name = name
  return o
}
/** 바닥 원점 노드 — level(높이 스케일) 효과용 */
function levelNode(name: string, w: number, h: number, d: number, mat: THREE.Material, round = false): THREE.Group {
  const g = named(new THREE.Group(), name)
  const m = round ? new THREE.Mesh(new THREE.CylinderGeometry(w / 2, w / 2, h, 32), mat) : new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat)
  m.position.y = h / 2
  g.add(m)
  return g
}
/** 원형 계기 — 바늘 노드(이름)가 원점에서 z 축으로 회전. 계기판은 +z 를 본다 */
function gauge(needleName: string, r = 0.22): THREE.Group {
  const g = new THREE.Group()
  const face = new THREE.Mesh(new THREE.CircleGeometry(r, 40), new THREE.MeshStandardMaterial({ color: '#f8fafc', roughness: 0.4 }))
  const rim = new THREE.Mesh(new THREE.TorusGeometry(r, r * 0.09, 10, 40), steel())
  const ticks = new THREE.Mesh(new THREE.RingGeometry(r * 0.78, r * 0.86, 40, 1, -0.6, Math.PI + 1.2), new THREE.MeshBasicMaterial({ color: '#475569' }))
  const redZone = new THREE.Mesh(new THREE.RingGeometry(r * 0.78, r * 0.86, 12, 1, -0.6, 0.7), new THREE.MeshBasicMaterial({ color: '#ef4444' }))
  const needle = named(new THREE.Group(), needleName)
  const n = new THREE.Mesh(new THREE.BoxGeometry(r * 0.08, r * 0.82, 0.01), new THREE.MeshBasicMaterial({ color: '#dc2626' }))
  n.position.y = r * 0.36
  needle.add(n)
  needle.position.z = 0.012
  ticks.position.z = redZone.position.z = 0.006
  g.add(face, rim, ticks, redZone, needle)
  return g
}
/** 줄무늬 텍스처 — 벨트·배관 흐름 표시 (offset 을 움직여 흐르게 한다) */
export function stripeTexture(a: string, b: string, repeat: number): THREE.CanvasTexture {
  const c = document.createElement('canvas')
  c.width = 64
  c.height = 16
  const g = c.getContext('2d')!
  g.fillStyle = a
  g.fillRect(0, 0, 64, 16)
  g.fillStyle = b
  for (let x = 0; x < 64; x += 32) g.fillRect(x, 0, 14, 16)
  const t = new THREE.CanvasTexture(c)
  t.wrapS = t.wrapT = THREE.RepeatWrapping
  t.repeat.set(repeat, 1)
  t.colorSpace = THREE.SRGBColorSpace
  return t
}

function skid(w: number, d: number): THREE.Mesh {
  return box(w, 0.16, d, paint('#334155', 0.7), 0, 0.08, 0)
}

// ───────── 설비 ─────────

/** 1 사출성형 펌프 — 모터 + 커플링(회전) + 펌프 몸체(베어링 온도 색) + 토출 압력계 */
export function pump(): THREE.Group {
  const g = new THREE.Group()
  g.add(skid(3.0, 1.3))
  const motor = cyl(0.38, 1.2, paint('#2563eb'), 'x')
  motor.position.set(-0.75, 0.62, 0)
  const fins = cyl(0.4, 0.9, dark(), 'x', 16)
  fins.position.copy(motor.position)
  const coupling = named(new THREE.Group(), 'pump.coupling')
  coupling.position.set(0.05, 0.62, 0)
  coupling.add(cyl(0.16, 0.36, steel(), 'x'), box(0.38, 0.06, 0.36, paint('#facc15')))
  const body = named(new THREE.Group(), 'pump.body')
  body.position.set(0.85, 0.66, 0)
  const housing = new THREE.Mesh(new THREE.SphereGeometry(0.5, 32, 20), paint('#94a3b8', 0.35))
  housing.scale.set(0.9, 1, 1)
  body.add(housing, cyl(0.14, 0.9, steel(), 'y'))
  const outlet = cyl(0.1, 0.9, steel(), 'y')
  outlet.position.set(0.85, 1.45, 0)
  const gg = gauge('pump.needle')
  gg.position.set(0.85, 1.95, 0.02)
  g.add(motor, fins, coupling, body, outlet, gg)
  return g
}

/** 2 냉각팬 — 축류 팬 (로터 회전, 진동 시 하우징 떨림) */
export function fan(): THREE.Group {
  const g = new THREE.Group()
  g.add(skid(2.2, 1.0))
  const housing = named(new THREE.Group(), 'fan.housing')
  housing.position.y = 1.35
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.95, 0.09, 14, 56), paint('#0ea5e9'))
  const shroud = new THREE.Mesh(new THREE.CylinderGeometry(0.97, 0.97, 0.35, 48, 1, true), new THREE.MeshStandardMaterial({ color: '#0f172a', side: THREE.DoubleSide, metalness: 0.3, roughness: 0.6 }))
  shroud.rotation.x = Math.PI / 2
  const rotor = named(new THREE.Group(), 'fan.rotor')
  rotor.add(new THREE.Mesh(new THREE.SphereGeometry(0.16, 20, 14), steel()))
  for (let i = 0; i < 5; i++) {
    const arm = new THREE.Group()
    arm.rotation.z = (i * Math.PI * 2) / 5
    const blade = box(0.26, 0.78, 0.04, paint('#e2e8f0', 0.3), 0, 0.46, 0)
    blade.rotation.y = 0.45
    arm.add(blade)
    rotor.add(arm)
  }
  housing.add(ring, shroud, rotor)
  const legL = box(0.12, 1.2, 0.5, dark(), -0.75, 0.6, 0)
  const legR = box(0.12, 1.2, 0.5, dark(), 0.75, 0.6, 0)
  g.add(legL, legR, housing)
  return g
}

/** 3 공기 컴프레서 — 가로 탱크(토출 온도 색) + 모터 + 압력계 */
export function compressor(): THREE.Group {
  const g = new THREE.Group()
  g.add(skid(3.0, 1.4))
  const tank = named(new THREE.Group(), 'comp.tank')
  tank.position.set(0.2, 0.85, 0)
  const shell = new THREE.Mesh(new THREE.CapsuleGeometry(0.5, 1.6, 8, 24), paint('#dc2626', 0.35))
  shell.rotation.z = Math.PI / 2
  tank.add(shell)
  const motor = box(0.8, 0.6, 0.7, paint('#1e3a8a'), -1.0, 1.65, 0)
  const belt = box(0.08, 0.5, 0.5, dark(), -0.55, 1.65, 0)
  const head = box(0.6, 0.45, 0.55, steel(), -0.1, 1.6, 0)
  const gg = gauge('comp.needle', 0.2)
  gg.position.set(0.9, 1.62, 0.15)
  g.add(tank, motor, belt, head, gg)
  return g
}

/** 4 컨베이어 — 프레임 + 롤러 + 벨트(줄무늬 텍스처가 흐름). 상자는 모듈에서 움직인다 */
export function conveyor(length: number): THREE.Group {
  const g = new THREE.Group()
  const h = 0.9
  for (const z of [-0.55, 0.55]) g.add(box(length, 0.16, 0.08, steel(), 0, h, z))
  for (let x = -length / 2 + 0.4; x < length / 2; x += 1.6) {
    for (const z of [-0.5, 0.5]) g.add(box(0.08, h, 0.08, dark(), x, h / 2, z))
  }
  for (let x = -length / 2 + 0.25; x < length / 2; x += 0.5) {
    const r = cyl(0.06, 1.0, steel(), 'z', 12)
    r.position.set(x, h - 0.02, 0)
    g.add(r)
  }
  const beltMat = new THREE.MeshStandardMaterial({ map: stripeTexture('#1f2937', '#273449', length / 0.5), roughness: 0.8 })
  g.add(named(box(length, 0.03, 1.0, beltMat, 0, h + 0.05, 0), 'conv.belt'))
  const drive = cyl(0.25, 0.4, paint('#16a34a'), 'z')
  drive.position.set(-length / 2 + 0.2, h - 0.25, 0.75)
  g.add(drive)
  return g
}

/** 컨베이어 위 상자 (모듈이 개수·위치를 관리) */
export function carton(): THREE.Mesh {
  const m = box(0.5, 0.36, 0.5, paint('#c08a4b', 0.8))
  m.userData.pickable = false
  return m
}

/** 5 보일러 — 반투명 동체 + 수위(물기둥) + 드럼 온도 띠 + 연통 */
export function boiler(): THREE.Group {
  const g = new THREE.Group()
  g.add(box(2.4, 0.2, 2.4, paint('#334155', 0.7), 0, 0.1, 0))
  const H = 2.6
  const shell = new THREE.Mesh(
    new THREE.CylinderGeometry(0.85, 0.85, H, 40, 1, true),
    new THREE.MeshStandardMaterial({ color: '#cbd5e1', metalness: 0.2, roughness: 0.15, transparent: true, opacity: 0.22, side: THREE.DoubleSide, depthWrite: false }),
  )
  shell.position.y = 0.2 + H / 2
  const water = levelNode('boiler.water', 1.5, H - 0.1, 0, new THREE.MeshStandardMaterial({ color: '#38bdf8', transparent: true, opacity: 0.75, roughness: 0.2 }), true)
  water.position.y = 0.25
  const band = named(new THREE.Mesh(new THREE.TorusGeometry(0.87, 0.07, 12, 48), paint('#f97316')), 'boiler.band')
  band.rotation.x = Math.PI / 2
  band.position.y = 0.2 + H * 0.82
  const dome = new THREE.Mesh(new THREE.SphereGeometry(0.85, 40, 16, 0, Math.PI * 2, 0, Math.PI / 2), paint('#94a3b8', 0.3))
  dome.position.y = 0.2 + H
  const base = cyl(0.88, 0.12, steel())
  base.position.y = 0.26
  const stack = cyl(0.14, 1.4, dark())
  stack.position.set(0.45, 0.2 + H + 0.9, 0)
  const stackTop = named(new THREE.Object3D(), 'boiler.stackTop')
  stackTop.position.set(0.45, 0.2 + H + 1.65, 0)
  g.add(shell, water, band, dome, base, stack, stackTop)
  return g
}

/** 6 공조기 — 상자형 유닛 + 상부 팬(풍량) + 배기 온도 띠 */
export function hvac(): THREE.Group {
  const g = new THREE.Group()
  g.add(box(2.6, 1.5, 1.6, paint('#e2e8f0', 0.5), 0, 0.75, 0))
  for (let x = -1.0; x <= 1.0; x += 0.25) g.add(box(0.05, 0.9, 0.02, dark(), x, 0.8, 0.81))
  const band = named(box(2.62, 0.14, 1.62, paint('#22c55e')), 'hvac.band')
  band.position.y = 1.42
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.5, 0.05, 10, 40), dark())
  ring.rotation.x = Math.PI / 2
  ring.position.set(0, 1.53, 0)
  const rotor = named(new THREE.Group(), 'hvac.rotor')
  rotor.position.set(0, 1.56, 0)
  for (let i = 0; i < 4; i++) {
    const blade = box(0.85, 0.02, 0.16, steel(), 0, 0, 0)
    blade.rotation.y = (i * Math.PI) / 4
    blade.rotation.x = 0.35
    rotor.add(blade)
  }
  g.add(band, ring, rotor)
  return g
}

/** 7 발전기 — 컨테이너 + 출력 막대(수전력) + 주파수 램프 2개 */
export function generator(): THREE.Group {
  const g = new THREE.Group()
  g.add(box(3.2, 1.7, 1.5, paint('#ca8a04', 0.5), 0, 0.85, 0))
  for (let x = -1.3; x <= 1.31; x += 0.32) g.add(box(0.04, 1.5, 0.02, paint('#a16207'), x, 0.85, 0.76))
  const stack = cyl(0.12, 0.8, dark())
  stack.position.set(1.1, 2.05, -0.3)
  const meterBg = box(0.32, 1.3, 0.04, dark(), -1.85, 0.85, 0)
  const power = levelNode('gen.power', 0.22, 1.2, 0.04, new THREE.MeshStandardMaterial({ color: '#34d399', emissive: '#34d399', emissiveIntensity: 0.4 }))
  power.position.set(-1.85, 0.25, 0.03)
  const lampOk = named(new THREE.Mesh(new THREE.SphereGeometry(0.1, 16, 12), glow('#22c55e')), 'gen.lampOk')
  lampOk.position.set(-0.6, 1.85, 0.5)
  const lampBad = named(new THREE.Mesh(new THREE.SphereGeometry(0.1, 16, 12), glow('#ef4444')), 'gen.lampBad')
  lampBad.position.set(-0.3, 1.85, 0.5)
  g.add(stack, meterBg, power, lampOk, lampBad)
  return g
}

/** 8 진공 포장기 — 본체 + 프레스 헤드(왕복) + 진공계 */
export function packer(): THREE.Group {
  const g = new THREE.Group()
  g.add(box(1.8, 0.95, 1.4, paint('#e5e7eb', 0.5), 0, 0.475, 0))
  for (const x of [-0.75, 0.75]) g.add(box(0.1, 1.2, 0.1, steel(), x, 1.55, 0))
  g.add(box(1.7, 0.16, 0.5, steel(), 0, 2.2, 0))
  const head = named(new THREE.Group(), 'packer.head')
  head.position.y = 1.75
  head.add(box(1.2, 0.18, 1.0, paint('#0891b2')), box(0.12, 0.5, 0.12, steel(), 0, 0.3, 0))
  const gg = gauge('packer.needle', 0.18)
  gg.position.set(0.55, 0.62, 0.71)
  g.add(head, gg)
  return g
}

/** 9 칠러 — 본체 + 냉수 입구/출구 배관(온도 색) + 상부 팬 */
export function chiller(): THREE.Group {
  const g = new THREE.Group()
  g.add(box(2.4, 1.3, 1.4, paint('#cbd5e1', 0.45), 0, 0.65, 0))
  const pipeIn = named(cyl(0.12, 1.5, paint('#38bdf8', 0.3), 'x'), 'chiller.pipeIn')
  pipeIn.position.set(-1.6, 0.45, 0.4)
  const pipeOut = named(cyl(0.12, 1.5, paint('#60a5fa', 0.3), 'x'), 'chiller.pipeOut')
  pipeOut.position.set(-1.6, 0.85, 0.4)
  const rotor = named(new THREE.Group(), 'chiller.rotor')
  rotor.position.set(0.5, 1.33, 0)
  for (let i = 0; i < 3; i++) {
    const blade = box(0.7, 0.02, 0.14, dark())
    blade.rotation.y = (i * Math.PI) / 3
    rotor.add(blade)
  }
  const grille = new THREE.Mesh(new THREE.RingGeometry(0.1, 0.42, 32), new THREE.MeshStandardMaterial({ color: '#0f172a', side: THREE.DoubleSide }))
  grille.rotation.x = -Math.PI / 2
  grille.position.set(0.5, 1.305, 0)
  g.add(pipeIn, pipeOut, grille, rotor)
  return g
}

/** 10 배전반 — 캐비닛 + 막대 계기 2개(메인 전류·유효 전력) + 경보 램프 */
export function switchboard(): THREE.Group {
  const g = new THREE.Group()
  g.add(box(2.2, 2.1, 0.8, paint('#cbd5e1', 0.4), 0, 1.05, 0))
  g.add(box(0.02, 1.9, 0.02, dark(), 0, 1.05, 0.41))
  for (const [i, name] of [['0', 'mdb.current'], ['1', 'mdb.power']] as const) {
    const x = i === '0' ? -0.55 : 0.55
    g.add(box(0.36, 1.3, 0.03, dark(), x, 1.05, 0.41))
    const bar = levelNode(name, 0.26, 1.2, 0.03, new THREE.MeshStandardMaterial({ color: '#34d399', emissive: '#000000' }))
    bar.position.set(x, 0.45, 0.43)
    g.add(bar)
  }
  const lamp = named(new THREE.Mesh(new THREE.SphereGeometry(0.08, 16, 12), glow('#ef4444')), 'mdb.lamp')
  lamp.position.set(0.85, 1.95, 0.42)
  g.add(lamp)
  return g
}
