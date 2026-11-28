import { AlertTriangle, Clock, Tag as TagIcon, Unlink } from 'lucide-react'
import type { TagLive, TagRecord } from '../../types'
import { ALARM_TONE, QUALITY_TONE, formatTagValue } from '../../lib/tags'

/**
 * 태그 목록 (Tab "Tags" 좌측 패널).
 *
 * 목록은 REST 정의(`TagRecord`)를 쓰고, **현재값·알람은 WS 스냅샷**
 * (`TagLive`)에서 가져와 덮어쓴다 — REST 응답의 value 는 조회 시점 스냅샷이라
 * 0.3초마다 갱신되는 WS 값보다 항상 낡다.
 */
export function TagList({
  tags,
  liveById,
  selectedId,
  onSelect,
}: {
  tags: TagRecord[]
  liveById: Map<number, TagLive>
  selectedId: number | null
  onSelect: (id: number) => void
}) {
  if (tags.length === 0) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-2 py-16 text-center">
        <TagIcon size={22} className="text-slate-700" />
        <span className="text-[12px] text-slate-600">등록된 태그가 없습니다</span>
        <span className="max-w-[220px] text-[10px] leading-relaxed text-slate-700">
          계측 포인트에 이름을 붙여 태그를 만들면 값·알람·이력을 한곳에서 볼 수 있습니다.
        </span>
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-1">
      {tags.map((tag) => {
        const live = liveById.get(tag.id)
        const value = live ? live.value : tag.value
        const alarm = live ? live.alarm : tag.alarm
        const quality = live ? live.quality : tag.quality
        const tone = ALARM_TONE[alarm]
        const selected = selectedId === tag.id

        return (
          <button
            key={tag.id}
            type="button"
            onClick={() => onSelect(tag.id)}
            aria-current={selected ? 'true' : undefined}
            className={`flex w-full items-center gap-2 rounded border px-2.5 py-2 text-left transition-colors ${
              selected
                ? 'border-cyan-600/60 bg-cyan-500/10'
                : 'border-transparent hover:border-fm-line hover:bg-fm-panel-2/60'
            }`}
          >
            {/* 색상 + 알람 점 */}
            <span
              className="h-6 w-1 shrink-0 rounded-full"
              style={{ backgroundColor: tag.color }}
              title={`태그 색상 ${tag.color}`}
            />

            <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${tone.dot}`} aria-hidden="true" />

            {/* 이름 + 설명 */}
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[12px] font-medium text-slate-200">{tag.name}</span>
              <span className="block truncate text-[10px] text-slate-600">
                {tag.group_name ?? '그룹 없음'}
                {tag.enabled ? '' : ' · 비활성'}
              </span>
            </span>

            {/* 현재값 */}
            <span className="shrink-0 text-right">
              <span className={`block font-mono text-[12px] ${tone.text}`}>
                {formatTagValue(tag, value ?? null)}
              </span>
              <span className={`block text-[9px] ${QUALITY_TONE[quality]}`}>
                {quality === 'unbound' ? (
                  <span className="inline-flex items-center gap-0.5">
                    <Unlink size={8} /> 미연결
                  </span>
                ) : alarm === 'alarm' ? (
                  <span className="inline-flex items-center gap-0.5 text-red-400">
                    <AlertTriangle size={8} /> 경보
                  </span>
                ) : quality === 'stale' ? (
                  <span className="inline-flex items-center gap-0.5" title="소스 기기가 응답하지 않아 마지막 값을 표시 중">
                    <Clock size={8} /> 갱신 중단
                  </span>
                ) : (
                  ''
                )}
              </span>
            </span>
          </button>
        )
      })}
    </div>
  )
}
