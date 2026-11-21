import { useEffect, useState } from 'react'
import { AlertTriangle, ArrowRightLeft, Database, Layers, RefreshCw } from 'lucide-react'
import { useDataset } from '../../datasetStore'
import { Modal } from '../Modal'

/**
 * 데이터셋 프로파일 선택 패널 (Tab 5).
 *
 * `GET /api/datasets` 로 프로파일 목록을 읽어 카드형으로 보여준다.
 * 카드는 이름·설명·기기/포인트/관계 건수를 보여주고, 현재 활성 프로파일은
 * "현재 사용 중" 배지를 달고 전환 버튼을 비활성화한다.
 *
 * 전환은 파괴적 작업이다 — 텔레메트리 로그를 포함한 모든 데이터가 지워진다.
 * 그래서 반드시 확인 다이얼로그를 거쳐야 하고, `blank` 프로파일은
 * "완전 초기화 — 운영 시작용" 이라는 붉은 경고 스타일로 구분한다.
 */

/** blank 프로파일 — 기기/포인트/관계가 0건이라 위험도가 가장 높다. */
const BLANK_ID = 'blank'

export function DatasetPanel() {
  const datasets = useDataset((s) => s.datasets)
  const loading = useDataset((s) => s.loading)
  const error = useDataset((s) => s.error)
  const switching = useDataset((s) => s.switching)
  const refresh = useDataset((s) => s.refresh)
  const switchTo = useDataset((s) => s.switchTo)

  useEffect(() => {
    void refresh()
  }, [refresh])

  return (
    <section className="fm-panel flex min-h-0 flex-1 flex-col">
      <div className="fm-panel-header">
        <h2 className="flex items-center gap-2 text-xs font-semibold tracking-[0.12em] text-slate-400 uppercase">
          <Layers size={13} className="text-fm-violet" />
          Dataset Profiles
          <span className="rounded border border-violet-500/30 bg-violet-500/5 px-1.5 py-0.5 font-mono text-[9px] font-medium tracking-[0.14em] text-violet-300">
            {datasets.find((d) => d.current)?.id.toUpperCase() ?? '—'}
          </span>
        </h2>
        <button
          type="button"
          onClick={() => void refresh()}
          disabled={loading}
          title="데이터셋 목록 새로고침"
          className="flex items-center gap-1 rounded border border-fm-line bg-fm-panel-2 px-2 py-1 text-[10px] text-slate-300 transition-colors hover:border-slate-600 disabled:opacity-50"
        >
          <RefreshCw size={10} className={loading ? 'animate-spin' : ''} />
          새로고침
        </button>
      </div>

      <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto p-3">
        {error ? (
          <div className="flex items-start gap-1.5 rounded border border-red-900/70 bg-red-500/10 px-2.5 py-1.5 text-[11px] text-red-300">
            <AlertTriangle size={12} className="mt-0.5 shrink-0" />
            <span className="min-w-0 break-words">{error}</span>
          </div>
        ) : null}

        {/* xl 이상에서는 카드 4장을 한 줄로 — 패널 높이를 아껴 위쪽 그리드를
            침범하지 않게 한다. 그보다 좁으면 2열(또는 1열)로 접는다. */}
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-4">
          {datasets.length === 0 && !loading ? (
            <div className="col-span-full rounded border border-fm-line bg-fm-panel-2/40 px-3 py-6 text-center text-[11px] text-slate-600">
              데이터셋 목록을 불러오지 못했습니다.
            </div>
          ) : (
            datasets.map((ds) => (
              <DatasetCard
                key={ds.id}
                id={ds.id}
                name={ds.name}
                description={ds.description}
                devices={ds.devices}
                points={ds.points}
                relations={ds.relations}
                current={ds.current}
                busy={switching === ds.id}
                disabled={switching !== null}
                onSwitch={() => switchTo(ds.id)}
              />
            ))
          )}
        </div>

        <p className="text-[10px] leading-relaxed text-slate-600">
          전환하면 기기·포인트·관계와 <span className="text-red-300">텔레메트리 로그</span>가
          모두 삭제되고 선택한 프로파일로 다시 심어집니다. 되돌릴 수 없으니 먼저
          Tab 5 의 SQLite 백업을 받아두세요.
        </p>
      </div>
    </section>
  )
}

/**
 * 데이터셋 카드 한 장.
 *
 * 현재 활성 프로파일은 "현재 사용 중" 배지를 달고 전환 버튼을 비활성화한다.
 * `blank` 는 기기 0대·포인트 0개라 "완전 초기화 — 운영 시작용" 붉은 경고
 * 스타일로 다른 카드와 확실히 구분한다.
 */
