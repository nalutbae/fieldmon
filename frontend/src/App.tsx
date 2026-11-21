import { Suspense, lazy, useEffect } from 'react'
import { Sidebar } from './components/Sidebar'
import { DevicesTab } from './tabs/DevicesTab'
import { MonitorTab } from './tabs/MonitorTab'
import { RelationsTab } from './tabs/RelationsTab'
import { TagsTab } from './tabs/TagsTab'
import { AlarmActionsTab } from './tabs/AlarmActionsTab'
import { SettingsTab } from './tabs/SettingsTab'
import { ToastHost } from './components/ToastHost'
import { useFieldMon } from './store'

// three.js(≈600KB) 를 초기 번들에서 분리 — Tab 4 를 처음 열 때만 로드한다.
const TwinTab = lazy(() => import('./tabs/TwinTab').then((m) => ({ default: m.TwinTab })))

export default function App() {
  const activeTab = useFieldMon((s) => s.activeTab)
  const connect = useFieldMon((s) => s.connect)
  const disconnect = useFieldMon((s) => s.disconnect)

  // WebSocket 생존 주기 — StrictMode 에서 mount/unmount/mount 가 반복되므로
  // connect() 는 내부적으로 이미 열려 있으면 무시하고, disconnect() 가 정리한다.
  useEffect(() => {
    connect()
    return () => disconnect()
  }, [connect, disconnect])

  return (
    <div className="flex h-full w-full overflow-hidden bg-fm-bg">
      <Sidebar>{null}</Sidebar>
      <main className="min-w-0 flex-1 overflow-hidden">
        {activeTab === 'monitor' ? (
          <MonitorTab />
        ) : activeTab === 'devices' ? (
          <DevicesTab />
        ) : activeTab === 'relations' ? (
          <RelationsTab />
        ) : activeTab === 'tags' ? (
          <TagsTab />
        ) : activeTab === 'alarms' ? (
          <AlarmActionsTab />
        ) : activeTab === 'twin' ? (
          <Suspense fallback={<TwinLoading />}>
            <TwinTab />
          </Suspense>
        ) : (
          <SettingsTab />
        )}
      </main>

      {/* 전역 토스트 — 데이터셋 전환 결과를 모든 탭에서 볼 수 있게 한다 */}
      <ToastHost />
    </div>
  )
}

/** Tab 4 청크(three.js) 로딩 중 스켈레톤 */
function TwinLoading() {
  return (
    <div className="flex h-full items-center justify-center p-6">
      <div className="flex items-center gap-2 rounded border border-fm-line bg-fm-panel px-3 py-2">
        <span className="fm-led animate-pulse bg-cyan-400" />
        <span className="text-xs text-slate-400">3D 씬 로딩 중…</span>
      </div>
    </div>
  )
}
