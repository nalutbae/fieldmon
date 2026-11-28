import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  BellRing,
  FlaskConical,
  Pencil,
  Plus,
  RefreshCw,
  Trash2,
  Webhook,
  Zap,
} from 'lucide-react'
import type { AlarmAction, AlarmEvent, AlarmRule, AlarmRulePayload, TagRecord } from '../types'
import {
  createAlarmRule,
  deleteAlarmRule,
  getAlarmActions,
  getAlarmEvents,
  getAlarmRules,
  testAlarmRule,
  updateAlarmRule,
} from '../alarmsApi'
import { getTags } from '../tagsApi'
import { formatNumber } from '../lib/relations'
import { Modal } from '../components/Modal'
import { Field, FormActions, FormHint, inputCls } from '../components/Form'

const TRIGGER_LABEL: Record<string, string> = {
  alarm: '알람 진입 (→ alarm)',
  warning: '경고 이상 진입 (normal → warning/alarm)',
  recovered: '복귀 (→ normal)',
  any: '모든 전이',
}
const TRIGGERS = Object.keys(TRIGGER_LABEL) as Array<AlarmRule['trigger']>

const TRIGGER_BADGE: Record<string, string> = {
  alarm: 'text-red-300 border-red-500/40 bg-red-500/10',
  warning: 'text-amber-300 border-amber-500/40 bg-amber-500/10',
  recovered: 'text-emerald-300 border-emerald-500/40 bg-emerald-500/10',
  any: 'text-cyan-300 border-cyan-500/40 bg-cyan-500/10',
}

function alarmBadge(v: string) {
  const cls =
    v === 'alarm'
      ? 'text-red-300 border-red-500/40 bg-red-500/10'
      : v === 'warning'
        ? 'text-amber-300 border-amber-500/40 bg-amber-500/10'
        : 'text-emerald-300 border-emerald-500/40 bg-emerald-500/10'
  return (
    <span className={`inline-flex rounded border px-1.5 py-0.5 text-[10px] font-medium ${cls}`}>{v}</span>
  )
}

const fmtTs = (ts: string | null) => (ts ? ts.replace('T', ' ').slice(0, 19) : '—')

/**
 * Tab "알람 액션" — 파생/수동/포인트 태그의 알람 전이를 감지해
 * 웹훅 호출 또는 수동 태그 값 쓰기(인터락)를 수행하는 규칙을 관리한다.
 */
