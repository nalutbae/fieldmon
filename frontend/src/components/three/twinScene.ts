/**
 * FieldMon — Digital Twin 씬 엔진 (vanilla three.js).
 *
 * 설계 원칙
 *  1) React 와 분리된 명령형 컨트롤러. React 는 props 를 밀어넣기만 하고,
 *     씬은 매 스냅샷(0.3s)마다 "위치/색/가시성만" 갱신한다 — 메시 재생성 금지.
 *  2) 모든 GPU 자원의 소유자는 이 클래스 하나. dispose() 가 지오메트리/머티리얼/
 *     텍스처/렌더타겟/WebGL 컨텍스트를 전부 해제한다.
 *  3) 저사양(모바일·쿼드코어 이하)에서는 그림자/Bloom 을 끄고 DPR 을 낮춰
 *     60fps 를 지키고, 실행 중 성능이 무너지면 자동으로 한 단계 강등한다.
 */
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js'
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js'
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js'
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js'
import type { DataPointValue, Device, Relation } from '../../types'
import {
  FLOOR_SIZE,
  STATUS_HEX,
  TWIN_PALETTE,
  deviceLabel,
  deviceWorldPosition,
  relationKey,
  resolveStatus,
  type TwinStatus,
} from './twinColors'

// ---------- 튜닝 상수 ----------
const BOX_SIZE = 1.6
const PARTICLE_COUNT = 6
/** 관계 파티클이 커브를 한 바퀴 도는 속도 (t 단위/초) */
const PARTICLE_SPEED = 0.28
/** 비활성 관계 지오메트리를 즉시 파괴하지 않고 재사용 대기시키는 시간 */
const LINK_RETENTION_MS = 30_000
const LINK_CACHE_MAX = 24
const HOVER_DRAG_THRESHOLD_PX = 6

const HOME_POSITION = new THREE.Vector3(15.5, 13.0, 17.5)
const HOME_TARGET = new THREE.Vector3(0, 1.1, 0)

export interface TwinStats {
  fps: number
  drawCalls: number
  triangles: number
  bloom: boolean
  /** 자동 품질 강등이 발생했는지 */
  degraded: boolean
}

export interface TwinDebugDevice {
  id: number
  name: string
  status: TwinStatus
  color: string
  online: boolean
  alarms: number
  /** 캔버스 기준 CSS 픽셀 좌표 (E2E 클릭용) */
  screen: { x: number; y: number } | null
}

export interface TwinDebugState {
  ready: boolean
  deviceCount: number
  relationCount: number
  selectedId: number | null
  bloom: boolean
  fps: number
  drawCalls: number
  triangles: number
  reducedMotion: boolean
  devices: TwinDebugDevice[]
}

export interface TwinSceneOptions {
  onSelect?: (deviceId: number | null) => void
  onStats?: (stats: TwinStats) => void
  onError?: (message: string) => void
  bloom?: boolean
  autoRotate?: boolean
}

interface DeviceNode {
  id: number
  group: THREE.Group
  mesh: THREE.Mesh<THREE.BoxGeometry, THREE.MeshStandardMaterial>
  ring: THREE.Mesh<THREE.RingGeometry, THREE.MeshBasicMaterial>
  lamp: THREE.Mesh<THREE.SphereGeometry, THREE.MeshBasicMaterial>
  halo: THREE.Sprite
  /** HTML 오버레이 라벨 (스프라이트보다 선명 — 화면 픽셀 크기가 거리와 무관하게 유지된다) */
  labelEl: HTMLDivElement
  labelName: HTMLSpanElement
  labelValue: HTMLSpanElement
  labelKey: string
  labelStamp: number
  status: TwinStatus
  online: boolean
  alarms: number
  targetCore: THREE.Color
  targetIntensity: number
  targetRingOpacity: number
}

interface RelationLink {
  key: string
  curve: THREE.QuadraticBezierCurve3
  group: THREE.Group
  tube: THREE.Mesh<THREE.TubeGeometry, THREE.MeshBasicMaterial>
  /** 튜브 주변의 옅은 광휘 — 네온 배관처럼 읽히게 하는 2차 레이어 */
  glow: THREE.Mesh<THREE.TubeGeometry, THREE.MeshBasicMaterial>
  points: THREE.Points<THREE.BufferGeometry, THREE.PointsMaterial>
  positions: Float32Array
  positionAttr: THREE.BufferAttribute
  phase: number
  lastSeen: number
  /** 현재 스냅샷 기준 활성 여부 (비활성 시 페이드아웃 후 숨김) */
  active: boolean
  staleAt: number
  src: THREE.Vector3
  tgt: THREE.Vector3
}

function parseColor(value: unknown, fallback: string): THREE.Color {
  if (typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value.trim())) {
    return new THREE.Color(value.trim())
  }
  return new THREE.Color(fallback)
}

/** 원형 방사형 그라디언트 텍스처 — 라이트 풀 / 파티클 글로우 공용. */
function makeRadialTexture(size: number, stops: [number, string][]): THREE.CanvasTexture {
  const canvas = document.createElement('canvas')
  canvas.width = size
  canvas.height = size
  const ctx = canvas.getContext('2d')
  if (ctx) {
    const g = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2)
    for (const [offset, color] of stops) g.addColorStop(offset, color)
    ctx.fillStyle = g
    ctx.fillRect(0, 0, size, size)
  }
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  return texture
}

export class TwinScene {
  private readonly container: HTMLElement
  private readonly options: TwinSceneOptions
  private readonly canvas: HTMLCanvasElement
  private readonly renderer: THREE.WebGLRenderer
  private readonly scene: THREE.Scene
  private readonly camera: THREE.PerspectiveCamera
  private readonly controls: OrbitControls

