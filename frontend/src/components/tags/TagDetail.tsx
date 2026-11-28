import { useEffect, useMemo, useState } from 'react'
import { Activity, AlertTriangle, Check, Pencil, RefreshCw, Send, Trash2 } from 'lucide-react'
import type { TagHistoryPoint, TagLive, TagRecord, TagStats } from '../../types'
import { getTagHistory, getTagStats, setManualTagValue } from '../../tagsApi'
import { ALARM_LABEL, ALARM_TONE, QUALITY_LABEL, QUALITY_TONE, describeSource, describeThresholds, formatTagValue } from '../../lib/tags'
import { TrendChart } from './TrendChart'

/** 통계 창 선택지 — 백엔드 ``?window=`` 와 같은 표기. */
const WINDOWS = [
  { label: '5분', value: '300s' },
  { label: '1시간', value: '3600s' },
  { label: '24시간', value: '86400s' },
] as const

/**
 * 태그 상세 패널 (Tab "Tags" 우측).
 *
 * 큰 현재값 + 단위 + 품질/알람 배지 + SVG 트렌드 + min/max/avg/count.
 * 현재값·알람은 WS 스냅샷에서, 통계·이력은 REST에서 가져온다.
 */
export function TagDetail({
  tag,
  live,
  onEdit,
  onDelete,
}: {
  tag: TagRecord
  live: TagLive | undefined
  onEdit: (tag: TagRecord) => void
  onDelete: (tag: TagRecord) => void
}) {
  const [windowIdx, setWindowIdx] = useState(1)
  const [stats, setStats] = useState<TagStats | null>(null)
  const [history, setHistory] = useState<TagHistoryPoint[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const win = WINDOWS[windowIdx]
  const value = live ? live.value : tag.value
  const alarm = live ? live.alarm : tag.alarm
  const quality = live ? live.quality : tag.quality
  const tone = ALARM_TONE[alarm]

  // 통계·이력 갱신 — 태그나 창이 바뀔 때만 다시 불러온다.
  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    Promise.all([
      getTagStats(tag.id, win.value),
      getTagHistory(tag.id, Math.ceil(Number(win.value.replace('s', '')) / 60)),
    ])
      .then(([s, h]) => {
        if (cancelled) return
        setStats(s)
        setHistory(h.points)
        setLoading(false)
      })
      .catch((err) => {
        if (cancelled) return
        setError(err instanceof Error ? err.message : String(err))
        setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [tag.id, win.value])

  const statItems = useMemo(
    () => [
      { label: '최소', value: stats?.min != null ? String(Number(stats.min.toFixed(3))) : '—' },
      { label: '최대', value: stats?.max != null ? String(Number(stats.max.toFixed(3))) : '—' },
      { label: '평균', value: stats?.avg != null ? String(Number(stats.avg.toFixed(3))) : '—' },
      { label: '건수', value: stats ? String(stats.count) : '—' },
    ],
    [stats],
  )

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3">
      {/* 헤더 — 이름 + 배지 + 액션 */}
      <div className="fm-panel flex flex-wrap items-start justify-between gap-3 px-3 py-2.5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-semibold text-slate-100">{tag.name}</h2>
            <span className={`rounded border px-1.5 py-0.5 text-[9px] font-semibold ${tone.chip}`}>
              {ALARM_LABEL[alarm]}
            </span>
            <span className={`text-[10px] ${QUALITY_TONE[quality]}`}>품질 {QUALITY_LABEL[quality]}</span>
            {!tag.enabled ? (
              <span className="rounded border border-fm-line px-1.5 py-0.5 text-[9px] text-slate-500">비활성</span>
            ) : null}
          </div>
          {tag.description ? (
            <p className="mt-1 text-[11px] text-slate-500">{tag.description}</p>
          ) : null}
          <p className="mt-0.5 font-mono text-[10px] text-slate-600">
            {describeSource(tag)} · {describeThresholds(tag)}
          </p>
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          <button
            type="button"
            onClick={() => onEdit(tag)}
            className="flex items-center gap-1 rounded border border-fm-line bg-fm-panel-2 px-2 py-1 text-[11px] text-slate-300 transition-colors hover:border-slate-600"
          >
            <Pencil size={11} /> 수정
          </button>
          <button
            type="button"
            onClick={() => onDelete(tag)}
            className="flex items-center gap-1 rounded border border-red-900/70 bg-red-500/10 px-2 py-1 text-[11px] text-red-300 transition-colors hover:bg-red-500/20"
          >
            <Trash2 size={11} /> 삭제
          </button>
        </div>
      </div>

      {tag.source === 'expression' && tag.expression ? (
        <div className="rounded border border-fm-line bg-fm-panel-2/50 px-3 py-2">
          <span className="fm-label">수식</span>
          <code className="mt-0.5 block break-all font-mono text-[11px] text-cyan-300">{tag.expression}</code>
          {tag.expression_error ? (
            <p className="mt-1 text-[10px] text-red-400">수식 오류: {tag.expression_error}</p>
          ) : null}
        </div>
      ) : null}

      {error ? (
        <div className="flex items-center gap-1.5 rounded border border-red-900/70 bg-red-500/10 px-2.5 py-1.5 text-[11px] text-red-300">
          <AlertTriangle size={12} /> {error}
        </div>
      ) : null}

      {tag.source === 'manual' ? <ManualValueForm key={tag.id} tag={tag} /> : null}

      {/* 대형 현재값 */}
      <div className="fm-panel flex flex-wrap items-end justify-between gap-4 px-4 py-3">
        <div>
          <span className="fm-label">현재값</span>
          <div className="mt-0.5 flex items-baseline gap-2">
            <span className={`font-mono text-4xl leading-none font-semibold tabular-nums ${tone.text}`}>
              {formatTagValue(tag, value ?? null)}
            </span>
            {tag.unit ? <span className="text-sm text-slate-500">{tag.unit}</span> : null}
          </div>
        </div>

        {/* 통계 4칸 */}
        <dl className="flex flex-wrap gap-4">
          {statItems.map((s) => (
            <div key={s.label} className="min-w-0">
              <dt className="fm-label">{s.label}</dt>
              <dd className="font-mono text-[15px] font-semibold text-slate-200 tabular-nums">{s.value}</dd>
            </div>
          ))}
        </dl>
      </div>

      {/* 트렌드 차트 */}
      <div className="fm-panel flex min-h-0 flex-col">
        <div className="fm-panel-header">
          <h3 className="flex items-center gap-2 text-xs font-semibold tracking-[0.12em] text-slate-400 uppercase">
            <Activity size={12} /> Trend
          </h3>
          <div className="flex items-center gap-1">
            {WINDOWS.map((w, i) => (
              <button
                key={w.value}
                type="button"
                onClick={() => setWindowIdx(i)}
                className={`rounded border px-2 py-0.5 text-[10px] transition-colors ${
                  i === windowIdx
                    ? 'border-cyan-600/60 bg-cyan-500/10 text-cyan-300'
                    : 'border-fm-line bg-fm-panel-2 text-slate-400 hover:border-slate-600'
                }`}
              >
                {w.label}
              </button>
            ))}
            {loading ? (
              <RefreshCw size={11} className="ml-1 animate-spin text-slate-600" />
            ) : null}
          </div>
        </div>
        <div className="p-3">
          <TrendChart
            points={history}
            warnHigh={tag.warn_high}
            warnLow={tag.warn_low}
            alarmHigh={tag.alarm_high}
            alarmLow={tag.alarm_low}
            color={tag.color}
          />
          <p className="mt-1.5 text-[10px] text-slate-600">
            이력 {history.length}건 · 창 {win.label} · 보존기간 7일 (FIELDMON_TAG_HISTORY_DAYS)
          </p>
        </div>
      </div>
    </div>
  )
}

/**
 * 수동 입력 태그의 "값 설정" — 사람이 넣는 값(설정값·인터락·검침값 등).
 * 저장하면 이력에 남고, 알람 판정과 이 태그를 참조하는 파생 태그가 즉시 갱신된다.
 */
function ManualValueForm({ tag }: { tag: TagRecord }) {
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [savedAt, setSavedAt] = useState<string | null>(null)

  const submit = async () => {
    const value = Number(draft)
    if (draft.trim() === '' || !Number.isFinite(value)) {
      setError('숫자를 입력하세요')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await setManualTagValue(tag.id, value)
      setSavedAt(new Date().toLocaleTimeString('ko-KR'))
      setDraft('')
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form
      className="fm-panel flex flex-wrap items-center gap-2 px-3 py-2"
      onSubmit={(e) => {
        e.preventDefault()
        void submit()
      }}
    >
      <span className="fm-label">값 설정</span>
      <input
        type="number"
        step="any"
        value={draft}
        onChange={(e) => {
          setDraft(e.target.value)
          setSavedAt(null)
        }}
        placeholder={tag.kind === 'digital' ? '0 또는 1' : '새 값'}
        aria-label="수동 태그 값"
        className="w-32 rounded border border-fm-line bg-fm-panel-2 px-2 py-1 font-mono text-[12px] text-slate-200 placeholder:text-slate-600 focus:border-cyan-600 focus:outline-none"
      />
      {tag.unit ? <span className="text-[11px] text-slate-500">{tag.unit}</span> : null}
      <button
        type="submit"
        disabled={busy}
        className="flex items-center gap-1 rounded bg-cyan-600/80 px-2.5 py-1 text-[11px] font-semibold text-white transition-colors hover:bg-cyan-500 disabled:opacity-50"
      >
        <Send size={11} /> {busy ? '적용 중…' : '적용'}
      </button>
      {savedAt ? (
        <span className="flex items-center gap-1 text-[10px] text-emerald-300">
          <Check size={11} /> {savedAt} 적용됨
        </span>
      ) : null}
      {error ? <span className="text-[10px] text-red-300">{error}</span> : null}
      <span className="w-full text-[10px] text-slate-600">
        수동 입력 태그 — 값은 이력에 남고, 알람 판정과 이 태그를 참조하는 파생 태그가 바로 갱신됩니다.
      </span>
    </form>
  )
}
