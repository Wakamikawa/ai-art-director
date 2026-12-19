import React, { useEffect, useState } from 'react'
import { AlertTriangle, Play, RefreshCw, Sparkles, XCircle } from 'lucide-react'
import { AppSettings, JobItem, ProjectDetail } from '../types'
import { ApiError, apiFetch, apiJson } from '../api'
import { ModalDialog } from '../components/ModalDialog'

const JOB_TYPE_LABELS: Record<string, string> = {
  analyze_refs: '参考解析',
  analyze_sketch: '草图解析',
  generate: '概念生成',
  edit: '局部改图',
  review: '主美审稿',
}

const isCancellable = (status: string) =>
  ['queued', 'awaiting_agent', 'running', 'reviewing'].includes(status)

interface GeneratePageProps {
  detail: ProjectDetail
  settings: AppSettings
  activeSceneId: number | null
  onRefresh: () => Promise<void>
  onGoGallery: () => void
  notify: (msg: string) => void
}

export const GeneratePage: React.FC<GeneratePageProps> = ({
  detail,
  settings,
  activeSceneId,
  onRefresh,
  onGoGallery,
  notify,
}) => {
  const scene = detail.scenes.find((s) => s.id === activeSceneId) || detail.scenes[0]
  const [selectedSketchIds, setSelectedSketchIds] = useState<number[]>([])
  const [renderPreset, setRenderPreset] = useState(scene?.render_preset || 'realistic_soft')
  const [aspectRatio, setAspectRatio] = useState(scene?.aspect_ratio || '16:9')
  const [tier, setTier] = useState('standard_2k')
  const [numVariants, setNumVariants] = useState(2)
  const [variantDim, setVariantDim] = useState('lighting')
  const [topdownStage, setTopdownStage] = useState('final_render')
  const [engineMode, setEngineMode] = useState<'agent' | 'api' | 'mock'>(settings.engine_mode)

  const [brief, setBrief] = useState<any>(null)
  const [promptEdit, setPromptEdit] = useState('')
  const [costInfo, setCostInfo] = useState<any>(null)
  const [jobs, setJobs] = useState<JobItem[]>([])
  const [loadingBrief, setLoadingBrief] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [cancellingId, setCancellingId] = useState<number | null>(null)
  const [budgetModal, setBudgetModal] = useState<any>(null)

  useEffect(() => {
    setEngineMode(settings.engine_mode)
  }, [settings.engine_mode])

  useEffect(() => {
    const skIds = detail.sketches.filter((s) => !scene || s.scene_id === scene.id).slice(0, 1).map((s) => s.id)
    setSelectedSketchIds(skIds)
  }, [scene?.id, detail.sketches.length])

  const loadJobs = async () => {
    const list = await apiFetch<JobItem[]>(`/api/jobs?project_id=${detail.project.id}`)
    setJobs(list)
  }

  const prepareBrief = async () => {
    if (!scene) return
    setLoadingBrief(true)
    try {
      const res = await apiJson<any>(`/api/scenes/${scene.id}/prepare-brief`, 'POST', {
        sketch_ids: selectedSketchIds.length ? selectedSketchIds : null,
        render_preset: renderPreset,
        aspect_ratio: aspectRatio,
        tier,
        engine_mode: engineMode,
        num_variants: numVariants,
        variant_dimension: variantDim,
        topdown_stage: topdownStage,
      })
      setBrief(res.brief)
      setPromptEdit(res.brief?.prompt_final || '')
      setCostInfo(res.cost_estimate)
    } catch (err: any) {
      notify(err?.message || '组装任务单失败')
    } finally {
      setLoadingBrief(false)
    }
  }

  useEffect(() => {
    if (scene) {
      prepareBrief()
      loadJobs()
    }
  }, [scene?.id, renderPreset, aspectRatio, tier, numVariants, variantDim, engineMode, topdownStage, selectedSketchIds.join(',')])

  useEffect(() => {
    loadJobs()
  }, [detail])

  const cancelJob = async (jobId: number) => {
    setCancellingId(jobId)
    try {
      await apiJson(`/api/jobs/${jobId}/cancel`, 'POST')
      await loadJobs()
      await onRefresh()
      notify(`任务 #${jobId} 已取消`)
    } catch (err: any) {
      notify(err?.message || '取消任务失败')
    } finally {
      setCancellingId(null)
    }
  }

  const submitJob = async (forceConfirm = false) => {
    if (!scene || !brief) return
    setSubmitting(true)
    try {
      const finalBrief = {
        ...brief,
        prompt_final: promptEdit,
        variants: (brief.variants || []).map((v: any, idx: number) =>
          idx === 0 ? { ...v, prompt: promptEdit } : v
        ),
      }
      const job = await apiJson<JobItem>(`/api/scenes/${scene.id}/jobs`, 'POST', {
        brief: finalBrief,
        engine_mode: engineMode,
        tier,
        force_confirm: forceConfirm,
      })
      await loadJobs()
      await onRefresh()
      setBudgetModal(null)
      if (job.status === 'awaiting_agent') {
        notify(`任务 #${job.id} 已进入 Agent 待办队列：请在 Antigravity 说“处理 AI 主美待办”`)
      } else {
        notify(`任务 #${job.id} 已启动生成，完成后自动入库并审稿`)
      }
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 402 && err.detail?.budget_guard) {
        setBudgetModal(err.detail.budget_guard)
      } else {
        notify(err?.message || '提交任务失败')
      }
    } finally {
      setSubmitting(false)
    }
  }

  const presets = Object.values(settings.render_presets || {})

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">任务单组装与概念图生成</h1>
          <p className="text-muted text-sm">
            检查每张参考图的“提取/禁止”职责隔离与最终提示词，支持 Agent 套餐模式（0 API 费）或直连 Gemini/OpenAI。
          </p>
        </div>
        <button
          type="button"
          onClick={prepareBrief}
          className="panel-elevated inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs cursor-pointer"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loadingBrief ? 'animate-spin' : ''}`} /> 重新组装 Brief
        </button>
      </div>

      <div className="grid gap-4 lg:grid-cols-12">
        {/* 左侧参数区 */}
        <div className="card-surface space-y-4 rounded-2xl p-4 lg:col-span-5">
          <h2 className="text-sm font-semibold">生成参数配置</h2>

          <div>
            <label className="text-muted mb-1 block text-xs">执行引擎</label>
            <div className="grid grid-cols-3 gap-1.5 text-xs">
              {[
                { id: 'agent', label: 'Agent 套餐' },
                { id: 'api', label: '云端 API' },
                { id: 'mock', label: 'Mock 演练' },
              ].map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setEngineMode(m.id as any)}
                  className={`rounded-lg py-2 font-medium cursor-pointer ${
                    engineMode === m.id ? 'bg-[var(--accent-color)] text-white' : 'panel-elevated'
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 text-xs">
            <div>
              <label className="text-muted mb-1 block">渲染预设（一等公民）</label>
              <select
                value={renderPreset}
                onChange={(e) => setRenderPreset(e.target.value)}
                className="panel-elevated w-full rounded-lg px-2.5 py-2"
              >
                {presets.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label_zh}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-muted mb-1 block">画幅比例</label>
              <select
                value={aspectRatio}
                onChange={(e) => setAspectRatio(e.target.value)}
                className="panel-elevated w-full rounded-lg px-2.5 py-2"
              >
                <option value="16:9">16:9 宽屏场景</option>
                <option value="21:9">21:9 电影宽银幕</option>
                <option value="4:3">4:3 传统概念</option>
                <option value="9:16">9:16 竖版高塔</option>
              </select>
            </div>
            <div>
              <label className="text-muted mb-1 block">出图档位</label>
              <select
                value={tier}
                onChange={(e) => setTier(e.target.value)}
                className="panel-elevated w-full rounded-lg px-2.5 py-2"
              >
                <option value="draft_1k">草稿档 1K（省额度）</option>
                <option value="standard_2k">正式档 2K（推荐）</option>
                <option value="final_4k">终稿档 4K</option>
              </select>
            </div>
            <div>
              <label className="text-muted mb-1 block">变体数量：{numVariants} 张</label>
              <input
                type="range"
                min={1}
                max={4}
                value={numVariants}
                onChange={(e) => setNumVariants(Number(e.target.value))}
                className="mt-2 w-full"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 text-xs">
            <div>
              <label className="text-muted mb-1 block">变体探索维度</label>
              <select
                value={variantDim}
                onChange={(e) => setVariantDim(e.target.value)}
                className="panel-elevated w-full rounded-lg px-2.5 py-2"
              >
                <option value="lighting">时段与天气光照</option>
                <option value="camera">镜头景别变化</option>
                <option value="style_mix">笔触与风格对照</option>
              </select>
            </div>
            <div>
              <label className="text-muted mb-1 block">俯视图转透视策略</label>
              <select
                value={topdownStage}
                onChange={(e) => setTopdownStage(e.target.value)}
                className="panel-elevated w-full rounded-lg px-2.5 py-2"
              >
                <option value="final_render">直接出彩图概念</option>
                <option value="composition_draft">L2 先出灰度构图稿</option>
              </select>
            </div>
          </div>

          <div>
            <label className="text-muted mb-1.5 block text-xs">选用草图 / 白盒镜头（最多选 2 张）</label>
            <div className="grid grid-cols-2 gap-2">
              {detail.sketches.map((sk) => {
                const checked = selectedSketchIds.includes(sk.id)
                return (
                  <label
                    key={sk.id}
                    className={`panel-elevated flex cursor-pointer items-center gap-2 rounded-lg p-1.5 text-xs ${
                      checked ? 'ring-2 ring-[var(--accent-color)]' : ''
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={(e) => {
                        if (e.target.checked) {
                          setSelectedSketchIds((prev) => [...prev.slice(-1), sk.id])
                        } else {
                          setSelectedSketchIds((prev) => prev.filter((id) => id !== sk.id))
                        }
                      }}
                    />
                    <img src={sk.thumb_url} alt={sk.filename} className="h-9 w-12 rounded object-cover" />
                    <span className="truncate">{sk.filename}</span>
                  </label>
                )
              })}
            </div>
          </div>

          {costInfo && (
            <div className="panel-elevated space-y-1 rounded-xl p-3 text-xs">
              <div className="flex justify-between font-medium">
                <span>本次预估 API 费用</span>
                <span className="text-[var(--accent-color)]">${Number(costInfo.total_usd).toFixed(3)} USD</span>
              </div>
              <p className="text-muted text-[11px]">{costInfo.note}</p>
            </div>
          )}

          <button
            type="button"
            disabled={submitting || !brief}
            onClick={() => submitJob(false)}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[var(--accent-color)] py-2.5 text-sm font-semibold text-white hover:opacity-95 disabled:opacity-50 cursor-pointer"
          >
            {engineMode === 'agent' ? <Sparkles className="h-4 w-4" /> : <Play className="h-4 w-4" />}
            {submitting
              ? '提交中…'
              : engineMode === 'agent'
                ? '提交到 Agent 待办队列（省 API）'
                : '立即生成并自动审稿'}
          </button>
        </div>

        {/* 右侧 Brief 预览与任务列表 */}
        <div className="space-y-4 lg:col-span-7">
          <div className="card-surface space-y-3 rounded-2xl p-4">
            <h2 className="text-sm font-semibold">任务单 Brief 预览（提交前可直接微调）</h2>
            {brief?.images_to_send?.length > 0 && (
              <div className="space-y-1.5">
                <div className="text-muted text-xs">将送入模型的有序参考图及职责隔离声明：</div>
                <div className="grid gap-2 sm:grid-cols-2">
                  {brief.images_to_send.map((it: any, idx: number) => (
                    <div key={idx} className="panel-elevated rounded-lg p-2 text-[11px]">
                      <div className="font-semibold">
                        图 {idx + 1} · {it.label}
                      </div>
                      <div className="text-emerald-600 dark:text-emerald-400">提取：{it.extract}</div>
                      <div className="text-rose-600 dark:text-rose-400">禁止：{it.forbid}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}
            <textarea
              rows={11}
              value={promptEdit}
              onChange={(e) => setPromptEdit(e.target.value)}
              className="panel-elevated w-full rounded-xl p-3 font-mono text-xs"
            />
          </div>

          <div className="card-surface space-y-2.5 rounded-2xl p-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">最近任务队列 ({jobs.length})</h2>
              <button
                type="button"
                onClick={onGoGallery}
                className="text-xs text-[var(--accent-color)] hover:underline cursor-pointer"
              >
                前往审稿画廊查看成图 →
              </button>
            </div>
            <div className="space-y-2">
              {jobs.slice(0, 6).map((j) => (
                <div key={j.id} className="panel-elevated rounded-xl p-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">
                      任务 #{j.id} · {JOB_TYPE_LABELS[j.job_type] || j.job_type} · {j.engine_mode.toUpperCase()}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                          j.status === 'succeeded'
                            ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-300'
                            : j.status === 'awaiting_agent'
                              ? 'bg-amber-500/15 text-amber-600 dark:text-amber-300'
                              : j.status === 'failed'
                                ? 'bg-rose-500/15 text-rose-500'
                                : j.status === 'cancelled'
                                  ? 'bg-slate-500/15 text-slate-500 dark:text-slate-400'
                                  : 'bg-sky-500/15 text-sky-500'
                        }`}
                      >
                        {j.status}
                      </span>
                      {isCancellable(j.status) && (
                        <button
                          type="button"
                          disabled={cancellingId === j.id}
                          aria-label={`取消任务 #${j.id}`}
                          onClick={() => cancelJob(j.id)}
                          className="inline-flex min-h-6 items-center gap-1 rounded-lg bg-rose-500/15 px-2.5 py-0.5 text-[11px] font-medium text-rose-600 hover:bg-rose-500/25 disabled:opacity-50 dark:text-rose-300 cursor-pointer"
                        >
                          <XCircle aria-hidden="true" className="h-3 w-3" />
                          {cancellingId === j.id ? '取消中…' : '取消'}
                        </button>
                      )}
                    </div>
                  </div>
                  <p className="text-muted mt-1">{j.status_message || j.error_message}</p>
                  <progress value={j.progress} max={100} aria-label={`任务 ${j.id} 进度`} className="mt-2 w-full" />
                </div>
              ))}
              {jobs.length === 0 && <p className="text-muted text-xs">暂无生成任务记录。</p>}
            </div>
          </div>
        </div>
      </div>

      <ModalDialog open={Boolean(budgetModal)} onClose={() => setBudgetModal(null)} title="预算上限确认">
        {budgetModal && (
          <div className="space-y-4 text-sm">
            <div className="flex items-start gap-2 rounded-xl bg-amber-500/15 p-3 text-amber-700 dark:text-amber-300">
              <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />
              <div className="space-y-1">
                {budgetModal.reasons?.map((r: string, i: number) => (
                  <p key={i}>{r}</p>
                ))}
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                autoFocus
                onClick={() => setBudgetModal(null)}
                className="panel-elevated rounded-lg px-4 py-2 text-xs cursor-pointer"
              >
                取消
              </button>
              <button
                type="button"
                onClick={() => submitJob(true)}
                className="rounded-lg bg-amber-600 px-4 py-2 text-xs font-medium text-white cursor-pointer"
              >
                仍要继续执行
              </button>
            </div>
          </div>
        )}
      </ModalDialog>
    </div>
  )
}
