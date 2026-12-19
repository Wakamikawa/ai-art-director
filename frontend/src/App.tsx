import React, { useCallback, useEffect, useState } from 'react'
import {
  BookOpen,
  FolderKanban,
  Image as ImageIcon,
  Layers,
  Lock,
  Map,
  Settings,
  Sparkles,
  XCircle,
} from 'lucide-react'
import { AppSettings, JobItem, Project, ProjectDetail } from './types'
import { ApiError, apiFetch, apiJson } from './api'
import { ModalDialog } from './components/ModalDialog'
import { ProjectsPage } from './pages/ProjectsPage'
import { ReferenceBoardPage } from './pages/ReferenceBoardPage'
import { StyleBiblePage } from './pages/StyleBiblePage'
import { SceneSketchPage } from './pages/SceneSketchPage'
import { GeneratePage } from './pages/GeneratePage'
import { GalleryReviewPage } from './pages/GalleryReviewPage'
import { SettingsPage } from './pages/SettingsPage'

type TabKey = 'projects' | 'refs' | 'bible' | 'scene' | 'generate' | 'gallery' | 'settings'

const NAV_ITEMS: Array<{ key: TabKey; label: string; icon: React.ComponentType<any>; needsProject?: boolean }> = [
  { key: 'projects', label: '项目列表', icon: FolderKanban },
  { key: 'refs', label: '三类参考板', icon: Layers, needsProject: true },
  { key: 'bible', label: '风格规范 Bible', icon: BookOpen, needsProject: true },
  { key: 'scene', label: '场景与草图', icon: Map, needsProject: true },
  { key: 'generate', label: '任务单与生成', icon: Sparkles, needsProject: true },
  { key: 'gallery', label: '审稿画廊', icon: ImageIcon, needsProject: true },
  { key: 'settings', label: '设置与代理', icon: Settings },
]

const JOB_TYPE_LABELS: Record<string, string> = {
  analyze_refs: '参考解析',
  analyze_sketch: '草图解析',
  generate: '概念生成',
  edit: '局部改图',
  review: '主美审稿',
}

