import { create } from 'zustand'
import type { TagGroup, TagRecord } from './types'
import { createTagGroup, createTag, deleteTag, deleteTagGroup, getTagGroups, getTags, updateTag } from './tagsApi'
import type { TagCreatePayload } from './tagsApi'
import { useToast } from './toastStore'

/**
 * SCADA 태그 스토어 (Tab "Tags").
 *
 * - `refresh()` — `GET /api/tags` + `GET /api/tag-groups` 로 정의 목록을 읽는다.
 * - `create()` / `update()` / `remove()` — CRUD 후 목록을 다시 읽는다.
 *
 * **현재값은 WS 스냅샷**(`useFieldMon.tagsLive`)에서 온다 — REST 응답의
 * `value` 는 마지막 조회 시점의 스냅샷이라 실시간성이 없다. 이 스토어는
 * "정의(임계값·바인딩)" 만 들고, 화면은 두 값을 합쳐 렌더링한다.
 */
export interface TagState {
  tags: TagRecord[]
  groups: TagGroup[]
  loading: boolean
  error: string | null
  /**definition 로드 중 CRUD 요청이 도착하지 않도록 가드 */
  busy: boolean

  refresh: () => Promise<void>
  create: (body: TagCreatePayload) => Promise<number>
  update: (id: number, body: Partial<TagCreatePayload>) => Promise<void>
  remove: (id: number) => Promise<void>
  createGroup: (body: { name: string; description?: string; color?: string }) => Promise<void>
  removeGroup: (id: number) => Promise<void>
}

export const useTags = create<TagState>((set, get) => ({
  tags: [],
  groups: [],
  loading: false,
  error: null,
  busy: false,

  refresh: async () => {
    set({ loading: true, error: null })
    try {
      const [tags, groups] = await Promise.all([getTags(), getTagGroups()])
      set({ tags, groups, loading: false })
    } catch (err) {
      set({ loading: false, error: err instanceof Error ? err.message : String(err) })
    }
  },

  create: async (body) => {
    set({ busy: true, error: null })
    try {
      const created = await createTag(body)
      await get().refresh()
      useToast.getState().push(`태그 '${body.name}' 을(를) 추가했습니다.`, 'success')
      return created.id
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err)
      set({ error: message })
      useToast.getState().push(`태그 추가 실패: ${message}`, 'error')
      throw err
    } finally {
      set({ busy: false })
    }
  },

  update: async (id, body) => {
    set({ busy: true, error: null })
    try {
      await updateTag(id, body)
      await get().refresh()
      useToast.getState().push('태그를 수정했습니다.', 'success')
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err)
      set({ error: message })
      useToast.getState().push(`태그 수정 실패: ${message}`, 'error')
      throw err
    } finally {
      set({ busy: false })
    }
  },

  remove: async (id) => {
    set({ busy: true, error: null })
    try {
      await deleteTag(id)
      await get().refresh()
      useToast.getState().push('태그를 삭제했습니다.', 'success')
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err)
      set({ error: message })
      useToast.getState().push(`태그 삭제 실패: ${message}`, 'error')
      throw err
    } finally {
      set({ busy: false })
    }
  },

  createGroup: async (body) => {
    set({ busy: true, error: null })
    try {
      await createTagGroup(body)
      await get().refresh()
      useToast.getState().push(`그룹 '${body.name}' 을(를) 만들었습니다.`, 'success')
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err)
      set({ error: message })
      useToast.getState().push(`그룹 생성 실패: ${message}`, 'error')
      throw err
    } finally {
      set({ busy: false })
    }
  },

  removeGroup: async (id) => {
    set({ busy: true, error: null })
    try {
      await deleteTagGroup(id)
      await get().refresh()
      useToast.getState().push('그룹을 삭제했습니다.', 'success')
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err)
      set({ error: message })
      useToast.getState().push(`그룹 삭제 실패: ${message}`, 'error')
      throw err
    } finally {
      set({ busy: false })
    }
  },
}))
