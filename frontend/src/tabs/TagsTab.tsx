import { useCallback, useEffect, useMemo, useState } from 'react'
import { AlertTriangle, FolderPlus, Plus, RefreshCw, Search, Tag as TagIcon, Trash2 } from 'lucide-react'
import type { TagRecord } from '../types'
import { useFieldMon } from '../store'
import { useMapper } from '../mapperStore'
import { useTags } from '../tagStore'
import { TagList } from '../components/tags/TagList'
import { TagDetail } from '../components/tags/TagDetail'
import { TagFormModal } from '../components/tags/TagFormModal'
import { Modal } from '../components/Modal'
import { inputCls } from '../components/Form'

/**
 * Tab "Tags" — SCADA 스타일 태그.
 *
 * 좌측: 태그 목록 (검색 · 그룹 필터 · 추가)
 * 우측: 선택 태그 상세 (대형 현재값 · 단위 · 품질 · 알람 배지 · SVG 트렌드 ·
 *       min/max/avg/count · 수정/삭제)
 *
 * 현재값·알람은 WS 스냅샷(`useFieldMon.tagsLive`)에서 오고, 정의(임계값·
 * 바인딩)와 통계·이력은 REST 에서 온다.
 */
export function TagsTab() {
  const tags = useTags((s) => s.tags)
  const groups = useTags((s) => s.groups)
  const loading = useTags((s) => s.loading)
  const busy = useTags((s) => s.busy)
  const error = useTags((s) => s.error)
  const refresh = useTags((s) => s.refresh)
  const create = useTags((s) => s.create)
  const update = useTags((s) => s.update)
  const remove = useTags((s) => s.remove)
  const createGroup = useTags((s) => s.createGroup)
  const removeGroup = useTags((s) => s.removeGroup)

  // 포인트 선택용 기기·포인트 목록 (Tab2 매퍼 스토어와 공유).
  const devices = useMapper((s) => s.devices)
  const points = useMapper((s) => s.points)
  const refreshMapper = useMapper((s) => s.refresh)

  // WS 스냅샷의 실시간 태그 값.
  const tagsLive = useFieldMon((s) => s.tagsLive)

  const [query, setQuery] = useState('')
  const [groupFilter, setGroupFilter] = useState<string>('')
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [modal, setModal] = useState<{ open: boolean; tag: TagRecord | null }>({ open: false, tag: null })
  const [confirmDelete, setConfirmDelete] = useState<TagRecord | null>(null)
  const [confirmGroup, setConfirmGroup] = useState<{ id: number; name: string } | null>(null)
  const [groupModal, setGroupModal] = useState(false)
  const [groupName, setGroupName] = useState('')
  const [groupError, setGroupError] = useState<string | null>(null)

  useEffect(() => {
    void refresh()
    void refreshMapper()
  }, [refresh, refreshMapper])

  /** WS 실시간 값 → 태그 id 매핑. */
  const liveById = useMemo(() => new Map(tagsLive.map((t) => [t.id, t])), [tagsLive])

  /** 검색 + 그룹 필터 적용. */
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return tags.filter((t) => {
      if (groupFilter !== '' && String(t.group_id ?? '') !== groupFilter) return false
      if (q === '') return true
      return (
        t.name.toLowerCase().includes(q) ||
        (t.description ?? '').toLowerCase().includes(q) ||
        (t.point_name ?? '').toLowerCase().includes(q) ||
        (t.device_name ?? '').toLowerCase().includes(q)
      )
    })
  }, [tags, query, groupFilter])

  // 선택된 태그가 목록에서 사라지면(삭제·필터 변경) 선택을 해제한다.
  useEffect(() => {
    if (selectedId == null) return
    if (!tags.some((t) => t.id === selectedId)) setSelectedId(null)
  }, [tags, selectedId])

  const selected = selectedId != null ? tags.find((t) => t.id === selectedId) ?? null : null

  const handleCreate = useCallback(
    async (payload: Parameters<typeof create>[0]) => {
      // create() 는 새 태그의 id 를 돌려준다 → 생성 직후 그 태그를 선택한다.
      const createdId = await create(payload)
      setSelectedId(createdId)
    },
    [create],
  )

  const handleUpdate = useCallback(
    async (payload: Parameters<typeof update>[1]) => {
      if (!modal.tag) return
      await update(modal.tag.id, payload)
    },
    [modal.tag, update],
  )

  const runDelete = useCallback(async () => {
    if (!confirmDelete) return
    try {
      await remove(confirmDelete.id)
      if (selectedId === confirmDelete.id) setSelectedId(null)
    } catch {
      // 오류는 스토어가 노출한다.
    } finally {
      setConfirmDelete(null)
    }
  }, [confirmDelete, remove, selectedId])

  const runGroupDelete = useCallback(async () => {
    if (!confirmGroup) return
    try {
      await removeGroup(confirmGroup.id)
      if (groupFilter === String(confirmGroup.id)) setGroupFilter('')
    } catch {
      // 오류는 스토어가 노출한다.
    } finally {
      setConfirmGroup(null)
    }
  }, [confirmGroup, removeGroup, groupFilter])

  const handleCreateGroup = useCallback(async () => {
    if (groupName.trim() === '') {
      setGroupError('그룹 이름을 입력하세요')
      return
    }
    setGroupError(null)
    try {
      await createGroup({ name: groupName.trim() })
      setGroupName('')
      setGroupModal(false)
    } catch {
      // 오류는 스토어가 노출한다.
    }
  }, [groupName, createGroup])

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 p-3">
      {/* 상단 바 */}
      <div className="fm-panel flex flex-wrap items-center justify-between gap-3 px-3 py-2">
        <div className="flex items-center gap-3">
          <h1 className="flex items-center gap-2 text-sm font-semibold text-slate-100">
            <TagIcon size={14} className="text-cyan-400" />
            SCADA Tags
          </h1>
          <span className="text-[11px] text-slate-500">
            태그 {tags.length}개 · 그룹 {groups.length}개
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => void refresh()}
            disabled={loading}
            className="flex items-center gap-1 rounded border border-fm-line bg-fm-panel-2 px-2 py-1 text-[11px] text-slate-300 transition-colors hover:border-slate-600 disabled:opacity-50"
          >
            <RefreshCw size={11} className={loading ? 'animate-spin' : ''} />
            새로고침
          </button>
          <button
            type="button"
            onClick={() => setGroupModal(true)}
            className="flex items-center gap-1 rounded border border-fm-line bg-fm-panel-2 px-2 py-1 text-[11px] text-slate-300 transition-colors hover:border-slate-600"
          >
            <FolderPlus size={11} />
            그룹
          </button>
          <button
            type="button"
            onClick={() => setModal({ open: true, tag: null })}
            className="flex items-center gap-1 rounded border border-cyan-600/60 bg-cyan-500/10 px-2 py-1 text-[11px] text-cyan-300 transition-colors hover:bg-cyan-500/20"
          >
            <Plus size={11} />
            태그 추가
          </button>
        </div>
      </div>

      {(error || groupError) && (
        <div className="flex items-center gap-1.5 rounded border border-red-900/70 bg-red-500/10 px-2.5 py-1.5 text-[11px] text-red-300">
          <AlertTriangle size={12} />
          {groupError ?? error}
        </div>
      )}

      {/* 본문 — 좌측 목록 / 우측 상세 */}
      <div className="flex min-h-0 flex-1 gap-3">
        {/* 좌측 목록 */}
        <div className="fm-panel flex w-72 shrink-0 flex-col overflow-hidden">
          {/* 검색 + 그룹 필터 */}
          <div className="flex flex-col gap-2 border-b border-fm-line-soft p-2.5">
            <div className="relative">
              <Search size={11} className="absolute top-1/2 left-2 -translate-y-1/2 text-slate-600" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="태그 검색…"
                className={`${inputCls} pl-6`}
                aria-label="태그 검색"
              />
            </div>
            <div className="flex items-center gap-1.5">
              <select
                value={groupFilter}
                onChange={(e) => setGroupFilter(e.target.value)}
                className={inputCls}
                aria-label="그룹 필터"
              >
                <option value="">모든 그룹</option>
                {groups.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name} ({g.tag_count})
                  </option>
                ))}
              </select>
              {groupFilter !== '' ? (
                <button
                  type="button"
                  onClick={() => {
                    const g = groups.find((x) => String(x.id) === groupFilter)
                    if (g) setConfirmGroup({ id: g.id, name: g.name })
                  }}
                  title="현재 필터 그룹 삭제"
                  className="shrink-0 rounded border border-red-900/70 bg-red-500/10 p-1.5 text-red-300 transition-colors hover:bg-red-500/20"
                >
                  <Trash2 size={11} />
                </button>
              ) : null}
            </div>
          </div>

          {/* 목록 */}
          <div className="min-h-0 flex-1 overflow-y-auto p-1.5">
            <TagList tags={filtered} liveById={liveById} selectedId={selectedId} onSelect={setSelectedId} />
          </div>
        </div>

        {/* 우측 상세 */}
        <div className="fm-panel flex min-w-0 flex-1 flex-col overflow-hidden">
          {selected ? (
            <TagDetail
              tag={selected}
              live={liveById.get(selected.id)}
              onEdit={(tag) => setModal({ open: true, tag })}
              onDelete={(tag) => setConfirmDelete(tag)}
            />
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center gap-2 text-center">
              <TagIcon size={24} className="text-slate-700" />
              <span className="text-[12px] text-slate-600">좌측에서 태그를 선택하세요</span>
              <span className="max-w-[300px] text-[10px] leading-relaxed text-slate-700">
                태그는 계측 포인트에 이름을 붙여 관리하는 단위입니다. 현재값·품질·알람은
                실시간으로 갱신되고, 이력은 보관기간(기본 7일) 동안 쌓입니다.
              </span>
            </div>
          )}
        </div>
      </div>

      {/* 태그 추가/편집 모달 */}
      <TagFormModal
        open={modal.open}
        tag={modal.tag}
        groups={groups}
        devices={devices}
        points={points}
        allTags={tags}
        busy={busy}
        onClose={() => setModal({ open: false, tag: null })}
        onSubmit={modal.tag ? handleUpdate : handleCreate}
      />

      {/* 그룹 추가 모달 */}
      <Modal
        open={groupModal}
        title="태그 그룹 추가"
        subtitle="태그를 묶어 보기 위한 그룹입니다"
        onClose={() => setGroupModal(false)}
        width="max-w-sm"
        footer={
          <>
            <button
              type="button"
              onClick={() => setGroupModal(false)}
              disabled={busy}
              className="rounded border border-fm-line bg-fm-panel-2 px-3 py-1.5 text-[12px] text-slate-300 transition-colors hover:border-slate-600 disabled:opacity-50"
            >
              취소
            </button>
            <button
              type="button"
              onClick={() => void handleCreateGroup()}
              disabled={busy}
              className="rounded bg-cyan-600/80 px-3 py-1.5 text-[12px] font-semibold text-white transition-colors hover:bg-cyan-500 disabled:opacity-50"
            >
              {busy ? '저장 중…' : '추가'}
            </button>
          </>
        }
      >
        <div className="flex flex-col gap-2">
          <label className="flex flex-col gap-1">
            <span className="fm-label">
              그룹 이름<span className="ml-0.5 text-red-400">*</span>
            </span>
            <input
              value={groupName}
              onChange={(e) => {
                setGroupName(e.target.value)
                setGroupError(null)
              }}
              className={inputCls}
              placeholder="온도 계측"
              autoFocus
            />
          </label>
          {groupError ? <span className="text-[10px] text-red-400">{groupError}</span> : null}
        </div>
      </Modal>

      {/* 태그 삭제 확인 */}
      <Modal
        open={confirmDelete != null}
        title="태그 삭제"
        subtitle={confirmDelete?.name}
        onClose={() => setConfirmDelete(null)}
        width="max-w-md"
        footer={
          <>
            <button
              type="button"
              onClick={() => setConfirmDelete(null)}
              disabled={busy}
              className="rounded border border-fm-line bg-fm-panel-2 px-3 py-1.5 text-[12px] text-slate-300 transition-colors hover:border-slate-600 disabled:opacity-50"
            >
              취소
            </button>
            <button
              type="button"
              onClick={() => void runDelete()}
              disabled={busy}
              className="rounded bg-red-600/80 px-3 py-1.5 text-[12px] font-semibold text-white transition-colors hover:bg-red-500 disabled:opacity-50"
            >
              {busy ? '삭제 중…' : '삭제'}
            </button>
          </>
        }
      >
        <div className="flex flex-col gap-2.5">
          <div className="flex items-start gap-2 rounded border border-red-900/60 bg-red-500/10 px-2.5 py-2 text-[11px] leading-relaxed text-red-200">
            <AlertTriangle size={13} className="mt-0.5 shrink-0" />
            <span>
              <span className="font-semibold text-red-300">{confirmDelete?.name}</span> 태그와
              해당 태그의 이력 기록이 모두 삭제됩니다. 되돌릴 수 없습니다.
            </span>
          </div>
        </div>
      </Modal>

      {/* 그룹 삭제 확인 */}
      <Modal
        open={confirmGroup != null}
        title="태그 그룹 삭제"
        subtitle={confirmGroup?.name}
        onClose={() => setConfirmGroup(null)}
        width="max-w-md"
        footer={
          <>
            <button
              type="button"
              onClick={() => setConfirmGroup(null)}
              disabled={busy}
              className="rounded border border-fm-line bg-fm-panel-2 px-3 py-1.5 text-[12px] text-slate-300 transition-colors hover:border-slate-600 disabled:opacity-50"
            >
              취소
            </button>
            <button
              type="button"
              onClick={() => void runGroupDelete()}
              disabled={busy}
              className="rounded bg-red-600/80 px-3 py-1.5 text-[12px] font-semibold text-white transition-colors hover:bg-red-500 disabled:opacity-50"
            >
              {busy ? '삭제 중…' : '삭제'}
            </button>
          </>
        }
      >
        <div className="flex flex-col gap-2.5">
          <div className="flex items-start gap-2 rounded border border-amber-900/60 bg-amber-500/10 px-2.5 py-2 text-[11px] leading-relaxed text-amber-200">
            <AlertTriangle size={13} className="mt-0.5 shrink-0" />
            <span>
              그룹 <span className="font-semibold text-amber-300">{confirmGroup?.name}</span> 이(가)
              삭제됩니다. 그룹에 속한 <span className="font-semibold">태그는 삭제되지 않고</span>{' '}
              그룹 없음으로 바뀝니다.
            </span>
          </div>
        </div>
      </Modal>
    </div>
  )
}
