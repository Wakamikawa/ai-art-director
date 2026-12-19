import React, { useEffect, useState } from 'react'
import { Download, Eye, Layers, Plus, Save, Trash2 } from 'lucide-react'
import { ProjectDetail, SceneItem, SketchItem } from '../types'
import { apiFetch, apiJson } from '../api'
import { ImageDropZone } from '../components/ImageDropZone'
import { ModalDialog } from '../components/ModalDialog'

interface SceneSketchPageProps {
  detail: ProjectDetail
  activeSceneId: number | null
  onSelectScene: (id: number) => void
  onRefresh: () => Promise<void>
  onGoGenerate: () => void
  notify: (msg: string) => void
}

const SKETCH_TYPE_OPTIONS = [
  { value: 'topdown', label: '俯视关卡图（Top-down）' },
  { value: 'birdseye', label: '透视鸟瞰（Birdseye）' },
  { value: 'axonometric', label: '轴测/等轴图（无透视消失点）' },
  { value: 'perspective', label: '玩家透视速写（Perspective）' },
]

export const SceneSketchPage: React.FC<SceneSketchPageProps> = ({
  detail,
  activeSceneId,
  onSelectScene,
  onRefresh,
  onGoGenerate,
  notify,
}) => {
  const scene: SceneItem | undefined =
    detail.scenes.find((s) => s.id === activeSceneId) || detail.scenes[0]
  const [promptZh, setPromptZh] = useState('')
  const [contentNotes, setContentNotes] = useState('')
  const [buildingLines, setBuildingLines] = useState('')
  const [sceneName, setSceneName] = useState('')
  const [previewMode, setPreviewMode] = useState<Record<number, 'orig' | 'overlay' | 'lineart'>>({})
  const [legendOpen, setLegendOpen] = useState(false)
  const [uploading, setUploading] = useState(false)

  useEffect(() => {
    if (!scene) return
    setSceneName(scene.name)
    setPromptZh(scene.prompt_zh)
    setContentNotes(scene.content_notes_zh)
    const lines = Object.entries(scene.building_map || {})
      .map(([k, v]) => `${k}=${v}`)
      .join('\n')
    setBuildingLines(lines)
  }, [scene?.id])

  const parseBuildingMap = (txt: string): Record<string, string> => {
    const out: Record<string, string> = {}
    for (const line of txt.split(/\r?\n/)) {
      const idx = line.indexOf('=')
      if (idx > 0) {
        const k = line.slice(0, idx).trim()
        const v = line.slice(idx + 1).trim()
        if (k && v) out[k] = v
      }
    }
    return out
  }

  const saveScene = async () => {
    if (!scene) return
    await apiJson(`/api/scenes/${scene.id}`, 'PATCH', {
      name: sceneName,
      prompt_zh: promptZh,
      content_notes_zh: contentNotes,
      building_map: parseBuildingMap(buildingLines),
    })
    await onRefresh()
    notify('场景设定已保存')
  }

  const uploadSketchFiles = async (files: File[]) => {
    if (!files.length) return
    setUploading(true)
    try {
      const fd = new FormData()
      if (scene) fd.append('scene_id', String(scene.id))
      for (const f of files) fd.append('files', f)
      await apiFetch(`/api/projects/${detail.project.id}/sketches`, { method: 'POST', body: fd })
      await onRefresh()
      notify(`已导入并解析 ${files.length} 张草图/白盒截图`)
    } catch (err: any) {
      notify(err?.message || '草图导入失败')
    } finally {
      setUploading(false)
    }
  }

  const uploadSketchUrl = async (url: string) => {
    setUploading(true)
    try {
      await apiJson(`/api/projects/${detail.project.id}/sketches/from-url`, 'POST', {
        url,
        scene_id: scene?.id ?? null,
      })
      await onRefresh()
      notify('已从链接导入草图')
    } catch (err: any) {
      notify(err?.message || '草图链接下载失败')
    } finally {
      setUploading(false)
    }
  }

  // 在场景需求框里 Ctrl+V 粘贴图片 -> 自动作为“补充参考图”导入
  const handleTextareaPaste = async (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const items = Array.from(e.clipboardData?.items || [])
    const imgFiles: File[] = []
    for (const it of items) {
      if (it.type.startsWith('image/')) {
        const f = it.getAsFile()
        if (f) imgFiles.push(new File([f], `scene_supplement_${Date.now()}.png`, { type: f.type || 'image/png' }))
      }
    }
    if (imgFiles.length > 0) {
      e.preventDefault()
      const fd = new FormData()
      fd.append('category', 'supplement')
      for (const f of imgFiles) fd.append('files', f)
      await apiFetch(`/api/projects/${detail.project.id}/refs`, { method: 'POST', body: fd })
      await onRefresh()
      notify('已将粘贴的图片归入「补充参考图」')
    }
  }

  // 全局粘贴草图
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const target = e.target as HTMLElement | null
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) return
      const items = Array.from(e.clipboardData?.items || [])
      const files: File[] = []
      for (const it of items) {
        if (it.type.startsWith('image/')) {
          const f = it.getAsFile()
          if (f) files.push(new File([f], `sketch_${Date.now()}.png`, { type: f.type || 'image/png' }))
        }
      }
      if (files.length > 0) {
        e.preventDefault()
        uploadSketchFiles(files)
      }
    }
    window.addEventListener('paste', onPaste)
    return () => window.removeEventListener('paste', onPaste)
  }, [scene?.id, detail.project.id])

  const sceneSketches = detail.sketches.filter((sk) => !scene || sk.scene_id === scene.id || sk.scene_id === null)

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">场景设定与手绘/白盒草图</h1>
          <p className="text-muted text-sm">支持俯视色块地图、鸟瞰、轴测（无消失点锁定）与透视白盒截图，搭配提示词注入建筑用途。</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setLegendOpen(true)}
            className="panel-elevated inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-medium cursor-pointer"
          >
            <Eye className="h-3.5 w-3.5" /> 色块语义约定与色板下载
          </button>
          <button
            type="button"
            onClick={async () => {
              const s = await apiJson<SceneItem>(`/api/projects/${detail.project.id}/scenes`, 'POST', {
                name: `场景 ${detail.scenes.length + 1}`,
              })
              await onRefresh()
              onSelectScene(s.id)
            }}
            className="panel-elevated inline-flex items-center gap-1 rounded-xl px-3 py-2 text-xs font-medium cursor-pointer"
          >
            <Plus className="h-3.5 w-3.5" /> 新建场景
          </button>
        </div>
      </div>

      {/* 场景切换标签 */}
      <div className="flex flex-wrap gap-2">
        {detail.scenes.map((s) => (
          <button
            key={s.id}
            type="button"
            onClick={() => onSelectScene(s.id)}
            className={`rounded-xl px-3.5 py-1.5 text-xs font-medium cursor-pointer ${
              scene?.id === s.id ? 'bg-[var(--accent-color)] text-white' : 'panel-elevated'
            }`}
          >
            {s.name}
          </button>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-12">
        {/* 左侧：草图导入与识别预览 */}
        <div className="space-y-4 lg:col-span-7">
          <ImageDropZone
            zoneId="sketch"
            title={`草图 / 白盒截图 (${sceneSketches.length})`}
            subtitle="拖入或 Ctrl+V 粘贴俯视关卡图、3D 白盒视角图、轴测图或手绘速写"
            active={true}
            onActivate={() => {}}
            onFiles={uploadSketchFiles}
            onUrl={uploadSketchUrl}
          >
            {uploading && <progress aria-label="草图上传进度" className="mb-3 w-full" />}
            <div className="grid gap-3 sm:grid-cols-2">
              {sceneSketches.map((sk: SketchItem) => {
                const mode = previewMode[sk.id] || (sk.uses_color_legend && sk.overlay_url ? 'overlay' : 'orig')
                const imgSrc =
                  mode === 'overlay' && sk.overlay_url
                    ? sk.overlay_url
                    : mode === 'lineart' && sk.lineart_url
                      ? sk.lineart_url
                      : sk.file_url
                return (
                  <div key={sk.id} className="panel-elevated overflow-hidden rounded-xl">
                    <div className="relative aspect-[16/10] bg-black/30">
                      <img src={imgSrc} alt={sk.filename} className="h-full w-full object-contain" />
                      <div className="absolute top-1.5 right-1.5 flex gap-1">
                        <button
                          type="button"
                          onClick={() => setPreviewMode((m) => ({ ...m, [sk.id]: 'orig' }))}
                          className={`rounded px-1.5 py-0.5 text-[10px] cursor-pointer ${mode === 'orig' ? 'bg-[var(--accent-color)] text-white' : 'bg-black/65 text-white'}`}
                        >
                          原图
                        </button>
                        {sk.overlay_url && (
                          <button
                            type="button"
                            onClick={() => setPreviewMode((m) => ({ ...m, [sk.id]: 'overlay' }))}
                            className={`rounded px-1.5 py-0.5 text-[10px] cursor-pointer ${mode === 'overlay' ? 'bg-[var(--accent-color)] text-white' : 'bg-black/65 text-white'}`}
                          >
                            色块识别
                          </button>
                        )}
                        {sk.lineart_url && (
                          <button
                            type="button"
                            onClick={() => setPreviewMode((m) => ({ ...m, [sk.id]: 'lineart' }))}
                            className={`rounded px-1.5 py-0.5 text-[10px] cursor-pointer ${mode === 'lineart' ? 'bg-[var(--accent-color)] text-white' : 'bg-black/65 text-white'}`}
                          >
                            线稿
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={async () => {
                            await apiJson(`/api/sketches/${sk.id}`, 'DELETE')
                            await onRefresh()
                          }}
                          className="rounded bg-black/65 p-1 text-rose-300 cursor-pointer"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    </div>
                    <div className="space-y-2 p-2.5 text-xs">
                      <div className="truncate font-medium" title={sk.filename}>
                        {sk.filename}
                      </div>
                      <select
                        value={sk.sketch_type}
                        onChange={async (e) => {
                          await apiJson(`/api/sketches/${sk.id}`, 'PATCH', { sketch_type: e.target.value })
                          await onRefresh()
                          notify('已切换草图类型并刷新构图约束')
                        }}
                        className="card-surface w-full rounded px-2 py-1 text-xs"
                      >
                        {SKETCH_TYPE_OPTIONS.map((o) => (
                          <option key={o.value} value={o.value}>
                            {o.label}
                          </option>
                        ))}
                      </select>
                      <label className="text-muted flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={sk.uses_color_legend}
                          onChange={async (e) => {
                            await apiJson(`/api/sketches/${sk.id}`, 'PATCH', {
                              uses_color_legend: e.target.checked,
                            })
                            await onRefresh()
                          }}
                        />
                        启用色块语义自动识别（§6.2）
                      </label>
                      {sk.analysis?.color_legend?.summary_zh && (
                        <p className="rounded bg-emerald-500/10 p-1.5 text-[11px] text-emerald-600 dark:text-emerald-300">
                          {sk.analysis.color_legend.summary_zh}
                        </p>
                      )}
                      {sk.sketch_type === 'axonometric' && (
                        <p className="rounded bg-sky-500/10 p-1.5 text-[11px] text-sky-600 dark:text-sky-300">
                          已锁定轴测平行投影约束（无透视消失点）
                        </p>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </ImageDropZone>
        </div>

        {/* 右侧：场景内容与建筑设定注入 */}
        <div className="card-surface space-y-3 rounded-2xl p-4 lg:col-span-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">场景需求与内容注入</h2>
            <button
              type="button"
              onClick={saveScene}
              className="inline-flex items-center gap-1 rounded-lg bg-[var(--accent-color)] px-3 py-1.5 text-xs font-medium text-white cursor-pointer"
            >
              <Save className="h-3.5 w-3.5" /> 保存设定
            </button>
          </div>
          <div>
            <label className="text-muted mb-1 block text-xs">场景名称</label>
            <input
              value={sceneName}
              onChange={(e) => setSceneName(e.target.value)}
              className="panel-elevated w-full rounded-lg px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="text-muted mb-1 block text-xs">
              核心提示词 / 镜头与氛围需求（框内 Ctrl+V 粘贴图片可归入补充参考图）
            </label>
            <textarea
              rows={4}
              value={promptZh}
              onPaste={handleTextareaPaste}
              onChange={(e) => setPromptZh(e.target.value)}
              placeholder="例如：45°鸟瞰双峰断桥与山巅巨树古殿，冷青灰水雾逆光，屋顶可行走、悬崖栈道与坠珠藤钩索点清晰可读"
              className="panel-elevated w-full rounded-lg px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="text-muted mb-1 block text-xs">内容参考注入（关卡玩法、建筑用途、植被/山石/水体形态）</label>
            <textarea
              rows={5}
              value={contentNotes}
              onPaste={handleTextareaPaste}
              onChange={(e) => setContentNotes(e.target.value)}
              placeholder="当内容参考不传图而是通过文字设定注入时，写在这里"
              className="panel-elevated w-full rounded-lg px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="text-muted mb-1 block text-xs">建筑编号含义表（每行一条：编号=用途）</label>
            <textarea
              rows={4}
              value={buildingLines}
              onChange={(e) => setBuildingLines(e.target.value)}
              placeholder={'1=山麓浅滩暗木关门与肋骨拱门\n2=白骨古墓坪中轴山门\n3=跨谷6m断桥与火油亭机关\n4=山腰接引殿\n5=山巅多层暗木主殿与白髓巨树'}
              className="panel-elevated w-full rounded-lg px-3 py-2 font-mono text-xs"
            />
          </div>
          <button
            type="button"
            onClick={async () => {
              await saveScene()
              onGoGenerate()
            }}
            className="w-full rounded-xl bg-[var(--accent-color)] py-2.5 text-sm font-medium text-white cursor-pointer"
          >
            保存并前往组装生成任务单 →
          </button>
        </div>
      </div>

      <ModalDialog open={legendOpen} onClose={() => setLegendOpen(false)} title="手绘地图色块语义约定与工具包" widthClass="w-[min(94vw,860px)]">
        <div className="space-y-4">
          <img
            src="/api/assets/legend/sketch_color_legend_example.png"
            alt="色块语义约定示例图"
            className="w-full rounded-lg border border-[var(--border-subtle)]"
          />
          <div className="flex flex-wrap gap-2 text-xs">
            {[
              { file: 'sketch_color_legend_example.png', label: '下载示例图 PNG' },
              { file: 'sketch_color_legend_example.svg', label: '下载示例图 SVG' },
              { file: 'blank_topdown_template.png', label: '下载空白网格模板' },
              { file: 'ai_art_director.ase', label: '下载 Photoshop 色板 (.ase)' },
              { file: 'ai_art_director.gpl', label: '下载 Krita/GIMP 色板 (.gpl)' },
            ].map((dl) => (
              <a
                key={dl.file}
                href={`/api/assets/legend/${dl.file}`}
                download={dl.file}
                className="panel-elevated inline-flex items-center gap-1.5 rounded-lg px-3 py-2 font-medium hover:border-[var(--accent-color)]"
              >
                <Download className="h-3.5 w-3.5" /> {dl.label}
              </a>
            ))}
          </div>
        </div>
      </ModalDialog>
    </div>
  )
}
