import React, { useEffect, useState } from 'react'
import { Code2, FileText, History, Plus, Save, Trash2 } from 'lucide-react'
import { AppSettings, ProjectDetail, StyleBibleContent } from '../types'
import { apiJson } from '../api'

interface StyleBiblePageProps {
  detail: ProjectDetail
  settings: AppSettings
  onRefresh: () => Promise<void>
  notify: (msg: string) => void
}

export const StyleBiblePage: React.FC<StyleBiblePageProps> = ({
  detail,
  settings,
  onRefresh,
  notify,
}) => {
  const [selectedIdx, setSelectedIdx] = useState(0)
  const [viewMode, setViewMode] = useState<'form' | 'json'>('form')
  const [draft, setDraft] = useState<StyleBibleContent | null>(null)
  const [jsonText, setJsonText] = useState('')
  const [saving, setSaving] = useState(false)

  const currentBible = detail.bibles[selectedIdx] || null

  useEffect(() => {
    if (currentBible) {
      setDraft(structuredClone(currentBible.content))
      setJsonText(JSON.stringify(currentBible.content, null, 2))
    } else {
      setDraft(null)
      setJsonText('')
    }
  }, [currentBible?.id])

  const handleSave = async () => {
    setSaving(true)
    try {
      let payload: StyleBibleContent
      if (viewMode === 'json') {
        payload = JSON.parse(jsonText)
      } else if (draft) {
        payload = draft
      } else {
        return
      }
      const saved = await apiJson<any>(`/api/projects/${detail.project.id}/bibles`, 'POST', {
        content: payload,
        summary_zh: payload.summary_zh,
      })
      await onRefresh()
      setSelectedIdx(0)
      notify(`已保存为 Style Bible v${saved.version}`)
    } catch (err: any) {
      notify(err?.message || 'JSON 格式错误或保存失败')
    } finally {
      setSaving(false)
    }
  }

  const loadPreset = async (presetId: string) => {
    const saved = await apiJson<any>(`/api/projects/${detail.project.id}/bibles/load-preset/${presetId}`, 'POST')
    await onRefresh()
    setSelectedIdx(0)
    notify(`已载入基准预设，生成 Style Bible v${saved.version}`)
  }

  const presets = Object.values(settings.render_presets || {})

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">风格规范（Style Bible）</h1>
          <p className="text-muted text-sm">主美解析参考后生成的结构化规范，所有生成与审稿均以此为唯一准绳；每次修改自动递增版本。</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {detail.bibles.length > 0 && (
            <label className="panel-elevated inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs">
              <History className="h-3.5 w-3.5" />
              <select
                value={selectedIdx}
                onChange={(e) => setSelectedIdx(Number(e.target.value))}
                className="bg-transparent outline-none"
              >
                {detail.bibles.map((b, i) => (
                  <option key={b.id} value={i}>
                    v{b.version} ({b.created_by})
                  </option>
                ))}
              </select>
            </label>
          )}
          <div className="panel-elevated inline-flex rounded-xl p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setViewMode('form')}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 cursor-pointer ${
                viewMode === 'form' ? 'bg-[var(--accent-color)] text-white' : ''
              }`}
            >
              <FileText className="h-3.5 w-3.5" /> 表单视图
            </button>
            <button
              type="button"
              onClick={() => {
                if (draft) setJsonText(JSON.stringify(draft, null, 2))
                setViewMode('json')
              }}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 cursor-pointer ${
                viewMode === 'json' ? 'bg-[var(--accent-color)] text-white' : ''
              }`}
            >
              <Code2 className="h-3.5 w-3.5" /> JSON 视图
            </button>
          </div>
          {draft && (
            <button
              type="button"
              disabled={saving}
              onClick={handleSave}
              className="inline-flex items-center gap-1.5 rounded-xl bg-[var(--accent-color)] px-4 py-2 text-xs font-medium text-white cursor-pointer"
            >
              <Save className="h-3.5 w-3.5" /> 保存为新版本
            </button>
          )}
        </div>
      </div>

      {!draft ? (
        <div className="card-surface space-y-4 rounded-2xl p-8 text-center">
          <p className="text-muted text-sm">当前项目还没有 Style Bible。请先在「参考板」点击解析，或载入内置基准模板：</p>
          <div className="flex flex-wrap justify-center gap-3">
            {(settings.sample_bibles || []).map((sb) => (
              <button
                key={sb.id}
                type="button"
                onClick={() => loadPreset(sb.id)}
                className="panel-elevated rounded-xl px-4 py-2 text-xs font-medium hover:border-[var(--accent-color)] cursor-pointer"
              >
                载入：{sb.name}
              </button>
            ))}
          </div>
        </div>
      ) : viewMode === 'json' ? (
        <div className="card-surface rounded-2xl p-4">
          <textarea
            rows={26}
            value={jsonText}
            onChange={(e) => setJsonText(e.target.value)}
            className="panel-elevated w-full rounded-xl p-3 font-mono text-xs"
          />
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {/* 总纲 + 设计 */}
          <div className="card-surface space-y-4 rounded-2xl p-4">
            <h2 className="text-sm font-semibold">1. 总纲与建筑设计规范（Design）</h2>
            <div>
              <label className="text-muted mb-1 block text-xs">一句话风格总结</label>
              <textarea
                rows={2}
                value={draft.summary_zh}
                onChange={(e) => setDraft({ ...draft, summary_zh: e.target.value })}
                className="panel-elevated w-full rounded-lg px-3 py-2 text-sm"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-muted mb-1 block text-xs">风格流派</label>
                <input
                  value={draft.design.genre}
                  onChange={(e) => setDraft({ ...draft, design: { ...draft.design, genre: e.target.value } })}
                  className="panel-elevated w-full rounded-lg px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="text-muted mb-1 block text-xs">
                  夸张变形等级：{draft.design.exaggeration_level} / 5
                </label>
                <input
                  type="range"
                  min={0}
                  max={5}
                  value={draft.design.exaggeration_level}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      design: { ...draft.design, exaggeration_level: Number(e.target.value) },
                    })
                  }
                  className="w-full"
                />
              </div>
              <div>
                <label className="text-muted mb-1 block text-xs">屋顶占建筑高度比例</label>
                <input
                  type="number"
                  step={0.05}
                  min={0.1}
                  max={0.8}
                  value={draft.design.proportion.roof_to_height_ratio}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      design: {
                        ...draft.design,
                        proportion: { ...draft.design.proportion, roof_to_height_ratio: Number(e.target.value) },
                      },
                    })
                  }
                  className="panel-elevated w-full rounded-lg px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="text-muted mb-1 block text-xs">体量敦实感</label>
                <input
                  value={draft.design.proportion.building_chunkiness}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      design: {
                        ...draft.design,
                        proportion: { ...draft.design.proportion, building_chunkiness: e.target.value },
                      },
                    })
                  }
                  className="panel-elevated w-full rounded-lg px-3 py-1.5 text-sm"
                />
              </div>
            </div>
            <div>
              <label className="text-muted mb-1 block text-xs">比例与变形说明</label>
              <textarea
                rows={2}
                value={draft.design.proportion.notes}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    design: { ...draft.design, proportion: { ...draft.design.proportion, notes: e.target.value } },
                  })
                }
                className="panel-elevated w-full rounded-lg px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="text-muted mb-1 block text-xs">轮廓与造型语言说明</label>
              <input
                value={draft.design.silhouette_notes}
                onChange={(e) => setDraft({ ...draft, design: { ...draft.design, silhouette_notes: e.target.value } })}
                className="panel-elevated w-full rounded-lg px-3 py-1.5 text-xs"
              />
            </div>
          </div>

          {/* 美术表现 + 色板 */}
          <div className="card-surface space-y-4 rounded-2xl p-4">
            <h2 className="text-sm font-semibold">2. 光影、色板与材质表现（Render）</h2>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-muted mb-1 block text-xs">默认渲染预设</label>
                <select
                  value={draft.render.preset}
                  onChange={(e) => setDraft({ ...draft, render: { ...draft.render, preset: e.target.value } })}
                  className="panel-elevated w-full rounded-lg px-3 py-1.5 text-sm"
                >
                  {presets.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.label_zh}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="text-muted mb-1 block text-xs">光影色温关系</label>
                <input
                  value={draft.render.light_temp}
                  onChange={(e) => setDraft({ ...draft, render: { ...draft.render, light_temp: e.target.value } })}
                  className="panel-elevated w-full rounded-lg px-3 py-1.5 text-sm"
                />
              </div>
            </div>

            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <span className="text-muted text-xs">主色板（程序 KMeans 真实提取，可调色与改角色）</span>
                <button
                  type="button"
                  onClick={() =>
                    setDraft({
                      ...draft,
                      render: {
                        ...draft.render,
                        palette: [...draft.render.palette, { hex: '#889999', role: '新增色', ratio: 0.1 }],
                      },
                    })
                  }
                  className="inline-flex items-center gap-1 text-xs text-[var(--accent-color)] cursor-pointer"
                >
                  <Plus className="h-3.5 w-3.5" /> 加一色
                </button>
              </div>
              {/* 占比条 */}
              <div className="mb-2 flex h-5 overflow-hidden rounded-lg border border-[var(--border-subtle)]">
                {draft.render.palette.map((c, idx) => (
                  <div
                    key={idx}
                    style={{ backgroundColor: c.hex, width: `${Math.max(4, c.ratio * 100)}%` }}
                    title={`${c.hex} · ${c.role} (${Math.round(c.ratio * 100)}%)`}
                  />
                ))}
              </div>
              <div className="space-y-1.5">
                {draft.render.palette.map((c, idx) => (
                  <div key={idx} className="flex items-center gap-2 text-xs">
                    <input
                      type="color"
                      value={c.hex}
                      onChange={(e) => {
                        const next = [...draft.render.palette]
                        next[idx] = { ...next[idx], hex: e.target.value.toUpperCase() }
                        setDraft({ ...draft, render: { ...draft.render, palette: next } })
                      }}
                      className="h-7 w-9 cursor-pointer rounded border-0 bg-transparent"
                    />
                    <code className="w-16 font-mono text-[11px]">{c.hex}</code>
                    <input
                      value={c.role}
                      onChange={(e) => {
                        const next = [...draft.render.palette]
                        next[idx] = { ...next[idx], role: e.target.value }
                        setDraft({ ...draft, render: { ...draft.render, palette: next } })
                      }}
                      className="panel-elevated flex-1 rounded px-2 py-1 text-xs"
                    />
                    <span className="text-muted w-10 text-right">{Math.round(c.ratio * 100)}%</span>
                    <button
                      type="button"
                      onClick={() => {
                        const next = draft.render.palette.filter((_, i) => i !== idx)
                        setDraft({ ...draft, render: { ...draft.render, palette: next } })
                      }}
                      className="text-muted hover:text-rose-500 cursor-pointer"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-muted mb-1 block text-xs">材质表现手法</label>
                <textarea
                  rows={2}
                  value={draft.render.material_approach}
                  onChange={(e) => setDraft({ ...draft, render: { ...draft.render, material_approach: e.target.value } })}
                  className="panel-elevated w-full rounded-lg px-2.5 py-1.5 text-xs"
                />
              </div>
              <div>
                <label className="text-muted mb-1 block text-xs">空气透视与氛围</label>
                <textarea
                  rows={2}
                  value={draft.render.atmosphere}
                  onChange={(e) => setDraft({ ...draft, render: { ...draft.render, atmosphere: e.target.value } })}
                  className="panel-elevated w-full rounded-lg px-2.5 py-1.5 text-xs"
                />
              </div>
            </div>
          </div>

          {/* 内容与提示词片段 */}
          <div className="card-surface space-y-3 rounded-2xl p-4 lg:col-span-2">
            <h2 className="text-sm font-semibold">3. 内容要素与提示词基底（Content & Prompt Fragments）</h2>
            <div className="grid gap-3 md:grid-cols-3">
              <div>
                <label className="text-muted mb-1 block text-xs">山石地形特征</label>
                <input
                  value={draft.content.rocks_terrain}
                  onChange={(e) => setDraft({ ...draft, content: { ...draft.content, rocks_terrain: e.target.value } })}
                  className="panel-elevated w-full rounded-lg px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label className="text-muted mb-1 block text-xs">水体形态备注</label>
                <input
                  value={draft.content.water.notes}
                  onChange={(e) =>
                    setDraft({ ...draft, content: { ...draft.content, water: { ...draft.content.water, notes: e.target.value } } })
                  }
                  className="panel-elevated w-full rounded-lg px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label className="text-muted mb-1 block text-xs">植被分布规律</label>
                <input
                  value={draft.content.vegetation.distribution}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      content: { ...draft.content, vegetation: { ...draft.content.vegetation, distribution: e.target.value } },
                    })
                  }
                  className="panel-elevated w-full rounded-lg px-3 py-1.5 text-xs"
                />
              </div>
            </div>
            <div className="grid gap-3 md:grid-cols-2">
              <div>
                <label className="text-muted mb-1 block text-xs">英文正向强化词</label>
                <textarea
                  rows={3}
                  value={draft.prompt_fragments.en_positive}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      prompt_fragments: { ...draft.prompt_fragments, en_positive: e.target.value },
                    })
                  }
                  className="panel-elevated w-full rounded-lg px-3 py-2 font-mono text-xs"
                />
              </div>
              <div>
                <label className="text-muted mb-1 block text-xs">负面约束（不要什么）</label>
                <textarea
                  rows={3}
                  value={draft.prompt_fragments.negative}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      prompt_fragments: { ...draft.prompt_fragments, negative: e.target.value },
                    })
                  }
                  className="panel-elevated w-full rounded-lg px-3 py-2 font-mono text-xs"
                />
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