export const App: React.FC = () => {
  const [tab, setTab] = useState<TabKey>('projects')
  const [projects, setProjects] = useState<Project[]>([])
  const [currentProjectId, setCurrentProjectId] = useState<number | null>(null)
  const [detail, setDetail] = useState<ProjectDetail | null>(null)
  const [activeSceneId, setActiveSceneId] = useState<number | null>(null)
  const [settings, setSettings] = useState<AppSettings | null>(null)
  const [pendingAgent, setPendingAgent] = useState(0)
  const [pendingModalOpen, setPendingModalOpen] = useState(false)
  const [pendingJobs, setPendingJobs] = useState<JobItem[]>([])
  const [loadingPending, setLoadingPending] = useState(false)
  const [busyJobId, setBusyJobId] = useState<number | 'all' | null>(null)
  const [toast, setToast] = useState<string>('')
  const [needsAuth, setNeedsAuth] = useState(false)
  const [passcode, setPasscode] = useState('')
  const [authError, setAuthError] = useState('')

  const notify = useCallback((msg: string) => {
    setToast(msg)
    window.setTimeout(() => setToast((cur) => (cur === msg ? '' : cur)), 4500)
  }, [])

  const loadBase = useCallback(async () => {
    try {
      const [h, s, pList] = await Promise.all([
        apiFetch<any>('/api/health'),
        apiFetch<AppSettings>('/api/settings'),
        apiFetch<Project[]>('/api/projects'),
      ])
      setPendingAgent(h.pending_agent_jobs || 0)
      setSettings(s)
      setProjects(pList)
      setNeedsAuth(false)
      setCurrentProjectId((prev) => {
        if (prev && pList.some((p) => p.id === prev)) return prev
        return pList[0]?.id ?? null
      })
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 401) {
        setNeedsAuth(true)
      }
    }
  }, [])

  const loadDetail = useCallback(async (pid: number | null) => {
    if (!pid) {
      setDetail(null)
      return
    }
    try {
      const d = await apiFetch<ProjectDetail>(`/api/projects/${pid}`)
      setDetail(d)
      setActiveSceneId((prev) =>
        prev && d.scenes.some((s) => s.id === prev) ? prev : d.scenes[0]?.id ?? null
      )
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 401) setNeedsAuth(true)
    }
  }, [])

  useEffect(() => {
    loadBase()
  }, [loadBase])

  useEffect(() => {
    loadDetail(currentProjectId)
  }, [currentProjectId, loadDetail])

  // WebSocket 实时订阅任务/生图/审稿刷新
  useEffect(() => {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const ws = new WebSocket(`${proto}//${window.location.host}/ws`)
    ws.onmessage = () => {
      loadBase()
      if (currentProjectId) loadDetail(currentProjectId)
    }
    return () => ws.close()
  }, [currentProjectId, loadBase, loadDetail])

  const refreshAll = useCallback(async () => {
    await loadBase()
    if (currentProjectId) await loadDetail(currentProjectId)
  }, [currentProjectId, loadBase, loadDetail])

  const loadPendingJobs = useCallback(async () => {
    setLoadingPending(true)
    try {
      const list = await apiFetch<JobItem[]>('/api/jobs?status=awaiting_agent')
      setPendingJobs(list)
      return list
    } catch (err: any) {
      notify(err?.message || '读取待办队列失败')
      return []
    } finally {
      setLoadingPending(false)
    }
  }, [notify])

  const openPendingModal = useCallback(() => {
    setPendingModalOpen(true)
    loadPendingJobs()
  }, [loadPendingJobs])

  const handleCancelPendingJob = useCallback(
    async (jobId: number) => {
      setBusyJobId(jobId)
      try {
        await apiJson(`/api/jobs/${jobId}/cancel`, 'POST')
        const rest = await loadPendingJobs()
        await refreshAll()
        notify(`已取消待办任务 #${jobId}`)
        if (rest.length === 0) setPendingModalOpen(false)
      } catch (err: any) {
        notify(err?.message || '取消任务失败')
      } finally {
        setBusyJobId(null)
      }
    },
    [loadPendingJobs, notify, refreshAll]
  )

  const handleCancelAllPending = useCallback(async () => {
    setBusyJobId('all')
    try {
      const res = await apiJson<{ cancelled_count: number }>('/api/jobs/cancel-pending', 'POST')
      setPendingJobs([])
      setPendingModalOpen(false)
      await refreshAll()
      notify(`已取消全部 ${res.cancelled_count} 个待办任务`)
    } catch (err: any) {
      notify(err?.message || '批量取消待办失败')
    } finally {
      setBusyJobId(null)
    }
  }, [notify, refreshAll])

  if (needsAuth) {
    return (
      <div className="flex min-h-screen items-center justify-center p-4">
        <form
          onSubmit={async (e) => {
            e.preventDefault()
            setAuthError('')
            try {
              await apiJson('/api/auth/login', 'POST', { passcode })
              setNeedsAuth(false)
              loadBase()
            } catch (err: any) {
              setAuthError(err?.message || '口令错误')
            }
          }}
          className="card-surface w-full max-w-sm space-y-4 rounded-2xl p-6"
        >
          <div className="flex items-center gap-2 text-lg font-bold">
            <Lock className="h-5 w-5 text-[var(--accent-color)]" /> 远端访问验证
          </div>
          <p className="text-muted text-xs">您正在通过局域网或 Tailscale 访问 AI 主美工作台，请输入口令。</p>
          <input
            type="password"
            autoFocus
            value={passcode}
            onChange={(e) => setPasscode(e.target.value)}
            placeholder="输入访问口令"
            className="panel-elevated w-full rounded-xl px-3 py-2 text-sm"
          />
          {authError && <p className="text-xs text-rose-500">{authError}</p>}
          <button
            type="submit"
            className="w-full rounded-xl bg-[var(--accent-color)] py-2.5 text-sm font-semibold text-white cursor-pointer"
          >
            登录
          </button>
        </form>
      </div>
    )
  }

  const budgetPct = settings
    ? Math.min(100, Math.round((settings.monthly_spent_usd / Math.max(0.01, settings.monthly_budget_usd)) * 100))
    : 0

  return (
    <div className="flex h-screen overflow-hidden">
      {/* 左侧导航栏 */}
      <aside className="card-surface flex w-56 shrink-0 flex-col border-r border-y-0 border-l-0 p-3">
        <div className="mb-4 px-2 pt-1">
          <div className="flex items-center gap-2 font-bold">
            <span className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-[var(--accent-color)] text-xs text-white">
              美
            </span>
            <span>AI 主美工作台</span>
          </div>
          <p className="text-muted mt-1 text-[11px]">场景概念图双引擎流水线</p>
        </div>

        <nav className="flex-1 space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const disabled = Boolean(item.needsProject && !detail)
            return (
              <button
                key={item.key}
                type="button"
                disabled={disabled}
                onClick={() => setTab(item.key)}
                className={`flex w-full items-center gap-2.5 rounded-xl px-3 py-2.5 text-sm font-medium transition cursor-pointer disabled:opacity-40 ${
                  tab === item.key
                    ? 'bg-[var(--accent-color)] text-white'
                    : 'hover:bg-[var(--bg-elevated)]'
                }`}
              >
                <Icon className="h-4 w-4" />
                <span>{item.label}</span>
              </button>
            )
          })}
        </nav>

        {/* 底部预算与 Agent 队列提示 */}
        {settings && (
          <div className="panel-elevated mt-3 space-y-2 rounded-xl p-3 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-muted">本月 API 预算</span>
              <span className="font-mono font-semibold">
                ${settings.monthly_spent_usd.toFixed(2)} / ${settings.monthly_budget_usd.toFixed(0)}
              </span>
            </div>
            <progress value={budgetPct} max={100} aria-label="本月预算使用率" className="w-full" />
            <div className="text-muted flex items-center justify-between text-[11px]">
              <span>默认：{settings.engine_mode === 'agent' ? 'Agent 套餐' : settings.engine_mode.toUpperCase()}</span>
              {pendingAgent > 0 && (
                <button
                  type="button"
                  onClick={openPendingModal}
                  aria-label={`查看或取消 ${pendingAgent} 个待办任务`}
                  className="min-h-6 rounded bg-amber-500/20 px-2 py-0.5 text-amber-600 hover:bg-amber-500/30 dark:text-amber-300 cursor-pointer"
                >
                  待办 {pendingAgent}
                </button>
              )}
            </div>
          </div>
        )}
      </aside>

      {/* 主内容区 */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="card-surface flex items-center justify-between border-x-0 border-t-0 px-5 py-3 text-xs">
          <div className="flex items-center gap-2">
            <span className="text-muted">当前项目：</span>
            <select
              value={currentProjectId ?? ''}
              onChange={(e) => {
                const id = Number(e.target.value)
                setCurrentProjectId(id)
                if (tab === 'projects') setTab('refs')
              }}
              className="panel-elevated rounded-lg px-2.5 py-1 font-semibold"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-3">
            {pendingAgent > 0 && (
              <div className="flex items-center gap-2 rounded-lg bg-amber-500/15 px-2.5 py-1 text-amber-600 dark:text-amber-300">
                <span>有 {pendingAgent} 个 Agent 待办：在 Antigravity 说“处理 AI 主美待办”</span>
                <button
                  type="button"
                  onClick={openPendingModal}
                  className="inline-flex min-h-6 items-center gap-1 rounded-md bg-amber-500/20 px-2 py-0.5 text-[11px] font-medium hover:bg-amber-500/35 cursor-pointer"
                >
                  <XCircle aria-hidden="true" className="h-3.5 w-3.5" />
                  查看 / 取消
                </button>
              </div>
            )}
            <span className="text-muted hidden sm:inline">快捷键：悬停参考栏按 Ctrl+V 直接粘贴截图</span>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto p-5">
          {tab === 'projects' && (
            <ProjectsPage
              projects={projects}
              currentProjectId={currentProjectId}
              onSelect={(id) => {
                setCurrentProjectId(id)
                setTab('refs')
              }}
              onRefresh={refreshAll}
              notify={notify}
            />
          )}
          {tab === 'refs' && detail && settings && (
            <ReferenceBoardPage
              detail={detail}
              settings={settings}
              onRefresh={refreshAll}
              onGoBible={() => setTab('bible')}
              notify={notify}
            />
          )}
          {tab === 'bible' && detail && settings && (
            <StyleBiblePage detail={detail} settings={settings} onRefresh={refreshAll} notify={notify} />
          )}
          {tab === 'scene' && detail && (
            <SceneSketchPage
              detail={detail}
              activeSceneId={activeSceneId}
              onSelectScene={setActiveSceneId}
              onRefresh={refreshAll}
              onGoGenerate={() => setTab('generate')}
              notify={notify}
            />
          )}
          {tab === 'generate' && detail && settings && (
            <GeneratePage
              detail={detail}
              settings={settings}
              activeSceneId={activeSceneId}
              onRefresh={refreshAll}
              onGoGallery={() => setTab('gallery')}
              notify={notify}
            />
          )}
          {tab === 'gallery' && detail && (
            <GalleryReviewPage detail={detail} onRefresh={refreshAll} notify={notify} />
          )}
          {tab === 'settings' && settings && (
            <SettingsPage settings={settings} onRefresh={refreshAll} notify={notify} />
          )}
        </main>
      </div>

      {/* Agent 待办队列管理与取消弹窗 */}
      <ModalDialog
        open={pendingModalOpen}
        onClose={() => setPendingModalOpen(false)}
        title="Agent 待办任务队列"
        widthClass="w-[min(92vw,560px)]"
      >
        <div className="space-y-4 text-xs">
          {loadingPending ? (
            <p className="text-muted py-4 text-center">正在加载待办任务…</p>
          ) : pendingJobs.length === 0 ? (
            <p className="text-muted py-4 text-center">当前没有等待处理的 Agent 待办任务。</p>
          ) : (
            <>
              <p className="text-muted">
                取消后的待办将标记为 <code className="font-mono">cancelled</code>，不会再被 Antigravity 领取执行。
              </p>
              <ul role="list" className="space-y-2.5">
                {pendingJobs.map((j) => {
                  const projectName = projects.find((p) => p.id === j.project_id)?.name || `项目 #${j.project_id}`
                  const typeLabel = JOB_TYPE_LABELS[j.job_type] || j.job_type
                  const isBusy = busyJobId === j.id || busyJobId === 'all'
                  return (
                    <li
                      key={j.id}
                      className="panel-elevated flex items-start justify-between gap-3 rounded-xl p-3"
                    >
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-1.5 font-semibold">
                          <span>任务 #{j.id}</span>
                          <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[11px] font-medium text-amber-600 dark:text-amber-300">
                            {typeLabel}
                          </span>
                          <span className="text-muted truncate font-normal">· {projectName}</span>
                        </div>
                        {j.status_message && <p className="text-muted">{j.status_message}</p>}
                        <p className="text-muted text-[11px]">
                          提交时间：{new Date(j.created_at).toLocaleString()}
                        </p>
                      </div>
                      <button
                        type="button"
                        disabled={isBusy}
                        aria-label={`取消任务 #${j.id}`}
                        onClick={() => handleCancelPendingJob(j.id)}
                        className="inline-flex min-h-7 shrink-0 items-center gap-1 rounded-lg bg-rose-500/15 px-2.5 py-1 font-medium text-rose-600 hover:bg-rose-500/25 disabled:opacity-50 dark:text-rose-300 cursor-pointer"
                      >
                        <XCircle aria-hidden="true" className="h-3.5 w-3.5" />
                        {busyJobId === j.id ? '取消中…' : '取消'}
                      </button>
                    </li>
                  )
                })}
              </ul>
              {pendingJobs.length > 1 && (
                <div className="flex justify-end border-t border-[var(--border-subtle)] pt-3">
                  <button
                    type="button"
                    disabled={busyJobId !== null}
                    onClick={handleCancelAllPending}
                    className="inline-flex min-h-8 items-center gap-1.5 rounded-xl bg-rose-600 px-3.5 py-1.5 font-medium text-white hover:bg-rose-700 disabled:opacity-50 cursor-pointer"
                  >
                    <XCircle aria-hidden="true" className="h-3.5 w-3.5" />
                    {busyJobId === 'all' ? '取消中…' : `全部取消 (${pendingJobs.length})`}
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      </ModalDialog>

      {/* 底部 Toast 状态播报 */}
      {toast && (
        <div
          role="status"
          aria-live="polite"
          className="fixed right-5 bottom-5 z-50 rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-medium text-white shadow-xl dark:bg-teal-600"
        >
          {toast}
        </div>
      )}
    </div>
  )
}
export default App
