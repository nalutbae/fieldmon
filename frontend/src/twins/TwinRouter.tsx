/**
 * Digital Twin 탭 진입점 — 등록된 트윈 모듈과 기본 "기기 배치 뷰"(TwinTab) 사이를 고른다.
 * App.tsx 의 지연 로드 대상을 TwinTab → TwinRouter 로 바꾸면 적용된다.
 */
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Boxes, FlaskConical, Layers } from 'lucide-react'
import { useDataset } from '../datasetStore'
import { useFieldMon } from '../store'
import { TwinTab } from '../tabs/TwinTab'
import { findTwin, matchTwins } from './registry'
import { TwinHost } from './TwinHost'

const GENERIC = 'generic'
const viewKey = (dataset: string | null) => `fm-twin-view:${dataset ?? '-'}`

function readView(dataset: string | null): string | null {
  try {
    return localStorage.getItem(viewKey(dataset))
  } catch {
    return null
  }
}
function writeView(dataset: string | null, view: string) {
  try {
    localStorage.setItem(viewKey(dataset), view)
  } catch {
    // 저장소를 못 쓰는 환경 — 이번 세션만 기억
  }
}

export function TwinRouter() {
  const datasets = useDataset((s) => s.datasets)
  const refreshDatasets = useDataset((s) => s.refresh)
  const devices = useFieldMon((s) => s.devices)
  const datasetId = datasets.find((d) => d.current)?.id ?? null

  useEffect(() => {
    if (useDataset.getState().datasets.length === 0) void refreshDatasets().catch(() => undefined)
  }, [refreshDatasets])

  // 등록부가 작아서 렌더마다 다시 골라도 비용이 없다
  const matches = matchTwins(datasetId, devices)

  const forced = useMemo(() => findTwin(new URLSearchParams(window.location.search).get('twin')), [])
  // 사용자가 고른 보기 — 데이터셋이 바뀌면 자동으로 무효가 된다
  const [picked, setPicked] = useState<{ dataset: string | null; id: string } | null>(null)
  const chosen = picked && picked.dataset === datasetId ? picked.id : null

  const options = forced && !matches.includes(forced) ? [forced, ...matches] : matches
  const stored = readView(datasetId)
  const storedValid = stored === GENERIC || options.some((m) => m.id === stored)
  const view =
    chosen ??
    (forced ? forced.id : null) ??
    (storedValid ? stored : null) ??
    matches.find((m) => !m.example)?.id ??
    GENERIC
  const current = view === GENERIC ? undefined : options.find((m) => m.id === view)

  const choose = (id: string) => {
    setPicked({ dataset: datasetId, id })
    writeView(datasetId, id)
  }

  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="twin-router">
      {options.length > 0 ? (
        <nav
          className="flex shrink-0 flex-wrap items-center gap-1.5 border-b border-fm-line bg-fm-panel/60 px-3 py-1.5"
          aria-label="트윈 보기 전환"
        >
          <span className="mr-1 flex items-center gap-1 text-[10px] tracking-[0.12em] text-slate-500 uppercase">
            <Layers size={12} /> 보기
          </span>
          <ViewButton active={!current} onClick={() => choose(GENERIC)} testId="twin-view-generic">
            <Boxes size={12} /> 기기 배치 뷰
          </ViewButton>
          {options.map((m) => (
            <ViewButton key={m.id} active={current?.id === m.id} onClick={() => choose(m.id)} testId={`twin-view-${m.id}`} title={m.description}>
              {m.example ? <FlaskConical size={12} /> : null}
              {m.title}
              {m.example ? <span className="text-[9px] text-slate-500">예제</span> : null}
            </ViewButton>
          ))}
          {current?.description ? <span className="ml-auto hidden truncate text-[10px] text-slate-500 md:inline">{current.description}</span> : null}
        </nav>
      ) : null}
      <div className="relative min-h-0 flex-1 overflow-hidden">
        {current ? <TwinHost key={current.id} registration={current} onFallback={() => choose(GENERIC)} /> : <TwinTab />}
      </div>
    </div>
  )
}

function ViewButton({
  active,
  onClick,
  children,
  testId,
  title,
}: {
  active: boolean
  onClick: () => void
  children: ReactNode
  testId: string
  title?: string
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={title}
      aria-pressed={active}
      data-testid={testId}
      className={`flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] transition-colors ${
        active
          ? 'border-fm-cyan/40 bg-fm-cyan/10 text-cyan-300'
          : 'border-fm-line bg-fm-panel text-slate-400 hover:border-slate-600 hover:text-slate-200'
      }`}
    >
      {children}
    </button>
  )
}
