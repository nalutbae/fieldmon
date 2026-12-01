/**
 * loadModel — GLB(glTF 2.0) 모델 불러오기.
 *
 *   import pumpUrl from './assets/pump.glb?url'      // Vite 가 해시 붙은 파일로 내보낸다
 *   const pump = await loadModel(pumpUrl, { signal: ctx.signal })
 *   stage.scene.add(pump.root)
 *   console.table(pump.nodes())                      // 바인딩 표에 쓸 노드 이름 확인
 *
 * - 같은 URL 은 한 번만 내려받고 파싱한다 (탭을 다시 열어도 빠름). 꺼낼 때마다 복제본을 준다.
 * - meshopt 압축(gltfpack -c) 모델을 그대로 읽는다. Draco 는 디코더 파일 배포가 필요해 기본으로 쓰지 않는다.
 * - CAD 를 Z-up·mm 그대로 내보냈다면 zUp·scale 로 맞춘다 (가능하면 내보낼 때 Y-up·m 로 맞추는 것이 원칙).
 */
import * as THREE from 'three'
import { GLTFLoader, type GLTF } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js'

export interface ModelOptions {
  /** 모델 단위 → m 배율 (mm 로 내보냈으면 0.001) */
  scale?: number
  /** Z-up 으로 내보낸 모델이면 true → Y-up 으로 세운다 */
  zUp?: boolean
  /** 최저점을 y = 0 (바닥)에 맞춘다 */
  groundAlign?: boolean
  /** 그림자 주고받기 */
  shadows?: boolean
  signal?: AbortSignal
}

export interface LoadedModel {
  /** 장면에 올릴 그룹 (단위·축 보정이 들어 있다) */
  root: THREE.Group
  /** 이름으로 노드 찾기 — 없으면 오류 (바인딩 오타를 빨리 찾게) */
  node(name: string): THREE.Object3D
  /** 모든 노드 이름 */
  nodes(): string[]
  /** 모델에 들어 있는 애니메이션 클립 */
  animations: THREE.AnimationClip[]
}

const cache = new Map<string, Promise<GLTF>>()
let loader: GLTFLoader | null = null

export async function loadModel(url: string, opts: ModelOptions = {}): Promise<LoadedModel> {
  loader ??= new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
  let p = cache.get(url)
  if (!p) {
    p = loader.loadAsync(url)
    cache.set(url, p)
    p.catch(() => cache.delete(url))
  }
  const gltf = await p
  if (opts.signal?.aborted) throw new DOMException('aborted', 'AbortError')

  const model = gltf.scene.clone(true)
  const root = new THREE.Group()
  root.name = `model:${url.split('/').pop()}`
  const holder = new THREE.Group()
  if (opts.zUp) holder.rotation.x = -Math.PI / 2
  holder.scale.setScalar(opts.scale ?? 1)
  holder.add(model)
  root.add(holder)
  if (opts.groundAlign) {
    root.updateMatrixWorld(true)
    const box = new THREE.Box3().setFromObject(root)
    if (!box.isEmpty()) holder.position.y -= box.min.y
  }
  if (opts.shadows)
    root.traverse((o) => {
      if ((o as THREE.Mesh).isMesh) o.castShadow = o.receiveShadow = true
    })

  return {
    root,
    node(name) {
      const o = model.getObjectByName(name)
      if (!o) throw new Error(`모델 ${url} 에 노드 "${name}" 이 없습니다`)
      return o
    },
    nodes() {
      const out: string[] = []
      model.traverse((o) => o.name && out.push(o.name))
      return out
    },
    animations: gltf.animations,
  }
}