function DatasetCard({
  id,
  name,
  description,
  devices,
  points,
  relations,
  current,
  busy,
  disabled,
  onSwitch,
}: {
  id: string
  name: string
  description: string
  devices: number
  points: number
  relations: number
  current: boolean
  busy: boolean
  disabled: boolean
  onSwitch: () => Promise<void>
}) {
  const blank = id === BLANK_ID
  const [confirmOpen, setConfirmOpen] = useState(false)

  return (
    <article
      className={`flex flex-col gap-2 rounded border p-2.5 transition-colors ${
        blank
          ? 'border-red-900/70 bg-red-500/5'
          : current
            ? 'border-emerald-500/40 bg-emerald-500/5'
            : 'border-fm-line bg-fm-panel-2/40 hover:border-slate-600'
      }`}
    >
      {/* 헤더 — 이름 + 배지 */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div
            className={`truncate text-[13px] font-semibold ${blank ? 'text-red-200' : 'text-slate-100'}`}
          >
            {name}
          </div>
          <div className="font-mono text-[9px] tracking-[0.1em] text-slate-600 uppercase">{id}</div>
        </div>
        {current ? (
          <span className="flex shrink-0 items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/10 px-1.5 py-0.5 text-[9px] font-semibold text-emerald-300">
            현재 사용 중
          </span>
        ) : null}
      </div>

      {/* 설명 */}
      <p
        className={`min-h-[30px] text-[10px] leading-relaxed ${
          blank ? 'text-red-300/80' : 'text-slate-500'
        }`}
      >
        {description}
      </p>

      {/* blank 경고 */}
      {blank ? (
        <div className="flex items-start gap-1.5 rounded border border-red-800/70 bg-red-500/10 px-2 py-1.5 text-[10px] leading-snug text-red-300">
          <AlertTriangle size={11} className="mt-0.5 shrink-0" />
          <span>완전 초기화 — 운영 시작용</span>
        </div>
      ) : null}

      {/* 건수 */}
      <dl className="grid grid-cols-3 gap-1 border-t border-fm-line-soft pt-2">
        <Count label="기기" value={devices} />
        <Count label="포인트" value={points} />
        <Count label="관계" value={relations} />
      </dl>

      {/* 전환 버튼 */}
      <button
        type="button"
        onClick={() => setConfirmOpen(true)}
        disabled={current || disabled}
        title={
          current
            ? '이미 사용 중인 데이터셋입니다'
            : '이 데이터셋으로 전환합니다 (현재 데이터가 모두 삭제됩니다)'
        }
        className={`mt-auto flex items-center justify-center gap-1.5 rounded border px-2 py-1.5 text-[11px] font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
          current
            ? 'border-emerald-500/30 bg-emerald-500/5 text-emerald-300/70'
            : blank
              ? 'border-red-700/60 bg-red-600/15 text-red-300 hover:bg-red-600/25'
              : 'border-cyan-600/60 bg-cyan-600/15 text-cyan-300 hover:bg-cyan-600/25'
        }`}
      >
        {busy ? (
          <>
            <RefreshCw size={11} className="animate-spin" />
            전환 중…
          </>
        ) : current ? (
          '사용 중인 데이터셋'
        ) : (
          <>
            <ArrowRightLeft size={11} />
            이 데이터셋으로 전환
          </>
        )}
      </button>

      {/* 전환 확인 다이얼로그 */}
      <Modal
        open={confirmOpen}
        title={`${name} 데이터셋으로 전환할까요?`}
        subtitle={`${id} · 기기 ${devices}대 / 포인트 ${points}개 / 관계 ${relations}건`}
        onClose={() => (busy ? undefined : setConfirmOpen(false))}
        width="max-w-md"
        footer={
          <>
            <button
              type="button"
              onClick={() => setConfirmOpen(false)}
              disabled={busy}
              className="rounded border border-fm-line bg-fm-panel-2 px-3 py-1.5 text-[12px] text-slate-300 transition-colors hover:border-slate-600 disabled:opacity-50"
            >
              취소
            </button>
            <button
              type="button"
              onClick={() => void confirmSwitch(onSwitch, setConfirmOpen, busy)}
              disabled={busy}
              className="rounded bg-red-600/80 px-3 py-1.5 text-[12px] font-semibold text-white transition-colors hover:bg-red-500 disabled:opacity-50"
            >
              {busy ? '전환 중…' : '전환'}
            </button>
          </>
        }
      >
        <div className="flex flex-col gap-2.5">
          <div className="flex items-start gap-2 rounded border border-red-900/60 bg-red-500/10 px-2.5 py-2 text-[11px] leading-relaxed text-red-200">
            <AlertTriangle size={13} className="mt-0.5 shrink-0" />
            <span>
              <span className="font-semibold text-red-300">
                현재 데이터(텔레메트리 로그 포함)가 모두 삭제됩니다.
              </span>{' '}
              계속할까요?
            </span>
          </div>
          <ul className="flex list-disc flex-col gap-1 pl-5 text-[11px] text-slate-400">
            <li>등록된 기기 {devices}대 및 데이터 포인트 {points}개</li>
            <li>데이터 상관관계 {relations}건</li>
            <li>수신 telemetry 로그 전체</li>
          </ul>
          {blank ? (
            <div className="flex items-start gap-2 rounded border border-red-800/70 bg-red-500/10 px-2.5 py-2 text-[11px] leading-relaxed text-red-300">
              <Database size={13} className="mt-0.5 shrink-0" />
              <span>
                빈 운영 상태로 시작합니다 — 기기 0대이므로 실제 장비를 직접 등록해야 값이
                들어옵니다.
              </span>
            </div>
          ) : null}
          <p className="text-[10px] text-slate-600">되돌릴 수 없습니다. 먼저 백업을 받아두세요.</p>
        </div>
      </Modal>
    </article>
  )
}

/** 건수 한 칸. */
function Count({ label, value }: { label: string; value: number }) {
  return (
    <div className="min-w-0">
      <dt className="truncate text-[9px] tracking-[0.1em] text-slate-600 uppercase">{label}</dt>
      <dd className="font-mono text-[13px] font-semibold text-slate-200">{value}</dd>
    </div>
  )
}

/**
 * 확인 실행.
 *
 * 실패하면 오류 메시지는 DatasetPanel 스토어의 `error` 로 surfaced 되므로
 * 다이얼로그는 열어두어 다시 시도할 수 있게 한다.
 */
async function confirmSwitch(
  onSwitch: () => Promise<void>,
  setConfirmOpen: (open: boolean) => void,
  busy: boolean,
) {
  if (busy) return
  try {
    await onSwitch()
    setConfirmOpen(false)
  } catch {
    // 오류는 스토어가 담고 있다 — 다이얼로그를 닫지 않는다.
  }
}