export function AlarmActionsTab() {
  const [rules, setRules] = useState<AlarmRule[]>([])
  const [events, setEvents] = useState<AlarmEvent[]>([])
  const [actions, setActions] = useState<AlarmAction[]>([])
  const [tags, setTags] = useState<TagRecord[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [modal, setModal] = useState<{ open: boolean; rule: AlarmRule | null }>({ open: false, rule: null })
  const [confirmDelete, setConfirmDelete] = useState<AlarmRule | null>(null)
  const [testResult, setTestResult] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [r, e, a, t] = await Promise.all([
        getAlarmRules(),
        getAlarmEvents(50),
        getAlarmActions(50),
        getTags(),
      ])
      setRules(r)
      setEvents(e)
      setActions(a)
      setTags(t)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
    const t = window.setInterval(() => void refresh(), 5000)
    return () => window.clearInterval(t)
  }, [refresh])

  const manualTags = useMemo(() => tags.filter((t) => t.source === 'manual'), [tags])

  const runTest = useCallback(async (rule: AlarmRule) => {
    setTestResult(null)
    try {
      const r = await testAlarmRule(rule.id)
      setTestResult(`[${rule.name}] ${r.result}`)
      await refresh()
    } catch (err) {
      setTestResult(`[${rule.name}] 실패: ${err instanceof Error ? err.message : String(err)}`)
    }
  }, [refresh])

  const toggleEnabled = useCallback(async (rule: AlarmRule) => {
    try {
      await updateAlarmRule(rule.id, { enabled: !rule.enabled })
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    }
  }, [refresh])

  const doDelete = useCallback(async () => {
    if (!confirmDelete) return
    try {
      await deleteAlarmRule(confirmDelete.id)
      setConfirmDelete(null)
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setConfirmDelete(null)
    }
  }, [confirmDelete, refresh])

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 overflow-y-auto p-3">
      {/* 상단 바 */}
      <div className="fm-panel flex flex-wrap items-center justify-between gap-3 px-3 py-2">
        <div className="flex items-center gap-3">
          <BellRing size={16} className="text-amber-400" />
          <h1 className="text-sm font-semibold text-slate-100">알람 액션</h1>
          <span className="text-[11px] text-slate-500">
            태그 알람 전이 감지 → 웹훅 / 수동 태그 쓰기 (인터락)
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void refresh()}
            className="rounded border border-fm-line bg-fm-panel-2 p-1.5 text-slate-400 transition-colors hover:text-slate-100"
            title="새로고침"
          >
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
          </button>
          <button
            type="button"
            onClick={() => setModal({ open: true, rule: null })}
            className="flex items-center gap-1 rounded border border-cyan-700/60 bg-cyan-600/20 px-2.5 py-1.5 text-[12px] font-medium text-cyan-300 transition-colors hover:bg-cyan-600/30"
          >
            <Plus size={13} /> 규칙 추가
          </button>
        </div>
      </div>

      {error ? (
        <div className="rounded border border-red-500/40 bg-red-500/10 px-3 py-2 text-[12px] text-red-300">
          {error}
        </div>
      ) : null}
      {testResult ? (
        <div className="rounded border border-cyan-500/30 bg-cyan-500/10 px-3 py-2 text-[12px] text-cyan-200">
          {testResult}
        </div>
      ) : null}

      {/* 규칙 목록 */}
      <div className="fm-panel">
        <div className="fm-panel-header">
          <h2 className="text-xs font-semibold uppercase tracking-[0.12em] text-slate-400">규칙 ({rules.length})</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[12px]">
            <thead>
              <tr className="border-b border-fm-line text-[10px] uppercase tracking-wider text-slate-500">
                <th className="px-3 py-2">활성</th>
                <th className="px-3 py-2">이름</th>
                <th className="px-3 py-2">소스 태그</th>
                <th className="px-3 py-2">트리거</th>
                <th className="px-3 py-2">액션</th>
                <th className="px-3 py-2">쿨다운</th>
                <th className="px-3 py-2">마지막 발화</th>
                <th className="px-3 py-2 text-right">조작</th>
              </tr>
            </thead>
            <tbody>
              {rules.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-3 py-6 text-center text-slate-600">
                    등록된 규칙이 없습니다. “규칙 추가”로 첫 규칙을 만들어 보세요.
                  </td>
                </tr>
              ) : (
                rules.map((r) => (
                  <tr key={r.id} className="border-b border-fm-line/60 align-top last:border-0">
                    <td className="px-3 py-2">
                      <button
                        type="button"
                        onClick={() => void toggleEnabled(r)}
                        title={r.enabled ? '비활성화' : '활성화'}
                        className={`h-5 w-9 rounded-full p-0.5 transition-colors ${r.enabled ? 'bg-emerald-600' : 'bg-slate-700'}`}
                      >
                        <span
                          className={`block h-4 w-4 rounded-full bg-white shadow transition-transform ${r.enabled ? 'translate-x-4' : ''}`}
                        />
                      </button>
                    </td>
                    <td className="px-3 py-2">
                      <div className="font-medium text-slate-200">{r.name}</div>
                      {r.description ? <div className="text-[10px] text-slate-500">{r.description}</div> : null}
                    </td>
                    <td className="px-3 py-2 text-slate-300">{r.tag_name ?? `#${r.tag_id}`}</td>
                    <td className="px-3 py-2">
                      <span className={`inline-flex rounded border px-1.5 py-0.5 text-[10px] ${TRIGGER_BADGE[r.trigger]}`}>
                        {r.trigger}
                      </span>
                    </td>
                    <td className="max-w-[220px] px-3 py-2 text-slate-300">
                      {r.action_type === 'webhook' ? (
                        <span className="flex items-center gap-1 break-all">
                          <Webhook size={12} className="shrink-0 text-slate-500" />
                          {r.action_target}
                        </span>
                      ) : (
                        <span className="flex items-center gap-1">
                          <Zap size={12} className="shrink-0 text-amber-400" />
                          태그 #{r.action_target} ← {r.action_payload ?? '1'}
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-slate-400">{r.cooldown_s}s</td>
                    <td className="px-3 py-2 text-[11px] text-slate-400">
                      <div>{fmtTs(r.last_fired_at)}</div>
                      {r.last_result ? (
                        <div className={r.last_result.startsWith('error') ? 'text-red-400' : 'text-emerald-400'}>
                          {r.last_result.slice(0, 60)}
                        </div>
                      ) : null}
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex items-center justify-end gap-1">
                        <button type="button" title="테스트 발화" onClick={() => void runTest(r)}
                          className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-cyan-300">
                          <FlaskConical size={14} />
                        </button>
                        <button type="button" title="수정" onClick={() => setModal({ open: true, rule: r })}
                          className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100">
                          <Pencil size={14} />
                        </button>
                        <button type="button" title="삭제" onClick={() => setConfirmDelete(r)}
                          className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-red-400">
                          <Trash2 size={14} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 xl:grid-cols-2">
        {/* 알람 이력 */}
        <div className="fm-panel flex min-h-0 flex-col">
          <div className="fm-panel-header">
            <h2 className="text-xs font-semibold uppercase tracking-[0.12em] text-slate-400">알람 이력</h2>
          </div>
          <div className="min-h-0 flex-1 overflow-auto">
            <table className="w-full text-left text-[11px]">
              <thead className="sticky top-0 bg-fm-panel">
                <tr className="text-[10px] uppercase tracking-wider text-slate-500">
                  <th className="px-3 py-2">시각</th>
                  <th className="px-3 py-2">태그</th>
                  <th className="px-3 py-2">전이</th>
                  <th className="px-3 py-2">값</th>
                </tr>
              </thead>
              <tbody>
                {events.length === 0 ? (
                  <tr><td colSpan={4} className="px-3 py-6 text-center text-slate-600">기록 없음</td></tr>
                ) : events.map((e) => (
                  <tr key={e.id} className="border-b border-fm-line/50">
                    <td className="px-3 py-1.5 text-slate-400">{e.ts.replace('T', ' ').slice(0, 19)}</td>
                    <td className="px-3 py-1.5 text-slate-300">{e.tag_name}</td>
                    <td className="px-3 py-1.5">
                      <span className="flex items-center gap-1">{alarmBadge(e.from_alarm)} → {alarmBadge(e.to_alarm)}</span>
                    </td>
                    <td className="px-3 py-1.5 text-slate-400">{e.value == null ? '—' : formatNumber(e.value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* 액션 이력 */}
        <div className="fm-panel flex min-h-0 flex-col">
          <div className="fm-panel-header">
            <h2 className="text-xs font-semibold uppercase tracking-[0.12em] text-slate-400">액션 이력</h2>
          </div>
          <div className="min-h-0 flex-1 overflow-auto">
            <table className="w-full text-left text-[11px]">
              <thead className="sticky top-0 bg-fm-panel">
                <tr className="text-[10px] uppercase tracking-wider text-slate-500">
                  <th className="px-3 py-2">시각</th>
                  <th className="px-3 py-2">규칙</th>
                  <th className="px-3 py-2">결과</th>
                </tr>
              </thead>
              <tbody>
                {actions.length === 0 ? (
                  <tr><td colSpan={3} className="px-3 py-6 text-center text-slate-600">기록 없음</td></tr>
                ) : actions.map((a) => (
                  <tr key={a.id} className="border-b border-fm-line/50">
                    <td className="px-3 py-1.5 text-slate-400">
                      {a.ts.replace('T', ' ').slice(0, 19)}{a.test ? <span className="ml-1 text-[10px] text-amber-400">(test)</span> : null}
                    </td>
                    <td className="px-3 py-1.5 text-slate-300">{a.rule_name}</td>
                    <td className={`px-3 py-1.5 ${a.result.startsWith('ok') ? 'text-emerald-400' : 'text-red-400'}`}>
                      {a.result}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* 규칙 추가/수정 모달 */}
      <RuleModal
        open={modal.open}
        rule={modal.rule}
        tags={tags}
        manualTags={manualTags}
        onClose={() => setModal({ open: false, rule: null })}
        onSaved={async () => {
          setModal({ open: false, rule: null })
          await refresh()
        }}
      />

      {/* 삭제 확인 */}
      <Modal open={confirmDelete !== null} title="규칙 삭제" onClose={() => setConfirmDelete(null)}
        footer={
          <FormActions onCancel={() => setConfirmDelete(null)} onSubmit={() => void doDelete()} submitLabel="삭제" danger />
        }>
        <p className="text-[13px] text-slate-300">
          규칙 <span className="font-semibold text-slate-100">{confirmDelete?.name}</span> 을(를) 삭제할까요?
          이력(이벤트/액션)은 보존됩니다.
        </p>
      </Modal>
    </div>
  )
}

function RuleModal({
  open,
  rule,
  tags,
  manualTags,
  onClose,
  onSaved,
}: {
  open: boolean
  rule: AlarmRule | null
  tags: TagRecord[]
  manualTags: TagRecord[]
  onClose: () => void
  onSaved: () => Promise<void>
}) {
  if (!open) return null
  return (
    <RuleForm
      key={rule?.id ?? 'new'}
      rule={rule}
      tags={tags}
      manualTags={manualTags}
      onClose={onClose}
      onSaved={onSaved}
    />
  )
}

function RuleForm({
  rule,
  tags,
  manualTags,
  onClose,
  onSaved,
}: {
  rule: AlarmRule | null
  tags: TagRecord[]
  manualTags: TagRecord[]
  onClose: () => void
  onSaved: () => Promise<void>
}) {
  const [name, setName] = useState(rule?.name ?? '')
  const [description, setDescription] = useState(rule?.description ?? '')
  const [tagId, setTagId] = useState<number | ''>(rule?.tag_id ?? '')
  const [trigger, setTrigger] = useState<AlarmRule['trigger']>(rule?.trigger ?? 'alarm')
  const [actionType, setActionType] = useState<AlarmRule['action_type']>(rule?.action_type ?? 'webhook')
  const [webhookUrl, setWebhookUrl] = useState(rule?.action_type === 'webhook' ? rule.action_target : '')
  const [setTagTarget, setSetTagTarget] = useState<string>(rule?.action_type === 'set_tag' ? rule.action_target : '')
  const [actionPayload, setActionPayload] = useState(rule?.action_payload ?? '1')
  const [cooldown, setCooldown] = useState<number>(rule?.cooldown_s ?? 60)
  const [enabled, setEnabled] = useState(rule?.enabled ?? true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async () => {
    setError(null)
    if (!name.trim()) return setError('규칙 이름을 입력하세요')
    if (tagId === '') return setError('소스 태그를 선택하세요')
    const action_target = actionType === 'webhook' ? webhookUrl.trim() : setTagTarget
    if (!action_target) return setError(actionType === 'webhook' ? '웹훅 URL을 입력하세요' : '대상 태그를 선택하세요')
    const payload: AlarmRulePayload = {
      name: name.trim(),
      description: description.trim(),
      enabled,
      tag_id: Number(tagId),
      trigger,
      action_type: actionType,
      action_target,
      action_payload: actionType === 'set_tag' ? actionPayload : null,
      cooldown_s: Number(cooldown) || 0,
    }
    setBusy(true)
    try {
      if (rule) await updateAlarmRule(rule.id, payload)
      else await createAlarmRule(payload)
      await onSaved()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setBusy(false)
    }
  }

  return (
    <Modal
      open
      title={rule ? '알람 규칙 수정' : '알람 규칙 추가'}
      subtitle="태그의 알람 전이를 감지해 웹훅 호출 또는 수동 태그 쓰기를 실행합니다"
      onClose={onClose}
      width="max-w-xl"
      footer={<FormActions onCancel={onClose} onSubmit={() => void submit()} busy={busy} submitLabel={rule ? '저장' : '추가'} />}
    >
      <div className="grid grid-cols-2 gap-3">
        <div className="col-span-2">
          <Field label="규칙 이름" required>
            <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} placeholder="예: 베어링 온도 고온 알람 → 라인 정지" autoFocus />
          </Field>
        </div>
        <div className="col-span-2">
          <Field label="설명">
            <input className={inputCls} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="선택 사항" />
          </Field>
        </div>
        <Field label="소스 태그" required>
          <select className={inputCls} value={tagId} onChange={(e) => setTagId(e.target.value === '' ? '' : Number(e.target.value))}>
            <option value="">선택…</option>
            {tags.map((t) => (
              <option key={t.id} value={t.id}>{t.name}{t.source === 'expression' ? ' (파생)' : t.source === 'manual' ? ' (수동)' : ''}</option>
            ))}
          </select>
        </Field>
        <Field label="트리거" required>
          <select className={inputCls} value={trigger} onChange={(e) => setTrigger(e.target.value as AlarmRule['trigger'])}>
            {TRIGGERS.map((t) => <option key={t} value={t}>{TRIGGER_LABEL[t]}</option>)}
          </select>
        </Field>
        <Field label="액션" required>
          <select className={inputCls} value={actionType} onChange={(e) => setActionType(e.target.value as AlarmRule['action_type'])}>
            <option value="webhook">webhook — HTTP POST</option>
            <option value="set_tag">set_tag — 수동 태그에 값 쓰기</option>
          </select>
        </Field>
        <Field label="쿨다운 (초)" hint="같은 규칙의 재발화를 억제합니다 (0 = 제한 없음)">
          <input type="number" min={0} className={inputCls} value={cooldown} onChange={(e) => setCooldown(Number(e.target.value))} />
        </Field>
        {actionType === 'webhook' ? (
          <div className="col-span-2">
            <Field label="웹훅 URL" required hint="http:// 또는 https:// · 5초 타임아웃 · JSON POST">
              <input className={inputCls} value={webhookUrl} onChange={(e) => setWebhookUrl(e.target.value)} placeholder="https://example.com/hook" />
            </Field>
          </div>
        ) : (
          <>
            <Field label="대상 태그 (수동)" required>
              <select className={inputCls} value={setTagTarget} onChange={(e) => setSetTagTarget(e.target.value)}>
                <option value="">선택…</option>
                {manualTags.filter((t) => t.id !== tagId).map((t) => (
                  <option key={t.id} value={t.id}>{t.name}</option>
                ))}
              </select>
            </Field>
            <Field label="쓸 값" hint="숫자 (예: 1 = 인터락 ON)">
              <input className={inputCls} value={actionPayload} onChange={(e) => setActionPayload(e.target.value)} placeholder="1" />
            </Field>
          </>
        )}
        <label className="col-span-2 flex items-center gap-2 text-[12px] text-slate-300">
          <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
          규칙 활성화
        </label>
        {error ? <p className="col-span-2 text-[12px] text-red-400">{error}</p> : null}
        <FormHint>
          페이로드 예시: {'{'}"event":"tag_alarm","rule":"...","tag":"...","from":"warning","to":"alarm","value":...{'}'}
        </FormHint>
      </div>
    </Modal>
  )
}
