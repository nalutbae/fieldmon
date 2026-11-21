/**
 * 태그(TAG) API — SCADA 스타일 태그.
 *
 * 리스트/단건/CRUD/통계/이력. WS 스냅샷의 실시간 값은 useFieldMon.tagsLive 에서 읽는다.
 *
 * 응답 형식 규약:
 * - `GET /api/tags`        → `{ tags: TagRecord[] }`
 * - `GET /api/tag-groups`  → `{ groups: TagGroup[] }`
 * - `POST /api/tags`       → `TagRecord` (단건)
 * - `PATCH /api/tags/{id}` → `TagRecord` (단건)
 * - `GET /api/tags/{id}/stats`   → `TagStats`
 * - `GET /api/tags/{id}/history` → `{ points: TagHistoryPoint[] }`
 */
import { request } from './store'
import type { TagGroup, TagHistoryPoint, TagRecord, TagStats } from './types'

export const getTags = () => request<{ tags: TagRecord[] }>('/tags').then((r) => r.tags)

export const getTagGroups = () => request<{ groups: TagGroup[] }>('/tag-groups').then((r) => r.groups)

export const createTagGroup = (body: { name: string; description?: string; color?: string }) =>
  request<{ id: number; name: string }>('/tag-groups', {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const deleteTagGroup = (id: number) =>
  request<{ ok: boolean }>(`/tag-groups/${id}`, { method: 'DELETE' })

export interface TagCreatePayload {
  name: string
  description?: string
  group_id?: number | null
  kind?: 'analog' | 'digital' | 'string'
  source: 'point' | 'manual' | 'expression'
  point_id?: number | null
  expression?: string | null
  unit?: string
  precision?: number | null
  warn_low?: number | null
  warn_high?: number | null
  alarm_low?: number | null
  alarm_high?: number | null
  deadband?: number
  color?: string
  enabled?: boolean
}

export const createTag = (body: TagCreatePayload) =>
  request<TagRecord>('/tags', { method: 'POST', body: JSON.stringify(body) })

export const updateTag = (id: number, body: Partial<TagCreatePayload>) =>
  request<TagRecord>(`/tags/${id}`, { method: 'PATCH', body: JSON.stringify(body) })

export const deleteTag = (id: number) => request<{ ok: boolean }>(`/tags/${id}`, { method: 'DELETE' })

export const setManualTagValue = (id: number, value: number) =>
  request<{ ok: boolean; value: number }>(`/tags/${id}/value`, {
    method: 'POST',
    body: JSON.stringify({ value }),
  })

/**
 * 통계 조회.
 *
 * @param window 조회 창 — "300s" | "3600s" | "86400s" (숫자 초도 허용)
 */
export const getTagStats = (id: number, window: string) =>
  request<TagStats>(`/tags/${id}/stats?window=${encodeURIComponent(window)}`)

/**
 * 이력(시계열) 조회 — 프론트 트렌드 차트용.
 *
 * @param minutes 조회 구간(분). 0 이면 전체 이력.
 */
export const getTagHistory = (id: number, minutes: number, limit = 1000) =>
  request<{ tag_id: number; points: TagHistoryPoint[] }>(
    `/tags/${id}/history?limit=${limit}&minutes=${minutes}`,
  )
