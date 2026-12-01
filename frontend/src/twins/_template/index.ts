/**
 * 트윈 모듈 템플릿 — 새 프로젝트는 이 폴더를 복사해서 시작한다 (설명서 18·19장, 설비 트윈은 17장).
 *
 *   cp -r src/twins/_template src/twins/my-plant
 *   1) 아래 TODO 를 채운다 (id·title·카메라)
 *   2) layout.ts 의 MACHINES·BINDINGS 를 실제 설비·포인트로 바꾼다
 *   3) src/twins/registry.ts 에 등록한다:
 *        { id: 'my-plant', title: '우리 공장', datasets: ['my-plant'], load: () => import('./my-plant') }
 *
 * 규칙 요약 (자세히: AGENTS.md)
 *   - 화면은 ctx.host 안에만 그린다. 전역 CSS·document 이벤트 금지
 *   - 값은 ctx.sample([국번, '포인트 이름']) 으로만 읽는다 (DB id 금지)
 *   - 값을 그대로 대입하지 말고 다듬어서(Smoothed·bind) 움직인다. stale 이면 멈춤·회색
 *   - dispose() 에서 만든 것을 모두 정리한다
 */
import * as THREE from 'three'
import type { TwinModule } from '../types'
import { TWIN_COLORS, bind, createStage, deviceState, escapeHtml, type StageLabel } from '../runtime'
import { BINDINGS, MACHINES } from './layout'

const twin: TwinModule = {
  id: 'template', // TODO: 영문 소문자·하이픈 (registry 의 id 와 같게)
  title: '트윈 템플릿', // TODO
  version: '0.1.0',
  kind: 'telemetry',
  contract: 1,

  async mount(ctx) {
    // TODO: 설비 전체가 보이는 시점으로
    const stage = createStage(ctx.host, { camera: [10, 9, 12], target: [0, 0.5, 0] })
    const plant = new THREE.Group()
    stage.scene.add(plant)

    // ── 모델 배치 (GLB 를 쓰면 loadModel(url, { signal: ctx.signal }) 로 불러와 plant 에 추가)
    const nodes: { slave: number; group: THREE.Object3D; label: StageLabel }[] = []
    for (const m of MACHINES) {
      const group = m.build()
      group.position.set(m.at[0], 0, m.at[1])
      plant.add(group)
      nodes.push({ slave: m.slave, group, label: stage.label(group, '', [0, m.labelY, 0]) })
    }

    // ── 값 → 움직임
    const bindings = bind(ctx, plant, BINDINGS)
    stage.onFrame((dt, t) => bindings.update(dt, t))

    // ── 스냅샷마다: 기기 id 연결·라벨
    const sync = () => {
      const { relations } = ctx.data()
      for (const n of nodes) {
        const d = ctx.device(n.slave)
        n.group.userData.deviceId = d?.id
        const color = TWIN_COLORS[deviceState(d, relations)]
        n.label.setHtml(`<span style="color:${color}">●</span> ${escapeHtml(d?.name ?? `국번 ${n.slave}`)}`)
      }
    }
    sync()
    ctx.onData(sync)

    // ── 3D 클릭 → fieldmon 선택
    stage.onClick((hit) => ctx.selectDevice(hit?.deviceId ?? null))

    return {
      focusDevice(id) {
        const n = nodes.find((x) => id != null && x.group.userData.deviceId === id)
        if (n) stage.flyTo(n.group)
      },
      resetView: () => stage.resetView(),
      dispose() {
        bindings.dispose()
        stage.dispose()
      },
    }
  },
}

export default twin
