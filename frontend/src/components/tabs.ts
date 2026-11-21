import { Activity, BellRing, Boxes, GitBranch, Settings as SettingsIcon, Tag, Waypoints } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import type { TabId } from '../store'

export interface TabDef {
  id: TabId
  label: string
  icon: LucideIcon
  hint: string
}

/** 좌측 사이드바 5개 탭. react-router 없이 상태 기반으로 전환한다. */
export const TABS: TabDef[] = [
  { id: 'monitor', label: 'Live Monitor', icon: Activity, hint: '실시간 텔레메트리' },
  { id: 'devices', label: 'Devices', icon: Boxes, hint: '기기·포인트 매핑' },
  { id: 'relations', label: 'Relations', icon: GitBranch, hint: '데이터 상관관계' },
  { id: 'tags', label: 'Tags', icon: Tag, hint: 'SCADA 태그 모니터링·통계' },
  { id: 'alarms', label: '알람 액션', icon: BellRing, hint: '알람 전이 → 웹훅·태그 쓰기' },
  { id: 'twin', label: 'Digital Twin', icon: Waypoints, hint: '3D 디지털 트윈' },
  { id: 'settings', label: 'Settings', icon: SettingsIcon, hint: '통신·DB 관리' },
]
