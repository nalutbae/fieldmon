/**
 * Hello Twin — Quick Start 예제 (설명서 16장).
 * factory 데이터셋 + 내장 시뮬레이터만으로 동작한다.
 *
 *   1) 기기마다 상자 하나 — 위치 = fieldmon 3D 좌표, 색 = 기기 상태
 *   2) 냉각팬(국번 2) 날개 — '팬 RPM' 값으로 회전
 *   3) 상자 클릭 → fieldmon 기기 선택 (라이브 모니터·기기 매퍼와 공유), 선택되면 카메라 이동
 */
import * as THREE from 'three'
import type { TwinModule } from '../../types'
import { Spinner, TWIN_COLORS, createStage, deviceState, fmToWorld } from '../../runtime'

const helloTwin: TwinModule = {
  id: 'hello-twin',
  title: 'Hello Twin',
  version: '1.0.0',
  kind: 'telemetry',
  contract: 1,

  mount(ctx) {
    const stage = createStage(ctx.host, { camera: [17, 13, 12], target: [6, 0, -4] })
    const boxes = new Map<number, THREE.Mesh>()

    // ── 1) 스냅샷이 올 때마다: 처음 보는 기기는 상자를 만들고, 모든 상자의 색을 상태에 맞춘다
    const sync = () => {
      const { devices, relations } = ctx.data()
      for (const d of devices) {
        let box = boxes.get(d.id)
        if (!box) {
          box = new THREE.Mesh(new THREE.BoxGeometry(2.4, 1.6, 2.4), new THREE.MeshStandardMaterial({ roughness: 0.5 }))
          box.position.copy(fmToWorld(d.pos_x, d.pos_y, d.pos_z)).add(new THREE.Vector3(0, 0.8, 0))
          box.userData.deviceId = d.id // 클릭 → 기기 선택에 쓴다
          stage.scene.add(box)
          stage.label(box, d.name, [0, 1.1, 0])
          boxes.set(d.id, box)
        }
        const mat = box.material as THREE.MeshStandardMaterial
        mat.color.set(TWIN_COLORS[deviceState(d, relations)])
      }
    }
    sync()
    ctx.onData(sync)

    // ── 2) 냉각팬 날개 — 값은 300ms 마다 오지만 회전은 매 프레임 부드럽게
    const fan = new THREE.Group()
    for (let i = 0; i < 3; i++) {
      const arm = new THREE.Group()
      arm.rotation.y = (i * Math.PI * 2) / 3
      const blade = new THREE.Mesh(new THREE.BoxGeometry(1.8, 0.06, 0.34), new THREE.MeshStandardMaterial({ color: '#e2e8f0' }))
      blade.position.x = 0.9
      arm.add(blade)
      fan.add(arm)
    }
    stage.scene.add(fan)
    const spinner = new Spinner()
    stage.onFrame((dt) => {
      const fanDevice = ctx.device(2)
      if (fanDevice) fan.position.copy(fmToWorld(fanDevice.pos_x, fanDevice.pos_y, fanDevice.pos_z)).add(new THREE.Vector3(0, 1.7, 0))
      const rpm = ctx.sample([2, '팬 RPM'])
      // 값을 믿을 수 없으면(기기 오프라인·통신 끊김) 서서히 멈춘다
      const speed = rpm.stale ? 0 : (rpm.value ?? 0) * 0.01 // 880 rpm → 8.8 rad/s (눈에 보이는 속도로 줄임)
      fan.rotation.y = spinner.step(dt, speed)
    })

    // ── 3) 클릭 → 선택 (빈 곳 클릭 = 해제)
    stage.onClick((hit) => ctx.selectDevice(hit?.deviceId ?? null))

    return {
      dispose: () => stage.dispose(),
      resetView: () => stage.resetView(),
      focusDevice(id) {
        for (const [deviceId, box] of boxes) {
          const mat = box.material as THREE.MeshStandardMaterial
          mat.emissive.set(deviceId === id ? TWIN_COLORS.selected : '#000000')
          mat.emissiveIntensity = 0.45
        }
        const box = id == null ? undefined : boxes.get(id)
        if (box) stage.flyTo(box, 9)
      },
    }
  },
}

export default helloTwin
