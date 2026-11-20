/**
 * DigitalTwinCanvas — three.js 씬을 React 생명주기에 묶는 얇은 래퍼.
 *
 * 이 컴포넌트는 "props → 씬 명령" 만 담당한다. 렌더링/자원 관리는 전부
 * TwinScene(vanilla three) 이 소유하므로, 나중에 GLTF 모델로 교체해도
 * React 쪽 계약(props)은 그대로 유지된다.
 */
import { useEffect, useRef, useState } from 'react'
import type { DataPointValue, Device, Relation } from '../../types'
import { TwinScene, type TwinStats } from './twinScene'

export interface DigitalTwinCanvasProps {
  devices: Device[]
  /** deviceId → 최신 측정값 목록 (스냅샷 기준) */
  latestValues: Map<number, DataPointValue[]>
  activeRelations: Relation[]
  onSelectDevice?: (deviceId: number | null) => void
  selectedDeviceId?: number | null
  bloom?: boolean
  autoRotate?: boolean
  /** 값이 증가할 때마다 카메라를 초기 시점으로 되돌린다 */
  resetSignal?: number
  onStats?: (stats: TwinStats) => void
  className?: string
}

const DEV_HANDLE = '__FIELDMON_TWIN__'

export function DigitalTwinCanvas({
  devices,
  latestValues,
  activeRelations,
  onSelectDevice,
  selectedDeviceId = null,
  bloom = true,
  autoRotate = false,
  resetSignal = 0,
  onStats,
  className,
}: DigitalTwinCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const sceneRef = useRef<TwinScene | null>(null)
  const [stats, setStats] = useState<TwinStats | null>(null)
  const [error, setError] = useState<string | null>(null)

  // 최신 콜백/옵션을 ref 로 붙잡아 씬을 재생성하지 않는다.
  const onSelectRef = useRef(onSelectDevice)
  const onStatsRef = useRef(onStats)
  const bloomRef = useRef(bloom)
  const autoRotateRef = useRef(autoRotate)
  const resetRef = useRef(resetSignal)

  useEffect(() => {
    onSelectRef.current = onSelectDevice
  }, [onSelectDevice])
  useEffect(() => {
    onStatsRef.current = onStats
  }, [onStats])
  useEffect(() => {
    bloomRef.current = bloom
  }, [bloom])
  useEffect(() => {
    autoRotateRef.current = autoRotate
  }, [autoRotate])

  // ---------- 씬 생성 / 해제 (한 번만) ----------
  useEffect(() => {
    const container = containerRef.current
    if (!container) return

    let scene: TwinScene | null = null
    let disposed = false
    try {
      scene = new TwinScene(container, {
        onSelect: (id) => onSelectRef.current?.(id),
        onStats: (s) => {
          onStatsRef.current?.(s)
          setStats(s)
        },
        onError: (message) => setError(message),
        bloom: bloomRef.current && !prefersReducedData(),
        autoRotate: autoRotateRef.current,
      })
      sceneRef.current = scene
    } catch (err) {
      // WebGL 미지원 / 컨텍스트 생성 실패 → 3D 없이도 화면은 살아 있게 폴백.
      // 마이크로태스크로 미뤄 mount effect 안의 동기 setState(연쇄 렌더)를 피한다.
      const message = err instanceof Error ? err.message : '3D 뷰를 초기화하지 못했습니다.'
      queueMicrotask(() => {
        if (!disposed) setError(message)
      })
      return () => {
        disposed = true
      }
    }

    const handle = {
      scene,
      state: () => scene?.getDebugState(),
      resetView: () => scene?.resetView(),
    }
    if (import.meta.env.DEV) {
      ;(window as unknown as Record<string, unknown>)[DEV_HANDLE] = handle
    }

    return () => {
      disposed = true
      if (import.meta.env.DEV) {
        const current = (window as unknown as Record<string, unknown>)[DEV_HANDLE]
        if (current === handle) delete (window as unknown as Record<string, unknown>)[DEV_HANDLE]
      }
      sceneRef.current = null
      scene?.dispose()
      scene = null
    }
  }, [])

  // ---------- 데이터 반영 (메시 재생성 없이 위치/색만) ----------
  useEffect(() => {
    sceneRef.current?.update(devices, latestValues, activeRelations)
  }, [devices, latestValues, activeRelations])

  // ---------- 선택 상태 ----------
  useEffect(() => {
    sceneRef.current?.setSelection(selectedDeviceId)
  }, [selectedDeviceId])

  // ---------- 품질/카메라 옵션 ----------
  useEffect(() => {
    sceneRef.current?.setBloom(bloom && !prefersReducedData())
  }, [bloom])

  useEffect(() => {
    sceneRef.current?.setAutoRotate(autoRotate)
  }, [autoRotate])

  useEffect(() => {
    if (resetSignal === resetRef.current) return
    resetRef.current = resetSignal
    sceneRef.current?.resetView()
  }, [resetSignal])

  const waiting = devices.length === 0

  return (
    <div className={`relative h-full w-full overflow-hidden ${className ?? ''}`}>
      {/* three.js 캔버스가 붙는 컨테이너 */}
      <div ref={containerRef} className="absolute inset-0" data-testid="twin-canvas-host" />

      {/* 조작 안내 */}
      {!error ? (
        <div className="pointer-events-none absolute top-3 left-3 flex flex-col gap-1">
          <span className="rounded border border-fm-line/70 bg-fm-bg/80 px-2 py-1 font-mono text-[10px] text-slate-500 backdrop-blur">
            드래그 회전 · 휠 줌 · 클릭 선택 · 우클릭 팬
          </span>
        </div>
      ) : null}

      {/* 성능 HUD — 60fps 예산 안에서 돌고 있는지 화면에서 바로 확인 */}
      {stats && !error ? (
        <div className="pointer-events-none absolute bottom-3 left-3 flex items-center gap-1.5 font-mono text-[10px]">
          <span
            className={`rounded border px-2 py-1 backdrop-blur ${
              stats.fps >= 55
                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                : stats.fps >= 40
                  ? 'border-amber-500/30 bg-amber-500/10 text-amber-300'
                  : 'border-red-500/30 bg-red-500/10 text-red-300'
            }`}
          >
            {stats.fps.toFixed(0)} FPS
          </span>
          <span className="rounded border border-fm-line/70 bg-fm-bg/80 px-2 py-1 text-slate-500 backdrop-blur">
            {stats.drawCalls} DRAWS · {(stats.triangles / 1000).toFixed(1)}k TRI
          </span>
          <span className="rounded border border-fm-line/70 bg-fm-bg/80 px-2 py-1 text-slate-500 backdrop-blur">
            BLOOM {stats.bloom ? 'ON' : 'OFF'}
            {stats.degraded ? ' · AUTO' : ''}
          </span>
        </div>
      ) : null}

      {/* 데이터 대기 */}
      {waiting && !error ? (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
          <div className="flex flex-col items-center gap-2 rounded-lg border border-fm-line bg-fm-panel/90 px-5 py-4 text-center">
            <span className="fm-led animate-pulse bg-amber-400" />
            <span className="text-xs font-medium text-slate-300">텔레메트리 스냅샷 대기 중</span>
            <span className="text-[10px] text-slate-500">
              백엔드(127.0.0.1:8710) 연결 후 기기 배치가 표시됩니다
            </span>
          </div>
        </div>
      ) : null}

      {/* WebGL 폴백 */}
      {error ? (
        <div className="absolute inset-0 flex items-center justify-center p-6">
          <div className="max-w-sm rounded-lg border border-red-500/30 bg-red-500/5 p-4 text-center">
            <p className="text-xs font-semibold text-red-300">3D 뷰를 사용할 수 없습니다</p>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-400">{error}</p>
            <p className="mt-2 text-[10px] text-slate-500">
              GPU 가속이 꺼져 있거나 WebGL2 를 지원하지 않는 브라우저입니다. 우측 패널의 기기
              목록에서 상세 정보를 계속 확인할 수 있습니다.
            </p>
          </div>
        </div>
      ) : null}
    </div>
  )
}

/** 세이브데이터/저전력 모드에서는 Bloom 을 기본으로 끈다 (대비는 유지, GPU 절약). */
function prefersReducedData(): boolean {
  const nav = navigator as Navigator & { connection?: { saveData?: boolean } }
  return nav.connection?.saveData === true
}