  // 공유 자원 (10대가 함께 사용 — draw call 은 메시별, 메모리는 1벌)
  private readonly boxGeometry: THREE.BoxGeometry
  private readonly edgesGeometry: THREE.EdgesGeometry
  private readonly plinthGeometry: THREE.BoxGeometry
  private readonly ringGeometry: THREE.RingGeometry
  private readonly lampGeometry: THREE.SphereGeometry
  private readonly edgeMaterial: THREE.LineBasicMaterial
  private readonly plinthMaterial: THREE.MeshStandardMaterial
  private readonly glowTexture: THREE.CanvasTexture
  private readonly dotTexture: THREE.CanvasTexture
  private readonly lightPoolTexture: THREE.CanvasTexture

  private readonly nodes = new Map<number, DeviceNode>()
  private readonly links = new Map<string, RelationLink>()
  private readonly selectionMarker: THREE.Group
  private readonly labelLayer: HTMLDivElement

  private composer: EffectComposer | null = null
  private bloomPass: UnrealBloomPass | null = null
  private bloomEnabled = false
  private autoRotateEnabled = false
  private selectedId: number | null = null
  private hoverId: number | null = null

  private readonly raycaster = new THREE.Raycaster()
  private readonly pointer = new THREE.Vector2()
  private readonly tmpVec = new THREE.Vector3()
  private readonly tmpVecB = new THREE.Vector3()
  private pointerDown: { x: number; y: number; id: number; dragged: boolean } | null = null

  private readonly resizeObserver: ResizeObserver
  private rafId = 0
  private lastFrameAt = 0
  private flowTime = 0
  private disposed = false

  private statFrames = 0
  private statElapsed = 0
  private fps = 0
  private lowFpsWindows = 0
  private degraded = false

  private resetTween: { from: THREE.Vector3; fromTarget: THREE.Vector3; t: number } | null = null

  private readonly reducedMotion: boolean
  private readonly lowPower: boolean
  private readonly maxDpr: number
  /** 프레임 루프에서 재사용하는 상수 색 (매 프레임 Color 할당 방지) */
  private readonly selectionColor = new THREE.Color(TWIN_PALETTE.selection)

