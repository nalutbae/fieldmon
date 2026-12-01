/**
 * createStage — 트윈 모듈용 three.js 기본 무대.
 *
 * 렌더러·카메라·궤도 조작·조명·바닥·HTML 라벨·클릭 선택·크기 추적·자원 해제를 한 번에 만든다.
 * 모듈은 장면(scene)에 모델을 올리고 onFrame 으로 움직이기만 하면 된다.
 *
 *   const stage = createStage(ctx.host, { camera: [12, 10, 14], target: [0, 0, 0] })
 *   stage.scene.add(model)
 *   stage.onFrame((dt) => { ... })
 *   return { dispose: () => stage.dispose() }
 *
 * 좌표: three.js 기본(Y 위, 단위 m). fieldmon 기기 좌표(Z 위)는 fmToWorld() 로 바꾼다.
 */
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { CSS2DObject, CSS2DRenderer } from 'three/examples/jsm/renderers/CSS2DRenderer.js'
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js'
import { TWIN_COLORS } from './status'

export interface StageOptions {
  /** 배경색 (기본: fieldmon 트윈 배경) */
  background?: THREE.ColorRepresentation
  /** 카메라 시작 위치 / 바라보는 점 (월드 좌표, m) */
  camera?: [number, number, number]
  target?: [number, number, number]
  fov?: number
  /** 바닥 격자 (false = 없음) */
  grid?: { size: number; divisions: number } | false
  /** PBR 반사용 환경광 (기본 true) */
  environment?: boolean
  /** 그림자 (기본 false — 저사양 PC 고려) */
  shadows?: boolean
  /** 고해상도 화면에서 픽셀 비율 상한 (기본 2) */
  maxPixelRatio?: number
}

export interface StageLabel {
  readonly el: HTMLDivElement
  readonly object: CSS2DObject
  /** 글자로 바꾼다 (HTML 해석 안 함 — 기기 이름처럼 사용자가 입력한 값은 이것으로) */
  set(text: string): void
  /** HTML 로 바꾼다 — 사용자 입력이 섞이면 escapeHtml() 로 감쌀 것 */
  setHtml(html: string): void
  setVisible(visible: boolean): void
  remove(): void
}

export interface StageStats {
  fps: number
  calls: number
  triangles: number
}

export interface Stage {
  readonly scene: THREE.Scene
  readonly camera: THREE.PerspectiveCamera
  readonly renderer: THREE.WebGLRenderer
  readonly controls: OrbitControls
  /** 매 프레임 호출 — dt(초, 최대 0.1), time(초). 반환값을 부르면 해제 */
  onFrame(fn: (dt: number, time: number) => void): () => void
  /** 클릭(드래그 아님) — 맞은 물체가 없으면 hit = null */
  onClick(fn: (hit: StageHit | null, ev: PointerEvent) => void): () => void
  /** 화면 좌표의 물체 */
  pick(clientX: number, clientY: number, roots?: THREE.Object3D[]): StageHit | null
  /** 물체에 붙는 HTML 라벨 (화면 크기 고정). text 는 글자 그대로 표시된다 */
  label(target: THREE.Object3D, text: string, offset?: [number, number, number]): StageLabel
  /** 카메라를 대상 쪽으로 부드럽게 이동 */
  flyTo(target: THREE.Object3D | THREE.Vector3, distance?: number): void
  /** 시작 시점으로 */
  resetView(): void
  stats(): StageStats
  dispose(): void
}

export interface StageHit {
  object: THREE.Object3D
  point: THREE.Vector3
  /** userData.deviceId 를 가진 가장 가까운 조상 (기기 선택용). 없으면 null */
  deviceId: number | null
  /** userData.key 를 가진 가장 가까운 조상 */
  key: string | null
}

/** fieldmon 기기 좌표(X·Y 바닥, Z 높이 — CAD 와 같은 오른손 Z-up) → three.js 월드(Y-up) */
export function fmToWorld(x: number, y: number, z = 0): THREE.Vector3 {
  return new THREE.Vector3(x, z, -y)
}

/** 라벨 HTML 에 넣을 사용자 입력 이스케이프 */
export function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c] as string)
}

const ease = (k: number) => (k < 0.5 ? 4 * k * k * k : 1 - (-2 * k + 2) ** 3 / 2)

