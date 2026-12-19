import React, { useEffect, useState } from 'react'
import { Crop, GripVertical, Scissors, Sparkles, Star, Trash2, Wand2 } from 'lucide-react'
import { AppSettings, ProjectDetail, ReferenceItem } from '../types'
import { apiFetch, apiJson } from '../api'
import { ImageDropZone } from '../components/ImageDropZone'
import { CropModal } from '../components/CropModal'

interface ReferenceBoardPageProps {
  detail: ProjectDetail
  settings: AppSettings
  onRefresh: () => Promise<void>
  onGoBible: () => void
  notify: (msg: string) => void
}

const COLUMNS: Array<{
  key: 'design' | 'render' | 'content'
  title: string
  subtitle: string
}> = [
  {
    key: 'design',
    title: '设计参考（Design）',
    subtitle: '建筑风格、屋檐比例、夸张变形程度、造型语言',
  },
  {
    key: 'render',
    title: '美术表现参考（Render）',
    subtitle: '光影画法（赛璐璐/写实）、色调色板、材质与雾气氛围',
  },
  {
    key: 'content',
    title: '内容参考（Content）',
    subtitle: '场景元素、建筑功能、植被/山石/水体自然分布（也可在场景中用提示词注入）',
  },
]

export const ReferenceBoardPage: React.FC<ReferenceBoardPageProps> = ({
  detail,
  settings,
  onRefresh,
  onGoBible,
  notify,
}) => {
  const [activeZone, setActiveZone] = useState<'design' | 'render' | 'content'>('render')
  const [hoveredZone, setHoveredZone] = useState<'design' | 'render' | 'content' | null>(null)
  const [uploading, setUploading] = useState(false)
  const [analyzing, setAnalyzing] = useState(false)
  const [cropTarget, setCropTarget] = useState<ReferenceItem | null>(null)
  const [noteDrafts, setNoteDrafts] = useState<Record<number, string>>({})

  const projectId = detail.project.id

  const uploadFiles = async (category: 'design' | 'render' | 'content', files: File[]) => {
    if (files.length === 0) return
    setUploading(true)
    try {
      const fd = new FormData()
      fd.append('category', category)
      for (const f of files) fd.append('files', f)
      const res = await apiFetch<{ imported: ReferenceItem[]; duplicates: string[] }>(
        `/api/projects/${projectId}/refs`,
        { method: 'POST', body: fd }
      )
      await onRefresh()
      if (res.duplicates.length > 0 && res.imported.length === 0) {
        notify(`检测到重复图片已跳过：${res.duplicates.join('、')}`)
      } else if (res.duplicates.length > 0) {
        notify(`已导入 ${res.imported.length} 张，跳过重复 ${res.duplicates.length} 张`)
      } else {
        notify(`已导入 ${res.imported.length} 张图片到「${COLUMNS.find((c) => c.key === category)?.title}」`)
      }
    } catch (err: any) {
      notify(err?.message || '上传失败')
    } finally {
      setUploading(false)
    }
  }

  const uploadUrl = async (category: 'design' | 'render' | 'content', url: string) => {
    setUploading(true)
    try {
      const res = await apiJson<{ ref: ReferenceItem; duplicate: boolean }>(
        `/api/projects/${projectId}/refs/from-url`,
        'POST',
        { url, category }
      )
      await onRefresh()
      notify(res.duplicate ? '该图片已存在，已自动去重' : '已从网页链接下载并导入参考图')
    } catch (err: any) {
      notify(err?.message || '网页图片下载失败，请右键复制图片后按 Ctrl+V 粘贴')
    } finally {
      setUploading(false)
    }
  }

  // 全局 Ctrl+V 粘贴：优先粘贴到当前鼠标悬停栏，其次为最近激活栏
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const target = e.target as HTMLElement | null
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) {
        // 如果剪贴板是纯文本且光标在输入框中，不拦截正常粘贴文字
        const hasImageFile = Array.from(e.clipboardData?.items || []).some((it) => it.type.startsWith('image/'))
        if (!hasImageFile) return
      }
      const zone = hoveredZone || activeZone
      const items = Array.from(e.clipboardData?.items || [])
      const imgFiles: File[] = []
      for (const it of items) {
        if (it.type.startsWith('image/')) {
          const f = it.getAsFile()
          if (f) imgFiles.push(new File([f], `paste_${Date.now()}.png`, { type: f.type || 'image/png' }))
        }
      }
      if (imgFiles.length > 0) {
        e.preventDefault()
        uploadFiles(zone, imgFiles)
        return
      }
      const text = e.clipboardData?.getData('text/plain')?.trim() || ''
      if (/^https?:\/\/\S+/i.test(text)) {
        e.preventDefault()
        uploadUrl(zone, text)
      }
    }
    window.addEventListener('paste', onPaste)
    return () => window.removeEventListener('paste', onPaste)
  }, [hoveredZone, activeZone, projectId])

  const handleAnalyze = async (modeOverride?: string) => {
    setAnalyzing(true)
    try {
      const res = await apiJson<any>(`/api/projects/${projectId}/analyze-refs`, 'POST', {
        engine_mode: modeOverride || settings.engine_mode,
      })
      await onRefresh()
      if (res.queued_for_agent) {
        notify(`已提交 Agent 待办任务 #${res.job_id}：请在 Antigravity 对话中输入“处理 AI 主美待办”`)
      } else {
        notify(`参考解析完成！已生成 Style Bible v${res.bible?.version}`)
        onGoBible()
      }
    } catch (err: any) {
      notify(err?.message || '参考解析失败')
    } finally {
      setAnalyzing(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">三类参考板 · {detail.project.name}</h1>
          <p className="text-muted text-sm">
            直接拖入图片/文件夹、网页拖图或按 Ctrl+V 粘贴截图；已导入的卡片可在三列之间拖动换类别。
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={analyzing}
            onClick={() => handleAnalyze('mock')}
            className="panel-elevated inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium cursor-pointer"
          >
            <Wand2 className="h-3.5 w-3.5" /> 离线提取色板+快速解析
          </button>
          <button
            type="button"
            disabled={analyzing}
            onClick={() => handleAnalyze()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[var(--accent-color)] px-4 py-2 text-sm font-medium text-white hover:opacity-95 disabled:opacity-50 cursor-pointer"
          >
            <Sparkles className="h-4 w-4" />
            {analyzing ? '解析中…' : `开始解析参考（${settings.engine_mode === 'agent' ? 'Agent 套餐' : settings.engine_mode.toUpperCase()}）`}
          </button>
        </div>
      </div>

      {(uploading || analyzing) && (
        <div role="status" aria-live="polite" className="space-y-1">
          <span className="text-muted text-xs">{uploading ? '正在导入并检测黑边/拼图…' : '正在解析参考并提炼风格规范…'}</span>
          <progress aria-label="处理进度" className="w-full" />
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        {COLUMNS.map((col) => {
          const items = detail.refs.filter((r) => r.category === col.key)
          return (
            <ImageDropZone
              key={col.key}
              zoneId={col.key}
              title={`${col.title} (${items.length})`}
              subtitle={col.subtitle}
              active={activeZone === col.key}
              onActivate={() => setActiveZone(col.key)}
              onHoverChange={(h) => setHoveredZone(h ? col.key : null)}
              onFiles={(files) => uploadFiles(col.key, files)}
              onUrl={(url) => uploadUrl(col.key, url)}
              onMoveRefCard={async (refId) => {
                await apiJson(`/api/refs/${refId}`, 'PATCH', { category: col.key })
                await onRefresh()
                notify(`已将参考图移动至「${col.title}」`)
              }}
            >
              <div className="space-y-3">
                {items.map((ref) => {
                  const draftNote = noteDrafts[ref.id] ?? ref.note
                  return (
                    <div
                      key={ref.id}
                      draggable
                      onDragStart={(e) => {
                        e.dataTransfer.setData('application/x-ref-id', String(ref.id))
                        e.dataTransfer.effectAllowed = 'move'
                      }}
                      className="panel-elevated overflow-hidden rounded-xl"
                    >
                      <div className="relative aspect-[16/10] bg-black/25">
                        <img
                          src={`${ref.thumb_url}?v=${ref.crop_box ? ref.crop_box.join('_') : 'orig'}`}
                          alt={ref.filename}
                          className="h-full w-full object-contain"
                        />
                        <div className="absolute top-1.5 left-1.5 flex items-center gap-1 rounded bg-black/65 px-1.5 py-0.5 text-[11px] text-white">
                          <GripVertical className="h-3 w-3" /> 拖动换栏
                        </div>
                        <div className="absolute top-1.5 right-1.5 flex gap-1">
                          {ref.suggested_crop && !ref.crop_box && (
                            <button
                              type="button"
                              title="自动裁除底部黑条/版权栏"
                              onClick={async (e) => {
                                e.stopPropagation()
                                const res = await apiJson<any>(`/api/refs/${ref.id}/auto-crop`, 'POST')
                                await onRefresh()
                                notify(res.cropped ? '已自动裁除版权黑条' : res.message)
                              }}
                              className="rounded bg-amber-500 px-1.5 py-0.5 text-[11px] font-medium text-black cursor-pointer"
                            >
                              去黑条
                            </button>
                          )}
                          {ref.collage_panels && ref.collage_panels.length >= 2 && (
                            <button
                              type="button"
                              title="检测到多画面拼图，点击一键拆分为独立参考"
                              onClick={async (e) => {
                                e.stopPropagation()
                                const res = await apiJson<any>(`/api/refs/${ref.id}/split-collage`, 'POST')
                                await onRefresh()
                                notify(`已拆分出 ${res.created?.length || 0} 张独立参考图`)
                              }}
                              className="inline-flex items-center gap-0.5 rounded bg-sky-500 px-1.5 py-0.5 text-[11px] font-medium text-white cursor-pointer"
                            >
                              <Scissors className="h-3 w-3" /> 拆拼图
                            </button>
                          )}
                          <button
                            type="button"
                            title="手动裁剪"
                            onClick={(e) => {
                              e.stopPropagation()
                              setCropTarget(ref)
                            }}
                            className="rounded bg-black/65 p-1 text-white hover:bg-black cursor-pointer"
                          >
                            <Crop className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            title="删除"
                            onClick={async (e) => {
                              e.stopPropagation()
                              await apiJson(`/api/refs/${ref.id}`, 'DELETE')
                              await onRefresh()
                            }}
                            className="rounded bg-black/65 p-1 text-rose-300 hover:bg-rose-600 hover:text-white cursor-pointer"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>

                      <div className="space-y-2 p-2.5">
                        <div className="flex items-center justify-between gap-2 text-xs">
                          <span className="truncate font-medium" title={ref.filename}>
                            {ref.filename}
                          </span>
                          <div className="flex shrink-0 items-center gap-0.5" title="参考权重 1~3">
                            {[1, 2, 3].map((w) => (
                              <button
                                key={w}
                                type="button"
                                onClick={async (e) => {
                                  e.stopPropagation()
                                  await apiJson(`/api/refs/${ref.id}`, 'PATCH', { weight: w })
                                  await onRefresh()
                                }}
                                className="cursor-pointer"
                              >
                                <Star
                                  className={`h-3.5 w-3.5 ${
                                    w <= ref.weight ? 'fill-amber-400 text-amber-400' : 'text-slate-400'
                                  }`}
                                />
                              </button>
                            ))}
                          </div>
                        </div>

                        <input
                          value={draftNote}
                          onClick={(e) => e.stopPropagation()}
                          onChange={(e) => setNoteDrafts((m) => ({ ...m, [ref.id]: e.target.value }))}
                          onKeyDown={async (e) => {
                            if (e.key === 'Enter') {
                              e.currentTarget.blur()
                            }
                          }}
                          onBlur={async () => {
                            if (draftNote !== ref.note) {
                              await apiJson(`/api/refs/${ref.id}`, 'PATCH', { note: draftNote })
                              await onRefresh()
                              notify('已保存参考图备注')
                            }
                          }}
                          placeholder="备注（如：只学屋顶形制、只学水雾光影），回车保存"
                          className="card-surface w-full rounded-md px-2 py-1 text-xs"
                        />

                        <label
                          onClick={(e) => e.stopPropagation()}
                          className="text-muted flex items-center gap-1.5 text-[11px] cursor-pointer"
                        >
                          <input
                            type="checkbox"
                            checked={ref.has_watermark}
                            onChange={async (e) => {
                              await apiJson(`/api/refs/${ref.id}`, 'PATCH', { has_watermark: e.target.checked })
                              await onRefresh()
                            }}
                          />
                          含水印/文字（提示词自动声明忽略）
                          {ref.crop_box && <span className="ml-auto text-emerald-500">已裁剪</span>}
                        </label>
                      </div>
                    </div>
                  )
                })}
              </div>
            </ImageDropZone>
          )
        })}
      </div>

      <CropModal
        refItem={cropTarget}
        onClose={() => setCropTarget(null)}
        onApply={async (id, box) => {
          await apiJson(`/api/refs/${id}`, 'PATCH', { crop_box: box })
          await onRefresh()
          notify('已应用裁剪')
        }}
        onReset={async (id) => {
          await apiJson(`/api/refs/${id}`, 'PATCH', { reset_crop: true })
          await onRefresh()
          notify('已恢复原图')
        }}
      />
    </div>
  )
}