  constructor(container: HTMLElement, options: TwinSceneOptions = {}) {
    this.container = container
    this.options = options

    this.reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const coarse = window.matchMedia('(pointer: coarse)').matches
    const cores = navigator.hardwareConcurrency ?? 8
    this.lowPower = coarse || cores <= 4
    this.maxDpr = this.lowPower ? 1.5 : 2

    // ---------- 렌더러 ----------
    const canvas = document.createElement('canvas')
    canvas.style.cssText = 'display:block;width:100%;height:100%;outline:none;touch-action:none;'
    canvas.setAttribute('aria-label', '디지털 트윈 3D 뷰 — 드래그로 회전, 휠로 확대')
    this.container.appendChild(canvas)
    this.canvas = canvas

    // 라벨 오버레이 레이어 — 캔버스 위에 얹되 포인터 이벤트는 통과시킨다.
    const labelLayer = document.createElement('div')
    labelLayer.style.cssText = 'position:absolute;inset:0;overflow:hidden;pointer-events:none;'
    this.container.appendChild(labelLayer)
    this.labelLayer = labelLayer

    this.renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: false,
      powerPreference: 'high-performance',
    })
    this.renderer.setClearColor(new THREE.Color(TWIN_PALETTE.background), 1)
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, this.maxDpr))
    // info 는 프레임 단위로 수동 리셋 — 다중 패스(bloom)에서도 총 draw call 을 집계한다.
    this.renderer.info.autoReset = false
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping
    this.renderer.toneMappingExposure = 1.0
    if (!this.lowPower) {
      this.renderer.shadowMap.enabled = true
      this.renderer.shadowMap.type = THREE.PCFSoftShadowMap
    }

    // ---------- 씬 / 카메라 ----------
    this.scene = new THREE.Scene()
    this.scene.background = new THREE.Color(TWIN_PALETTE.background)
    this.scene.fog = new THREE.Fog(new THREE.Color(TWIN_PALETTE.background), 34, 78)

    this.camera = new THREE.PerspectiveCamera(48, 1, 0.1, 200)
    this.camera.position.copy(HOME_POSITION)

    this.controls = new OrbitControls(this.camera, canvas)
    this.controls.target.copy(HOME_TARGET)
    this.controls.enableDamping = true
    this.controls.dampingFactor = 0.085
    this.controls.rotateSpeed = 0.72
    this.controls.zoomSpeed = 0.85
    this.controls.panSpeed = 0.7
    this.controls.minDistance = 6
    this.controls.maxDistance = 46
    this.controls.minPolarAngle = 0.16
    // 바닥 아래로 내려가면 격자 뒷면이 보이므로 지평선 바로 위에서 막는다.
    this.controls.maxPolarAngle = Math.PI * 0.485
    this.controls.autoRotateSpeed = 0.42
    this.controls.enablePan = true
    this.controls.update()

    // ---------- 공유 지오메트리/머티리얼 ----------
    this.boxGeometry = new THREE.BoxGeometry(BOX_SIZE, BOX_SIZE, BOX_SIZE)
    this.edgesGeometry = new THREE.EdgesGeometry(this.boxGeometry)
    this.plinthGeometry = new THREE.BoxGeometry(BOX_SIZE + 0.5, 0.12, BOX_SIZE + 0.5)
    this.ringGeometry = new THREE.RingGeometry(BOX_SIZE * 0.68, BOX_SIZE * 0.76, 56)
    this.lampGeometry = new THREE.SphereGeometry(0.115, 16, 12)
    this.edgeMaterial = new THREE.LineBasicMaterial({
      color: 0xc7d6ea,
      transparent: true,
      opacity: 0.2,
    })
    this.plinthMaterial = new THREE.MeshStandardMaterial({
      color: 0x0c1420,
      metalness: 0.5,
      roughness: 0.55,
    })
    this.glowTexture = makeRadialTexture(128, [
      [0, 'rgba(255,255,255,1)'],
      [0.22, 'rgba(255,255,255,0.72)'],
      [0.55, 'rgba(255,255,255,0.16)'],
      [1, 'rgba(255,255,255,0)'],
    ])
    this.dotTexture = makeRadialTexture(64, [
      [0, 'rgba(255,255,255,1)'],
      [0.42, 'rgba(255,255,255,0.95)'],
      [0.72, 'rgba(255,255,255,0.35)'],
      [1, 'rgba(255,255,255,0)'],
    ])
    this.lightPoolTexture = makeRadialTexture(256, [
      [0, 'rgba(56,189,248,0.55)'],
      [0.32, 'rgba(56,189,248,0.18)'],
      [0.72, 'rgba(56,189,248,0.05)'],
      [1, 'rgba(56,189,248,0)'],
    ])

    this.buildEnvironment()
    this.selectionMarker = this.buildSelectionMarker()
    this.scene.add(this.selectionMarker)

    // ---------- 이벤트 ----------
    this.resizeObserver = new ResizeObserver(() => this.resize())
    this.resizeObserver.observe(this.container)
    canvas.addEventListener('pointerdown', this.onPointerDown)
    canvas.addEventListener('pointermove', this.onPointerMove)
    canvas.addEventListener('pointerup', this.onPointerUp)
    canvas.addEventListener('pointercancel', this.onPointerCancel)
    canvas.addEventListener('pointerleave', this.onPointerLeave)
    canvas.addEventListener('contextmenu', this.onContextMenu)
    canvas.addEventListener('webglcontextlost', this.onContextLost, false)

    this.resize()
    this.setBloom(options.bloom ?? !this.lowPower)
    this.setAutoRotate(options.autoRotate ?? false)

    this.lastFrameAt = performance.now()
    this.rafId = requestAnimationFrame(this.tick)
  }

  // ==================================================================
  // 환경(바닥/조명/축)
  // ==================================================================

  private buildEnvironment() {
    // 조도: 어두운 공장 바닥 + 하늘광 + 방향광(그림자)
    const hemi = new THREE.HemisphereLight(0x7ea8d8, 0x070b12, 0.45)
    this.scene.add(hemi)

    const key = new THREE.DirectionalLight(0xbfd8ff, 0.85)
    key.position.set(11, 16, 9)
    if (!this.lowPower) {
      key.castShadow = true
      key.shadow.mapSize.set(1024, 1024)
      key.shadow.camera.left = -15
      key.shadow.camera.right = 15
      key.shadow.camera.top = 15
      key.shadow.camera.bottom = -15
      key.shadow.camera.near = 1
      key.shadow.camera.far = 48
      key.shadow.bias = -0.0012
      key.shadow.normalBias = 0.02
    }
    this.scene.add(key)

    // 반대편 림라이트 — 박스 윤곽이 배경과 붙지 않게
    const rim = new THREE.DirectionalLight(0x2dd4bf, 0.25)
    rim.position.set(-12, 7, -10)
    this.scene.add(rim)

    // 바닥(그림자 수신)
    const ground = new THREE.Mesh(
      new THREE.PlaneGeometry(FLOOR_SIZE, FLOOR_SIZE),
      new THREE.MeshStandardMaterial({ color: 0x080d16, roughness: 0.95, metalness: 0.08 }),
    )
    ground.rotation.x = -Math.PI / 2
    ground.position.y = -0.02
    ground.receiveShadow = !this.lowPower
    this.scene.add(ground)

    // 보조광 풀 — 바닥 중앙의 옅은 시안 글로우
    const pool = new THREE.Mesh(
      new THREE.PlaneGeometry(FLOOR_SIZE * 1.5, FLOOR_SIZE * 1.5),
      new THREE.MeshBasicMaterial({
        map: this.lightPoolTexture,
        transparent: true,
        opacity: 0.16,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      }),
    )
    pool.rotation.x = -Math.PI / 2
    pool.position.y = 0.006
    this.scene.add(pool)

    // GridHelper — 20x20 (1m 격자)
    const minor = new THREE.GridHelper(
      FLOOR_SIZE,
      FLOOR_SIZE,
      new THREE.Color(TWIN_PALETTE.gridMajor),
      new THREE.Color(TWIN_PALETTE.gridMinor),
    )
    minor.position.y = 0.004
    this.applyLineStyle(minor, 0.42)
    this.scene.add(minor)

    // 4m 굵은 격자 (설비 열/행 기준선)
    const major = new THREE.GridHelper(
      FLOOR_SIZE,
      FLOOR_SIZE / 4,
      new THREE.Color(TWIN_PALETTE.gridMajor),
      new THREE.Color(TWIN_PALETTE.gridMajor),
    )
    major.position.y = 0.008
    this.applyLineStyle(major, 0.85)
    this.scene.add(major)

    // 보조 축 (X=빨강, Y=초록, Z=파랑)
    const axes = new THREE.AxesHelper(2.4)
    axes.position.y = 0.02
    const axesMaterials = Array.isArray(axes.material) ? axes.material : [axes.material]
    for (const mat of axesMaterials) {
      mat.transparent = true
      mat.opacity = 0.7
      mat.depthWrite = false
    }
    this.scene.add(axes)
  }

  private applyLineStyle(helper: THREE.GridHelper, opacity: number) {
    const materials = Array.isArray(helper.material) ? helper.material : [helper.material]
    for (const mat of materials) {
      mat.transparent = true
      mat.opacity = opacity
      mat.depthWrite = false
    }
  }

  /** 선택 표시 — 링 + 회전 브래킷. 씬에 1개만 두고 선택 기기 밑으로 옮긴다. */
  private buildSelectionMarker(): THREE.Group {
    const group = new THREE.Group()
    group.visible = false

    const ring = new THREE.Mesh(
      new THREE.RingGeometry(BOX_SIZE * 0.98, BOX_SIZE * 1.06, 64),
      new THREE.MeshBasicMaterial({
        color: new THREE.Color(TWIN_PALETTE.selection),
        transparent: true,
        opacity: 0.85,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
        side: THREE.DoubleSide,
      }),
    )
    ring.rotation.x = -Math.PI / 2
    ring.position.y = 0.03
    ring.name = 'selection-ring'
    group.add(ring)

    // 4개 코너 브래킷 (L 자)
    const bracketMat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(TWIN_PALETTE.selection),
      transparent: true,
      opacity: 0.7,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    })
    const armGeo = new THREE.BoxGeometry(0.5, 0.012, 0.06)
    const corners: [number, number, number][] = [
      [0, 0, Math.PI / 2],
      [Math.PI / 2, 0, Math.PI],
      [Math.PI, 0, -Math.PI / 2],
      [-Math.PI / 2, 0, 0],
    ]
    const radius = BOX_SIZE * 1.12
    corners.forEach(([rot] ) => {
      const arm = new THREE.Mesh(armGeo, bracketMat)
      arm.position.set(Math.cos(rot) * radius, 0.03, Math.sin(rot) * radius)
      arm.rotation.y = -rot
      group.add(arm)
    })

    return group
  }

  // ==================================================================
  // 기기 노드
  // ==================================================================

  private createDeviceNode(device: Device): DeviceNode {
    const group = new THREE.Group()
    group.name = `device-${device.id}`

    // 본체는 어두운 금속 — 상태는 emissive 로만 표현해 bloom 이 걸려도 형태가 남는다.
    const material = new THREE.MeshStandardMaterial({
      color: 0x16202e,
      emissive: new THREE.Color(STATUS_HEX.normal),
      emissiveIntensity: 0.26,
      metalness: 0.55,
      roughness: 0.3,
    })
    const mesh = new THREE.Mesh(this.boxGeometry, material)
    mesh.position.y = BOX_SIZE / 2
    mesh.castShadow = !this.lowPower
    mesh.receiveShadow = !this.lowPower
    mesh.userData.deviceId = device.id
    group.add(mesh)

    const edges = new THREE.LineSegments(this.edgesGeometry, this.edgeMaterial)
    edges.position.y = BOX_SIZE / 2
    group.add(edges)

    // 받침 — 접지감 + 그림자 면적
    const plinth = new THREE.Mesh(this.plinthGeometry, this.plinthMaterial)
    plinth.position.y = 0.06
    plinth.receiveShadow = !this.lowPower
    group.add(plinth)

    // 상태 링 (바닥)
    const ringMat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(STATUS_HEX.normal),
      transparent: true,
      opacity: 0.28,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      side: THREE.DoubleSide,
    })
    const ring = new THREE.Mesh(this.ringGeometry, ringMat)
    ring.rotation.x = -Math.PI / 2
    ring.position.y = 0.022
    group.add(ring)

    // 상태 램프 — bloom 과 만나 점광원처럼 보인다
    const lampMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(STATUS_HEX.normal) })
    const lamp = new THREE.Mesh(this.lampGeometry, lampMat)
    lamp.position.y = BOX_SIZE + 0.18
    group.add(lamp)

    const haloMat = new THREE.SpriteMaterial({
      map: this.glowTexture,
      color: new THREE.Color(STATUS_HEX.normal),
      transparent: true,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      opacity: 0.38,
    })
    const halo = new THREE.Sprite(haloMat)
    halo.position.copy(lamp.position)
    halo.scale.setScalar(1.35)
    group.add(halo)

    // HTML 오버레이 라벨 — 화면 픽셀 크기가 고정이라 원거리에서도 판독 가능하다.
    const labelEl = document.createElement('div')
    labelEl.style.cssText =
      'position:absolute;left:0;top:0;will-change:transform;pointer-events:none;display:none;'
    const chip = document.createElement('div')
    chip.style.cssText =
      'transform:translate(-50%,-120%);display:flex;align-items:center;gap:5px;white-space:nowrap;' +
      'padding:3px 7px;border-radius:6px;background:rgba(7,11,18,0.82);border:1px solid rgba(148,163,184,0.28);' +
      'font:600 10px/1.25 Inter,system-ui,-apple-system,sans-serif;color:#e2e8f0;' +
      'box-shadow:0 4px 14px rgba(0,0,0,0.55);backdrop-filter:blur(3px);'
    const dot = document.createElement('span')
    dot.style.cssText = 'width:5px;height:5px;border-radius:999px;flex:0 0 auto;background:#34d399;'
    const labelName = document.createElement('span')
    const labelValue = document.createElement('span')
    labelValue.style.cssText =
      "display:none;font:500 9px/1.25 ui-monospace,'SF Mono',Menlo,monospace;color:#94a3b8;"
    chip.append(dot, labelName, labelValue)
    labelEl.appendChild(chip)
    this.labelLayer.appendChild(labelEl)

    const position = deviceWorldPosition(device)
    group.position.set(position.x, position.y, position.z)

    return {
      id: device.id,
      group,
      mesh,
      ring,
      lamp,
      halo,
      labelEl,
      labelName,
      labelValue,
      labelKey: '',
      labelStamp: 0,
      status: 'normal',
      online: device.online,
      alarms: device.alarms,
      targetCore: new THREE.Color(STATUS_HEX.normal),
      targetIntensity: 0.3,
      targetRingOpacity: 0.16,
    }
  }

  /**
   * 라벨 텍스트/색 갱신 — 값이 바뀔 때만 DOM 을 건드린다.
   * (스냅샷 주기 0.3s × 10대라도 문자열이 같으면 쓰기 0회)
   */
  private paintLabel(node: DeviceNode, label: ReturnType<typeof deviceLabel>, status: TwinStatus, now: number) {
    const accent = deviceOnlineAccent(node, status)
    const key = `${label.title}|${label.detail}|${label.alarms}|${accent}`
    if (key === node.labelKey) return
    // 값만 갱신되는 경우 350ms 스로틀 — 텍스트 리플로우/색 갱신을 절반으로 줄인다.
    if (node.labelKey !== '' && now - node.labelStamp < 350) return

    node.labelKey = key
    node.labelStamp = now
    node.labelName.textContent = label.title
    node.labelValue.textContent = label.alarms > 0 ? `${label.detail} · ALM ${label.alarms}` : label.detail

    const chip = node.labelEl.firstElementChild as HTMLDivElement | null
    if (chip) {
      chip.style.borderColor = `${accent}66`
      const dot = chip.firstElementChild as HTMLSpanElement | null
      if (dot) dot.style.background = accent
    }
    node.labelValue.style.color = label.alarms > 0 ? accent : '#94a3b8'
  }

  // ==================================================================
  // 외부 API
  // ==================================================================

  /** devices/latestValues/activeRelations 를 반영한다. 메시는 재생성하지 않는다. */
  update(devices: Device[], latestValues: Map<number, DataPointValue[]>, relations: Relation[]) {
    if (this.disposed) return
    const now = performance.now()

    const relationDevices = new Set<number>()
    for (const rel of relations) {
      if (rel.source_device_id != null) relationDevices.add(rel.source_device_id)
      if (rel.target_device_id != null) relationDevices.add(rel.target_device_id)
    }

    const alive = new Set<number>()
    for (const device of devices) {
      alive.add(device.id)
      let node = this.nodes.get(device.id)
      if (!node) {
        node = this.createDeviceNode(device)
        this.nodes.set(device.id, node)
        this.scene.add(node.group)
      }

      const pos = deviceWorldPosition(device)
      node.group.position.set(pos.x, pos.y, pos.z)
      node.online = device.online
      node.alarms = device.alarms

      const status = resolveStatus(device.alarms, relationDevices.has(device.id))
      node.status = status
      const base = new THREE.Color(STATUS_HEX[status])
      const offlineTint = new THREE.Color(TWIN_PALETTE.offline)
      node.targetCore.copy(device.online ? base : base.lerp(offlineTint, 0.72))
      node.targetIntensity = !device.online ? 0.1 : status === 'critical' ? 0.68 : status === 'warning' ? 0.42 : 0.24
      node.targetRingOpacity = !device.online ? 0.06 : status === 'critical' ? 0.5 : status === 'warning' ? 0.32 : 0.16

      this.paintLabel(node, deviceLabel(device, latestValues.get(device.id)), status, now)
    }

    for (const [id, node] of this.nodes) {
      if (alive.has(id)) continue
      this.scene.remove(node.group)
      this.disposeNode(node)
      this.nodes.delete(id)
    }

    if (this.selectedId != null && !this.nodes.has(this.selectedId)) {
      this.setSelection(null)
    }

    this.syncRelations(relations, now)
    this.renderIfHidden()
  }

  /**
   * 백그라운드 탭(rAF 스로틀/정지)에서는 캔버스가 마지막 프레임에 멈춘 채로 남는다.
   * 데이터가 갱신될 때 한 프레임만 즉시 그려, 탭을 다시 열었을 때 빈 화면이 보이지 않게 한다.
   */
  private renderIfHidden() {
    if (!document.hidden) return
    this.animateNodes(0.5, performance.now())
    this.animateLinks()
    this.updateLabels()
    this.render()
  }

  /**
   * HTML 라벨을 매 프레임 카메라 공간 → 화면 좌표로 투영한다.
   * 값 표시는 알람/선택/호버 기기만 — 10대 라벨이 서로 겹치지 않게 하는 절충.
   */
  private updateLabels() {
    const width = this.canvas.clientWidth
    const height = this.canvas.clientHeight
    if (width === 0 || height === 0) return

    for (const node of this.nodes.values()) {
      this.tmpVec.copy(node.group.position)
      this.tmpVec.y += BOX_SIZE + 0.5
      this.tmpVec.project(this.camera)

      const el = node.labelEl
      if (this.tmpVec.z > 1 || this.tmpVec.z < -1) {
        if (el.style.display !== 'none') el.style.display = 'none'
        continue
      }
      const x = (this.tmpVec.x * 0.5 + 0.5) * width
      const y = (-this.tmpVec.y * 0.5 + 0.5) * height
      if (el.style.display !== 'block') el.style.display = 'block'
      el.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0)`
      // 가까운 기기일수록 위에 그린다 (겹칠 때 앞쪽 라벨이 보이게)
      const depth = String(Math.round((1 - this.tmpVec.z) * 1000))
      if (el.style.zIndex !== depth) el.style.zIndex = depth

      const showValue = node.alarms > 0 || node.id === this.selectedId || node.id === this.hoverId
      const valueDisplay = showValue ? 'inline' : 'none'
      if (node.labelValue.style.display !== valueDisplay) node.labelValue.style.display = valueDisplay
    }
  }

  setSelection(id: number | null) {
    if (this.disposed) return
    this.selectedId = id
    const node = id == null ? undefined : this.nodes.get(id)
    this.selectionMarker.visible = !!node
    if (node) {
      this.selectionMarker.position.set(node.group.position.x, node.group.position.y, node.group.position.z)
    }
    this.renderIfHidden()
  }

  setBloom(enabled: boolean) {
    if (this.disposed) return
    this.bloomEnabled = enabled
    if (enabled) this.ensureComposer()
  }

  setAutoRotate(enabled: boolean) {
    if (this.disposed) return
    this.autoRotateEnabled = enabled && !this.reducedMotion
    this.controls.autoRotate = this.autoRotateEnabled
  }

  resetView() {
    if (this.disposed) return
    this.resetTween = {
      from: this.camera.position.clone(),
      fromTarget: this.controls.target.clone(),
      t: 0,
    }
  }

  // ==================================================================
  // 관계 링크(튜브 + 흐르는 파티클)
  // ==================================================================

  private syncRelations(relations: Relation[], now: number) {
    const alive = new Set<string>()

    for (const rel of relations) {
      const srcId = rel.source_device_id
      const tgtId = rel.target_device_id
      if (srcId == null || tgtId == null || srcId === tgtId) continue
      const srcNode = this.nodes.get(srcId)
      const tgtNode = this.nodes.get(tgtId)
      if (!srcNode || !tgtNode) continue

      const key = relationKey(rel)
      alive.add(key)
      const src = this.tmpVec.copy(srcNode.group.position)
      const tgt = this.tmpVecB.copy(tgtNode.group.position)

      let link = this.links.get(key)
      // 기기 좌표가 바뀌면 커브를 다시 만들어야 한다 (위치 편집은 드물다).
      if (link && (!link.src.equals(src) || !link.tgt.equals(tgt))) {
        this.removeLink(key, link)
        link = undefined
      }
      if (!link) {
        link = this.createLink(key, rel, src.clone(), tgt.clone())
        this.links.set(key, link)
        this.scene.add(link.group)
      }
      link.lastSeen = now
      link.active = true
      link.group.visible = true
    }

    for (const [key, link] of this.links) {
      if (alive.has(key)) continue
      // 임계값 근처에서 관계가 깜빡이는 것을 완화 — 1.2s 페이드아웃 후 숨긴다.
      if (link.active) {
        link.active = false
        link.staleAt = now
      }
      if (now - link.lastSeen > LINK_RETENTION_MS) this.removeLink(key, link)
    }

    // 캐시 폭주 방지 — 오래된 비활성 링크부터 정리
    if (this.links.size > LINK_CACHE_MAX) {
      const stale = [...this.links.entries()]
        .filter(([key]) => !alive.has(key))
        .sort((a, b) => a[1].lastSeen - b[1].lastSeen)
      for (const [key, link] of stale.slice(0, this.links.size - LINK_CACHE_MAX)) {
        this.removeLink(key, link)
      }
    }
  }

  private createLink(key: string, rel: Relation, src: THREE.Vector3, tgt: THREE.Vector3): RelationLink {
    const color = parseColor(rel.color, TWIN_PALETTE.selection)

    // 기기 중심(약 1.3m) 높이에서 띄워, 박스 사이를 아치형으로 잇는다.
    const start = new THREE.Vector3(src.x, src.y + 1.35, src.z)
    const end = new THREE.Vector3(tgt.x, tgt.y + 1.35, tgt.z)
    const distance = start.distanceTo(end)
    const mid = start.clone().lerp(end, 0.5)
    mid.y += 1.1 + distance * 0.16
    const curve = new THREE.QuadraticBezierCurve3(start, mid, end)

    const tube = new THREE.Mesh(
      new THREE.TubeGeometry(curve, 48, 0.05, 8, false),
      new THREE.MeshBasicMaterial({
        color,
        transparent: true,
        opacity: 0.55,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      }),
    )
    tube.name = `relation-tube-${rel.id}`
    tube.frustumCulled = false

    const glow = new THREE.Mesh(
      new THREE.TubeGeometry(curve, 32, 0.16, 6, false),
      new THREE.MeshBasicMaterial({
        color,
        transparent: true,
        opacity: 0.12,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      }),
    )
    glow.frustumCulled = false

    // 흐르는 파티클 — 색은 rel.color, 위치는 매 프레임 커브 위에서 갱신
    const positions = new Float32Array(PARTICLE_COUNT * 3)
    const geometry = new THREE.BufferGeometry()
    const positionAttr = new THREE.BufferAttribute(positions, 3)
    positionAttr.setUsage(THREE.DynamicDrawUsage)
    geometry.setAttribute('position', positionAttr)
    geometry.boundingSphere = new THREE.Sphere(mid.clone(), distance / 2 + 4)

    const points = new THREE.Points(
      geometry,
      new THREE.PointsMaterial({
        color: color.clone().lerp(new THREE.Color(0xffffff), 0.55),
        size: 0.55,
        sizeAttenuation: true,
        map: this.dotTexture,
        transparent: true,
        opacity: 0.95,
        alphaTest: 0.02,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      }),
    )
    points.frustumCulled = false
    points.name = `relation-flow-${rel.id}`

    const group = new THREE.Group()
    group.add(glow)
    group.add(tube)
    group.add(points)

    return {
      key,
      curve,
      group,
      tube,
      glow,
      points,
      positions,
      positionAttr,
      phase: (rel.id * 0.173) % 1,
      lastSeen: performance.now(),
      active: true,
      staleAt: 0,
      src: src.clone(),
      tgt: tgt.clone(),
    }
  }

  private removeLink(key: string, link: RelationLink) {
    this.scene.remove(link.group)
    link.tube.geometry.dispose()
    link.tube.material.dispose()
    link.glow.geometry.dispose()
    link.glow.material.dispose()
    link.points.geometry.dispose()
    link.points.material.dispose()
    this.links.delete(key)
  }

  // ==================================================================
  // 렌더 루프
  // ==================================================================

  private tick = (now: number) => {
    if (this.disposed) return
    this.rafId = requestAnimationFrame(this.tick)
    if (document.hidden) {
      this.lastFrameAt = now
      return
    }
    const dt = Math.min((now - this.lastFrameAt) / 1000, 0.1)
    this.lastFrameAt = now

    this.flowTime += dt
    this.animateNodes(dt, now)
    this.animateLinks()
    this.animateSelection(dt)
    this.updateResetTween(dt)
    this.controls.update()
    this.updateLabels()
    this.render()
    this.sampleStats(dt)
  }

  private animateNodes(dt: number, now: number) {
    // 지수 감쇠 lerp — 프레임레이트와 무관하게 동일한 체감 속도
    const k = 1 - Math.exp(-7 * dt)
    for (const node of this.nodes.values()) {
      const mat = node.mesh.material
      mat.color.lerp(node.targetCore, k)
      mat.emissive.lerp(node.targetCore, k)

      let intensity = node.targetIntensity
      if (node.id === this.selectedId) intensity += 0.35
      if (node.id === this.hoverId) intensity += 0.2
      if (node.status === 'critical' && node.online && !this.reducedMotion) {
        intensity += 0.22 + Math.sin(now * 0.006) * 0.18
      }
      mat.emissiveIntensity += (intensity - mat.emissiveIntensity) * k

      node.ring.material.color.lerp(
        node.id === this.selectedId ? this.selectionColor : node.targetCore,
        k,
      )
      const ringOpacity =
        node.targetRingOpacity * (node.status === 'critical' && node.online && !this.reducedMotion
          ? 0.8 + 0.2 * Math.sin(now * 0.006)
          : 1)
      node.ring.material.opacity += (ringOpacity - node.ring.material.opacity) * k

      node.lamp.material.color.lerp(node.targetCore, k)
      node.halo.material.color.lerp(node.targetCore, k)
      const haloScale = 1.35 + (node.status === 'critical' && node.online ? Math.sin(now * 0.006) * 0.16 : 0)
      node.halo.scale.setScalar(haloScale)
    }
  }

  private animateLinks() {
    const speed = this.reducedMotion ? 0 : PARTICLE_SPEED
    const t0 = this.flowTime * speed
    const now = performance.now()
    for (const link of this.links.values()) {
      // 비활성 관계는 1.2s 동안 투명도만 줄여 사라진다 (깜빡임 완화)
      const fade = link.active ? 1 : Math.max(0, 1 - (now - link.staleAt) / 1200)
      const visible = fade > 0.02
      if (link.group.visible !== visible) link.group.visible = visible
      if (!visible) continue

      const arr = link.positions
      for (let i = 0; i < PARTICLE_COUNT; i++) {
        const t = (link.phase + i / PARTICLE_COUNT + t0) % 1
        link.curve.getPointAt(t, this.tmpVec)
        const o = i * 3
        arr[o] = this.tmpVec.x
        arr[o + 1] = this.tmpVec.y
        arr[o + 2] = this.tmpVec.z
      }
      link.positionAttr.needsUpdate = true
      // 튜브는 천천히 숨쉬듯 — 정적인 선보다 "살아있는 배관"으로 읽힌다
      const breathe = 0.34 + 0.12 * Math.sin(this.flowTime * 2.4 + link.phase * 9)
      link.tube.material.opacity = (0.34 + breathe) * fade
      link.glow.material.opacity = (0.08 + breathe * 0.18) * fade
      link.points.material.opacity = 0.95 * fade
    }
  }

  private animateSelection(dt: number) {
    if (!this.selectionMarker.visible) return
    this.selectionMarker.rotation.y += dt * 0.9
    const pulse = 1 + Math.sin(this.flowTime * 3.2) * 0.04
    this.selectionMarker.scale.setScalar(pulse)
  }

  private updateResetTween(dt: number) {
    if (!this.resetTween) return
    const tween = this.resetTween
    tween.t = Math.min(1, tween.t + dt / 0.55)
    const eased = 1 - Math.pow(1 - tween.t, 3)
    this.camera.position.lerpVectors(tween.from, HOME_POSITION, eased)
    this.controls.target.lerpVectors(tween.fromTarget, HOME_TARGET, eased)
    if (tween.t >= 1) this.resetTween = null
  }

  private render() {
    // autoReset=false 이므로 프레임 시작 시 직접 리셋 (bloom 다중 패스 합산)
    this.renderer.info.reset()
    if (this.composer && this.bloomEnabled && this.bloomPass) {
      this.composer.render()
      return
    }
    this.renderer.render(this.scene, this.camera)
  }

  private sampleStats(dt: number) {
    this.statFrames += 1
    this.statElapsed += dt
    if (this.statElapsed < 0.5) return
    this.fps = this.statFrames / this.statElapsed
    this.statFrames = 0
    this.statElapsed = 0

    // ---- 자동 품질 강등 ----
    if (this.fps < 42) this.lowFpsWindows += 1
    else this.lowFpsWindows = Math.max(0, this.lowFpsWindows - 1)

    if (this.lowFpsWindows >= 4) {
      this.lowFpsWindows = 0
      this.degraded = true
      const dpr = this.renderer.getPixelRatio()
      if (dpr > 1) {
        this.renderer.setPixelRatio(1)
        this.resize()
      } else if (this.bloomEnabled) {
        this.setBloom(false)
      }
    }

    this.options.onStats?.({
      fps: this.fps,
      drawCalls: this.renderer.info.render.calls,
      triangles: this.renderer.info.render.triangles,
      bloom: this.bloomEnabled,
      degraded: this.degraded,
    })
  }

  // ==================================================================
  // 후처리 / 리사이즈
  // ==================================================================

  private ensureComposer() {
    if (this.composer) return
    const width = Math.max(1, this.container.clientWidth)
    const height = Math.max(1, this.container.clientHeight)
    const composer = new EffectComposer(this.renderer)
    composer.setPixelRatio(this.renderer.getPixelRatio())
    composer.setSize(width, height)
    composer.addPass(new RenderPass(this.scene, this.camera))
    // strength/radius/threshold — 어두운 씬에서 발광부만 번지도록 낮게 잡는다.
    const bloom = new UnrealBloomPass(new THREE.Vector2(width, height), 0.4, 0.34, 0.42)
    composer.addPass(bloom)
    composer.addPass(new OutputPass())
    this.composer = composer
    this.bloomPass = bloom
  }

  private resize() {
    if (this.disposed) return
    const width = this.container.clientWidth
    const height = this.container.clientHeight
    if (width === 0 || height === 0) return
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, this.maxDpr))
    this.renderer.setSize(width, height, true)
    this.camera.aspect = width / height
    this.camera.updateProjectionMatrix()
    if (this.composer) {
      this.composer.setPixelRatio(this.renderer.getPixelRatio())
      this.composer.setSize(width, height)
    }
  }

  // ==================================================================
  // 포인터 / 픽킹
  // ==================================================================

  private toNdc(event: PointerEvent) {
    const rect = this.canvas.getBoundingClientRect()
    this.pointer.set(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1,
    )
    return rect
  }

  /** 가장 가까운 기기 박스의 id. 없으면 null. (라벨 스프라이트는 픽킹 대상에서 제외) */
  private pick(event: PointerEvent): number | null {
    this.toNdc(event)
    this.raycaster.setFromCamera(this.pointer, this.camera)
    // 박스 메시만 대상 — 스프라이트/링이 앞을 가려도 클릭이 새지 않는다.
    for (const node of this.nodes.values()) {
      node.mesh.updateMatrixWorld()
    }
    const meshes = [...this.nodes.values()].map((n) => n.mesh)
    const hits = this.raycaster.intersectObjects(meshes, false)
    const first = hits[0]
    if (!first) return null
    const id = first.object.userData.deviceId
    return typeof id === 'number' ? id : null
  }

  private onPointerDown = (event: PointerEvent) => {
    this.pointerDown = { x: event.clientX, y: event.clientY, id: event.pointerId, dragged: false }
  }

  private onPointerMove = (event: PointerEvent) => {
    if (this.pointerDown) {
      const dx = event.clientX - this.pointerDown.x
      const dy = event.clientY - this.pointerDown.y
      if (dx * dx + dy * dy > HOVER_DRAG_THRESHOLD_PX * HOVER_DRAG_THRESHOLD_PX) {
        this.pointerDown.dragged = true
      }
      return
    }
    const id = this.pick(event)
    if (id === this.hoverId) return
    this.hoverId = id
    this.canvas.style.cursor = id == null ? 'grab' : 'pointer'
  }

  private onPointerUp = (event: PointerEvent) => {
    const down = this.pointerDown
    this.pointerDown = null
    // 드래그(오빗 회전)와 클릭을 구분 — 6px 이상 움직였으면 선택하지 않는다.
    if (!down || down.dragged) return
    const id = this.pick(event)
    this.options.onSelect?.(id)
  }

  private onPointerCancel = () => {
    this.pointerDown = null
  }

  private onPointerLeave = () => {
    this.pointerDown = null
    if (this.hoverId !== null) {
      this.hoverId = null
      this.canvas.style.cursor = 'grab'
    }
  }

  private onContextMenu = (event: MouseEvent) => {
    event.preventDefault()
  }

  private onContextLost = (event: Event) => {
    event.preventDefault()
    this.options.onError?.('WebGL 컨텍스트가 유실되었습니다. 뷰를 다시 열어주세요.')
  }

  // ==================================================================
  // 디버그 스냅샷 (E2E / 개발용)
  // ==================================================================

  getDebugState(): TwinDebugState {
    const rect = this.canvas.getBoundingClientRect()
    const devices: TwinDebugDevice[] = []
    for (const node of this.nodes.values()) {
      this.tmpVec.copy(node.group.position)
      this.tmpVec.y += BOX_SIZE + 0.6
      this.tmpVec.project(this.camera)
      const visible = this.tmpVec.z < 1
      devices.push({
        id: node.id,
        name: node.labelName.textContent ?? '',
        status: node.status,
        color: `#${node.mesh.material.emissive.getHexString()}`,
        online: node.online,
        alarms: node.alarms,
        screen: visible
          ? {
              x: (this.tmpVec.x * 0.5 + 0.5) * rect.width,
              y: (-this.tmpVec.y * 0.5 + 0.5) * rect.height,
            }
          : null,
      })
    }
    return {
      ready: true,
      deviceCount: this.nodes.size,
      relationCount: [...this.links.values()].filter((l) => l.active).length,
      selectedId: this.selectedId,
      bloom: this.bloomEnabled,
      fps: Math.round(this.fps * 10) / 10,
      drawCalls: this.renderer.info.render.calls,
      triangles: this.renderer.info.render.triangles,
      reducedMotion: this.reducedMotion,
      devices,
    }
  }

  // ==================================================================
  // 해제
  // ==================================================================

  private disposeNode(node: DeviceNode) {
    node.mesh.material.dispose()
    node.ring.material.dispose()
    node.lamp.material.dispose()
    node.halo.material.dispose()
    node.labelEl.remove()
  }

  dispose() {
    if (this.disposed) return
    this.disposed = true
    cancelAnimationFrame(this.rafId)

    this.resizeObserver.disconnect()
    this.canvas.removeEventListener('pointerdown', this.onPointerDown)
    this.canvas.removeEventListener('pointermove', this.onPointerMove)
    this.canvas.removeEventListener('pointerup', this.onPointerUp)
    this.canvas.removeEventListener('pointercancel', this.onPointerCancel)
    this.canvas.removeEventListener('pointerleave', this.onPointerLeave)
    this.canvas.removeEventListener('contextmenu', this.onContextMenu)
    this.canvas.removeEventListener('webglcontextlost', this.onContextLost)
    this.controls.dispose()

    for (const [, link] of this.links) {
      link.tube.geometry.dispose()
      link.tube.material.dispose()
      link.glow.geometry.dispose()
      link.glow.material.dispose()
      link.points.geometry.dispose()
      link.points.material.dispose()
    }
    this.links.clear()

    for (const [, node] of this.nodes) this.disposeNode(node)
    this.nodes.clear()

    // 씬에 남은 지오메트리/머티리얼/텍스처 일괄 해제 (환경 오브젝트 포함)
    this.scene.traverse((obj) => {
      const mesh = obj as THREE.Mesh
      if (mesh.geometry) mesh.geometry.dispose()
      const material = (mesh as { material?: THREE.Material | THREE.Material[] }).material
      if (Array.isArray(material)) {
        for (const mat of material) disposeMaterial(mat)
      } else if (material) {
        disposeMaterial(material)
      }
    })
    this.scene.clear()

    // 공유 자원
    this.boxGeometry.dispose()
    this.edgesGeometry.dispose()
    this.plinthGeometry.dispose()
    this.ringGeometry.dispose()
    this.lampGeometry.dispose()
    this.edgeMaterial.dispose()
    this.plinthMaterial.dispose()
    this.glowTexture.dispose()
    this.dotTexture.dispose()
    this.lightPoolTexture.dispose()

    this.composer?.dispose()
    this.composer = null
    this.bloomPass = null

    this.renderer.dispose()
    // 컨텍스트를 명시적으로 반납 — 탭을 반복 전환해도 컨텍스트 한도에 걸리지 않게.
    this.renderer.forceContextLoss()
    this.labelLayer.remove()
    this.canvas.remove()
  }
}

function disposeMaterial(material: THREE.Material) {
  const withMap = material as THREE.Material & { map?: THREE.Texture | null }
  withMap.map?.dispose()
  material.dispose()
}

/** 라벨 강조색 — 오프라인이면 회색, 아니면 상태색. */
function deviceOnlineAccent(node: DeviceNode, status: TwinStatus): string {
  if (!node.online) return TWIN_PALETTE.offline
  return STATUS_HEX[status]
}