export function createStage(host: HTMLElement, opts: StageOptions = {}): Stage {
  const camPos = new THREE.Vector3(...(opts.camera ?? [12, 10, 14]))
  const camTarget = new THREE.Vector3(...(opts.target ?? [0, 0, 0]))

  if (getComputedStyle(host).position === 'static') host.style.position = 'relative'
  host.style.overflow = 'hidden'

  // ── 렌더러
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, opts.maxPixelRatio ?? 2))
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.toneMappingExposure = 1.05
  renderer.shadowMap.enabled = !!opts.shadows
  renderer.shadowMap.type = THREE.PCFShadowMap
  renderer.domElement.style.cssText = 'display:block;width:100%;height:100%;outline:none;touch-action:none'
  host.appendChild(renderer.domElement)

  const labels = new CSS2DRenderer()
  labels.domElement.style.cssText = 'position:absolute;inset:0;pointer-events:none;overflow:hidden'
  host.appendChild(labels.domElement)

  // ── 장면
  const scene = new THREE.Scene()
  scene.background = new THREE.Color(opts.background ?? TWIN_COLORS.background)
  let pmrem: THREE.PMREMGenerator | null = null
  if (opts.environment !== false) {
    pmrem = new THREE.PMREMGenerator(renderer)
    const room = new RoomEnvironment()
    scene.environment = pmrem.fromScene(room, 0.04).texture
    scene.environmentIntensity = 0.55
    room.dispose()
  }
  scene.add(new THREE.HemisphereLight(0xdbeafe, 0x0b1220, 0.9))
  const sun = new THREE.DirectionalLight(0xffffff, 1.6)
  sun.position.set(14, 22, 10)
  if (opts.shadows) {
    sun.castShadow = true
    sun.shadow.mapSize.set(2048, 2048)
    const c = sun.shadow.camera
    c.left = c.bottom = -30
    c.right = c.top = 30
  }
  scene.add(sun)
  if (opts.grid !== false) {
    const g = opts.grid ?? { size: 40, divisions: 40 }
    const grid = new THREE.GridHelper(g.size, g.divisions, TWIN_COLORS.gridMajor, TWIN_COLORS.gridMinor)
    grid.position.y = 0.001
    grid.userData.pickable = false
    scene.add(grid)
    const floor = new THREE.Mesh(
      new THREE.PlaneGeometry(g.size, g.size),
      new THREE.MeshStandardMaterial({ color: TWIN_COLORS.ground, roughness: 0.95 }),
    )
    floor.rotation.x = -Math.PI / 2
    floor.receiveShadow = !!opts.shadows
    floor.userData.pickable = false
    scene.add(floor)
  }

  // ── 카메라·조작
  const camera = new THREE.PerspectiveCamera(opts.fov ?? 45, 1, 0.05, 500)
  camera.position.copy(camPos)
  const controls = new OrbitControls(camera, renderer.domElement)
  controls.target.copy(camTarget)
  controls.enableDamping = true
  controls.dampingFactor = 0.08
  controls.maxPolarAngle = Math.PI * 0.495
  controls.update()

  // ── 크기 추적
  const resize = () => {
    const w = host.clientWidth
    const h = host.clientHeight
    if (w === 0 || h === 0) return
    renderer.setSize(w, h, false)
    labels.setSize(w, h)
    camera.aspect = w / h
    camera.updateProjectionMatrix()
  }
  const ro = new ResizeObserver(resize)
  ro.observe(host)
  resize()

  // ── 루프
  const frameFns = new Set<(dt: number, t: number) => void>()
  let tween: { from: THREE.Vector3; to: THREE.Vector3; tFrom: THREE.Vector3; tTo: THREE.Vector3; k: number } | null = null
  let last = performance.now()
  let time = 0
  let fps = 60
  renderer.setAnimationLoop((now: number) => {
    const dt = Math.min(0.1, Math.max(0, (now - last) / 1000))
    last = now
    if (host.clientWidth === 0 || host.clientHeight === 0) return // 숨겨진 탭 — 그리지 않는다
    time += dt
    if (dt > 0) fps += (1 / dt - fps) * 0.05
    for (const fn of frameFns) {
      try {
        fn(dt, time)
      } catch (err) {
        console.error('[twin] onFrame 오류', err)
      }
    }
    if (tween) {
      tween.k = Math.min(1, tween.k + dt / 0.8)
      const e = ease(tween.k)
      camera.position.lerpVectors(tween.from, tween.to, e)
      controls.target.lerpVectors(tween.tFrom, tween.tTo, e)
      if (tween.k >= 1) tween = null
    }
    controls.update()
    renderer.render(scene, camera)
    labels.render(scene, camera)
  })

  // ── 선택
  const raycaster = new THREE.Raycaster()
  const ndc = new THREE.Vector2()
  const pick = (clientX: number, clientY: number, roots?: THREE.Object3D[]): StageHit | null => {
    const r = renderer.domElement.getBoundingClientRect()
    ndc.set(((clientX - r.left) / r.width) * 2 - 1, -((clientY - r.top) / r.height) * 2 + 1)
    raycaster.setFromCamera(ndc, camera)
    const hits = raycaster.intersectObjects(roots ?? scene.children, true)
    for (const h of hits) {
      let o: THREE.Object3D | null = h.object
      let visible = true
      let pickable = true
      for (let p: THREE.Object3D | null = o; p; p = p.parent) {
        if (!p.visible) visible = false
        if (p.userData.pickable === false) pickable = false
      }
      if (!visible || !pickable) continue
      let deviceId: number | null = null
      let key: string | null = null
      for (; o; o = o.parent) {
        if (deviceId == null && typeof o.userData.deviceId === 'number') deviceId = o.userData.deviceId
        if (key == null && typeof o.userData.key === 'string') key = o.userData.key
      }
      return { object: h.object, point: h.point.clone(), deviceId, key }
    }
    return null
  }
  const clickFns = new Set<(hit: StageHit | null, ev: PointerEvent) => void>()
  let down: { x: number; y: number; t: number } | null = null
  const onDown = (e: PointerEvent) => {
    down = { x: e.clientX, y: e.clientY, t: performance.now() }
  }
  const onUp = (e: PointerEvent) => {
    if (!down || e.button !== 0) return
    const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y)
    const quick = performance.now() - down.t < 500
    down = null
    if (moved > 5 || !quick || clickFns.size === 0) return
    const hit = pick(e.clientX, e.clientY)
    for (const fn of clickFns) fn(hit, e)
  }
  renderer.domElement.addEventListener('pointerdown', onDown)
  renderer.domElement.addEventListener('pointerup', onUp)

  // ── 라벨
  const labelSet = new Set<StageLabel>()
  const label = (target: THREE.Object3D, text: string, offset: [number, number, number] = [0, 1, 0]): StageLabel => {
    const el = document.createElement('div')
    el.className = 'fm-twin-label'
    el.style.cssText =
      'padding:2px 7px;border-radius:6px;background:rgba(7,11,18,.82);border:1px solid rgba(148,163,184,.28);' +
      "font:600 11px/1.3 Inter,system-ui,sans-serif;color:#e2e8f0;white-space:nowrap;pointer-events:none;" +
      'box-shadow:0 4px 14px rgba(0,0,0,.45)'
    el.textContent = text
    let last = `t:${text}`
    const object = new CSS2DObject(el)
    object.position.set(...offset)
    object.center.set(0.5, 1)
    target.add(object)
    const l: StageLabel = {
      el,
      object,
      set: (t) => {
        if (last === `t:${t}`) return
        last = `t:${t}`
        el.textContent = t
      },
      setHtml: (h) => {
        if (last === `h:${h}`) return
        last = `h:${h}`
        el.innerHTML = h
      },
      setVisible: (v) => {
        object.visible = v
      },
      remove: () => {
        object.removeFromParent()
        el.remove()
        labelSet.delete(l)
      },
    }
    labelSet.add(l)
    return l
  }

  const flyTo = (target: THREE.Object3D | THREE.Vector3, distance?: number) => {
    const to = new THREE.Vector3()
    if (target instanceof THREE.Vector3) to.copy(target)
    else {
      const box = new THREE.Box3().setFromObject(target)
      if (box.isEmpty()) target.getWorldPosition(to)
      else box.getCenter(to)
      if (distance == null && !box.isEmpty()) distance = Math.max(4, box.getSize(new THREE.Vector3()).length() * 1.8)
    }
    const dir = camera.position.clone().sub(controls.target).normalize()
    const d = distance ?? camera.position.distanceTo(controls.target)
    tween = { from: camera.position.clone(), to: to.clone().addScaledVector(dir, d), tFrom: controls.target.clone(), tTo: to, k: 0 }
  }

  return {
    scene,
    camera,
    renderer,
    controls,
    onFrame(fn) {
      frameFns.add(fn)
      return () => frameFns.delete(fn)
    },
    onClick(fn) {
      clickFns.add(fn)
      return () => clickFns.delete(fn)
    },
    pick,
    label,
    flyTo,
    resetView() {
      tween = { from: camera.position.clone(), to: camPos.clone(), tFrom: controls.target.clone(), tTo: camTarget.clone(), k: 0 }
    },
    stats: () => ({ fps: Math.round(fps), calls: renderer.info.render.calls, triangles: renderer.info.render.triangles }),
    dispose() {
      renderer.setAnimationLoop(null)
      ro.disconnect()
      renderer.domElement.removeEventListener('pointerdown', onDown)
      renderer.domElement.removeEventListener('pointerup', onUp)
      controls.dispose()
      for (const l of [...labelSet]) l.remove()
      disposeObject(scene)
      scene.environment?.dispose()
      pmrem?.dispose()
      renderer.dispose()
      renderer.forceContextLoss() // 보기 전환을 반복해도 WebGL 컨텍스트가 쌓이지 않게
      renderer.domElement.remove()
      labels.domElement.remove()
      frameFns.clear()
      clickFns.clear()
    },
  }
}

/** 물체 아래의 지오메트리·재질·텍스처를 모두 해제 */
export function disposeObject(root: THREE.Object3D): void {
  const seen = new Set<object>()
  root.traverse((o) => {
    const mesh = o as THREE.Mesh
    if (mesh.geometry && !seen.has(mesh.geometry)) {
      seen.add(mesh.geometry)
      mesh.geometry.dispose()
    }
    const mats = mesh.material ? (Array.isArray(mesh.material) ? mesh.material : [mesh.material]) : []
    for (const m of mats) {
      if (seen.has(m)) continue
      seen.add(m)
      for (const v of Object.values(m)) if (v instanceof THREE.Texture && !seen.has(v)) {
        seen.add(v)
        v.dispose()
      }
      m.dispose()
    }
  })
}
