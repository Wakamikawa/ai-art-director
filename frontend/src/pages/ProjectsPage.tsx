import React, { useState } from 'react'
import { Copy, FolderPlus, Image as ImageIcon, Layers, Sparkles } from 'lucide-react'
import { Project } from '../types'
import { ModalDialog } from '../components/ModalDialog'
import { apiJson } from '../api'

interface ProjectsPageProps {
  projects: Project[]
  currentProjectId: number | null
  onSelect: (id: number) => void
  onRefresh: () => Promise<void>
  notify: (msg: string) => void
}

export const ProjectsPage: React.FC<ProjectsPageProps> = ({
  projects,
  currentProjectId,
  onSelect,
  onRefresh,
  notify,
}) => {
  const [createOpen, setCreateOpen] = useState(false)
  const [name, setName] = useState('')
  const [desc, setDesc] = useState('')
  const [saving, setSaving] = useState(false)

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!name.trim()) return
    setSaving(true)
    try {
      const p = await apiJson<Project>('/api/projects', 'POST', { name: name.trim(), description: desc.trim() })
      await onRefresh()
      onSelect(p.id)
      setName('')
      setDesc('')
      setCreateOpen(false)
      notify(`已新建项目「${p.name}」`)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">场景概念项目</h1>
          <p className="text-muted text-sm">每个项目独立管理三类参考图、风格规范（Style Bible）、白盒/草图与概念图版本库。</p>
        </div>
        <button
          type="button"
          onClick={() => setCreateOpen(true)}
          className="inline-flex items-center gap-2 rounded-xl bg-[var(--accent-color)] px-4 py-2.5 text-sm font-medium text-white hover:opacity-95 cursor-pointer"
        >
          <FolderPlus className="h-4 w-4" /> 新建项目
        </button>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {projects.map((p) => {
          const isCur = p.id === currentProjectId
          return (
            <div
              key={p.id}
              onClick={() => onSelect(p.id)}
              className={`card-surface group flex cursor-pointer flex-col overflow-hidden rounded-2xl transition hover:border-[var(--accent-color)] ${
                isCur ? 'ring-2 ring-[var(--accent-color)]' : ''
              }`}
            >
              <div className="relative aspect-[16/9] w-full overflow-hidden bg-[var(--bg-elevated)]">
                {p.cover_url ? (
                  <img src={p.cover_url} alt={p.name} className="h-full w-full object-cover transition group-hover:scale-[1.02]" />
                ) : (
                  <div className="text-muted flex h-full items-center justify-center gap-2 text-xs">
                    <Sparkles className="h-4 w-4" /> 暂无封面 · 拖入参考开始创作
                  </div>
                )}
                {isCur && (
                  <span className="absolute top-2.5 left-2.5 rounded-full bg-[var(--accent-color)] px-2.5 py-0.5 text-[11px] font-semibold text-white">
                    当前打开
                  </span>
                )}
              </div>
              <div className="flex flex-1 flex-col p-4">
                <h2 className="font-semibold">{p.name}</h2>
                <p className="text-muted mt-1 line-clamp-2 flex-1 text-xs">{p.description || '无描述'}</p>
                <div className="text-muted mt-3 flex items-center justify-between border-t border-[var(--border-subtle)] pt-3 text-xs">
                  <div className="flex items-center gap-3">
                    <span className="inline-flex items-center gap-1">
                      <Layers className="h-3.5 w-3.5" /> 参考 {p.ref_count ?? 0}
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <ImageIcon className="h-3.5 w-3.5" /> 概念图 {p.image_count ?? 0}
                    </span>
                    <span>Bible v{p.bible_version ?? 0}</span>
                  </div>
                  <button
                    type="button"
                    title="复制项目"
                    onClick={async (e) => {
                      e.stopPropagation()
                      await apiJson(`/api/projects/${p.id}/duplicate`, 'POST')
                      await onRefresh()
                      notify(`已复制项目「${p.name}」`)
                    }}
                    className="rounded p-1 hover:bg-[var(--bg-elevated)] cursor-pointer"
                  >
                    <Copy className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            </div>
          )
        })}
      </div>

      <ModalDialog open={createOpen} onClose={() => setCreateOpen(false)} title="新建场景概念项目">
        <form onSubmit={handleCreate} className="space-y-4">
          <div>
            <label className="mb-1 block text-xs font-medium">项目名称</label>
            <input
              required
              autoFocus
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="例如：幽谷古刹 · 类只狼山地关卡"
              className="panel-elevated w-full rounded-lg px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">项目世界观与美术定位（可选）</label>
            <textarea
              rows={3}
              value={desc}
              onChange={(e) => setDesc(e.target.value)}
              placeholder="例如：低饱和冷青灰厚涂风格，强调悬崖垂直攀爬与古木寺社奇观"
              className="panel-elevated w-full rounded-lg px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setCreateOpen(false)} className="panel-elevated rounded-lg px-4 py-2 text-sm cursor-pointer">
              取消
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-lg bg-[var(--accent-color)] px-4 py-2 text-sm font-medium text-white cursor-pointer"
            >
              {saving ? '创建中…' : '创建并进入'}
            </button>
          </div>
        </form>
      </ModalDialog>
    </div>
  )
}
