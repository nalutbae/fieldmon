/**
 * 알람 액션(T3) API — 규칙 CRUD · 수동 테스트 발화 · 이벤트/액션 이력.
 */
import { request } from './store'
import type { AlarmAction, AlarmEvent, AlarmRule, AlarmRulePayload } from './types'

export const getAlarmRules = () =>
  request<{ rules: AlarmRule[] }>('/alarm-rules').then((r) => r.rules)

export const createAlarmRule = (body: AlarmRulePayload) =>
  request<AlarmRule>('/alarm-rules', { method: 'POST', body: JSON.stringify(body) })

export const updateAlarmRule = (id: number, body: Partial<AlarmRulePayload>) =>
  request<AlarmRule>(`/alarm-rules/${id}`, { method: 'PATCH', body: JSON.stringify(body) })

export const deleteAlarmRule = (id: number) =>
  request<{ ok: boolean }>(`/alarm-rules/${id}`, { method: 'DELETE' })

export const testAlarmRule = (id: number) =>
  request<{ ok: boolean; result: string }>(`/alarm-rules/${id}/test`, { method: 'POST' })

export const getAlarmEvents = (limit = 100, tagId?: number) =>
  request<{ events: AlarmEvent[] }>(
    `/alarm-events?limit=${limit}${tagId != null ? `&tag_id=${tagId}` : ''}`,
  ).then((r) => r.events)

export const getAlarmActions = (limit = 100, ruleId?: number) =>
  request<{ actions: AlarmAction[] }>(
    `/alarm-actions?limit=${limit}${ruleId != null ? `&rule_id=${ruleId}` : ''}`,
  ).then((r) => r.actions)
