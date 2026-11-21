import { create } from 'zustand'
import type { DatasetSummary } from './types'
import { getDatasets, loadDataset, useFieldMon } from './store'
import { useMapper } from './mapperStore'
import { useSettings } from './settingsStore'
import { useToast } from './toastStore'

/**
 * 데이터셋 프로파일 스토어 (Tab 5 · 데이터셋 패널).
 *
 * - `refresh()` — `GET /api/datasets` 로 프로파일 목록을 읽는다.
 * - `switchTo()` — `POST /api/db/load-dataset` 로 전환한다 (파괴적).
 *
 * 전환은 DB뿐 아니라 **서버 메모리 상태** (최신값·패킷 버퍼·관계 히스테리시스·
 * 카운터)와 시뮬레이터 파형 정의까지 갈아끼운다. 그래서 전환 후에는
 * WS 스냅샷을 기다리는 것만으로는 부족하다 — REST 로 읽어둔 캐시
 * (Tab2/3 기기 목록, Tab5 통계) 를 모두 다시 읽어야 한다.
 */

/** 전환 성공 토스트 문구. */
function successMessage(id: string, isBlank: boolean): string {
  if (isBlank) {
    return `${id} 데이터셋으로 전환했습니다. 기기를 직접 등록해 시작하세요.`
  }
  return `${id} 데이터셋으로 전환했습니다. 시뮬레이터를 켜서 값을 확인하세요.`
}

export interface DatasetState {
  /** 프로파일 목록 (현재 활성 프로파일은 `current: true`). */
  datasets: DatasetSummary[]
  /** 목록 조회 중인지 */
  loading: boolean
  /** 목록 조회 실패 메시지 */
  error: string | null
  /** 전환 진행 중인 프로파일 id (null = 유휴) */
  switching: string | null

  refresh: () => Promise<void>
  /**
   * 프로파일을 전환한다.
   *
   * 호출자는 반드시 확인 다이얼로그를 먼저 거쳐야 한다 (파괴적 작업).
   * 성공하면 관련 캐시를 모두 갱신하고 성공 토스트를 띄운다.
   * 실패하면 Error 를 던진다.
   */
  switchTo: (id: string) => Promise<void>
}

export const useDataset = create<DatasetState>((set, get) => ({
  datasets: [],
  loading: false,
  error: null,
  switching: null,

  refresh: async () => {
    set({ loading: true, error: null })
    try {
      const datasets = await getDatasets()
      set({ datasets, loading: false })
    } catch (err) {
      set({ loading: false, error: err instanceof Error ? err.message : String(err) })
    }
  },

  switchTo: async (id: string) => {
    set({ switching: id, error: null })
    try {
      await loadDataset(id)
    } catch (err) {
      // 실패하면 전환은 일어나지 않았다 — 목록은 그대로 두고 오류를 노출한다.
      const message = err instanceof Error ? err.message : String(err)
      set({ switching: null, error: message })
      useToast.getState().push(`데이터셋 전환에 실패했습니다: ${message}`, 'error')
      throw err
    }

    // 서버가 DB·메모리 상태를 갈아엎었으므로 화면 쪽 캐시도 전부 다시 읽는다.
    //  - WS 누적 패킷: 이전 데이터셋의 패킷이 남아 있으면 섞여 보인다
    //  - 선택 기기: id 는 재사용되지만 가리키는 기기가 바뀐다 → 선택 해제
    //  - Tab2/3 목록: REST 로 읽어둔 기기·포인트·관계가 이전 데이터셋 내용이다
    //  - Tab5 통계: telemetry_logs 건수·마지막 패킷 시각이 바뀐다
    useFieldMon.getState().clearPackets()
    useFieldMon.getState().selectDevice(null)
    await Promise.all([
      get().refresh(),
      useMapper.getState().refresh(),
      useSettings.getState().refresh(),
    ])

    set({ switching: null })
    useToast.getState().push(successMessage(id, id === 'blank'), 'success')
  },
}))
