import React, { useEffect, useState } from 'react'
import { CheckCircle2, Columns2, Download, GitBranch, Heart, Paintbrush, RefreshCw, Star } from 'lucide-react'
import { GeneratedImage, ProjectDetail, ReviewIssue } from '../types'
import { apiJson } from '../api'
import { RadarChart } from '../components/RadarChart'
import { MaskCanvasModal } from '../components/MaskCanvasModal'

interface GalleryReviewPageProps {
  detail: ProjectDetail
  onRefresh: () => Promise<void>
  notify: (msg: string) => void
}

export const GalleryReviewPage: React.FC<GalleryReviewPageProps> = ({ detail, onRefresh, notify }) => {
  const [selectedId, setSelectedId] = useState<number | null>(detail.images[0]?.id ?? null)
  const [compareMode, setCompareMode] = useState(false)
  const [hoveredIssue, setHoveredIssue] = useState<ReviewIssue | null>(null)
  const [maskModalOpen, setMaskModalOpen] = useState(false)
  const [quickFeedback, setQuickFeedback] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!selectedId && detail.images.length > 0) {
      setSelectedId(detail.images[0].id)
    }
  }, [detail.images.length])

  const activeImg: GeneratedImage | undefined =
    detail.images.find((i) => i.id === selectedId) || detail.images[0]
  const latestReview = activeImg?.reviews?.[0]
  const parentImg = activeImg?.parent_id ? detail.images.find((i) => i.id === activeImg.parent_id) : undefined
  const compareLeft = parentImg?.file_url || detail.sketches[0]?.file_url || ''

  // 构建版本树链（同根或父子关联）
  const relatedChain = activeImg
    ? detail.images
        .filter((im) => im.job_id === activeImg.job_id)
        .sort((a, b) => a.round_num - b.round_num || a.id - b.id)
    : []

  const handleEdit = async (instruction: string, maskDataUrl: string | null) => {
    if (!activeImg) return
    setBusy(true)
    try {
      const res = await apiJson<any>(`/api/images/${activeImg.id}/edit`, 'POST', {
        instruction,
        mask_data_url: maskDataUrl,
      })
      await onRefresh()
      if (res.queued_for_agent) {
        notify(`修改请求已提交 Agent 队列 (#${res.job?.id})`)
      } else if (res.image?.id) {
        setSelectedId(res.image.id)
        notify('已生成新修改版本并挂载至版本树')
      }
      setQuickFeedback('')
    } catch (err: any) {
      notify(err?.message || '修改提交失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">主美审稿画廊与版本树</h1>
          <p className="text-muted text-sm">对照 9 维评分雷达图与问题红框，直接用口语或遮罩局部重绘迭代；一键导出 PNG + 设计说明.md。</p>
        </div>
        {activeImg && (
          <div className="flex flex-wrap gap-2 text-xs">
            <button
              type="button"
              onClick={() => setCompareMode((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-2 font-medium cursor-pointer ${
                compareMode ? 'bg-[var(--accent-color)] text-white' : 'panel-elevated'
              }`}
            >
              <Columns2 className="h-3.5 w-3.5" /> {compareMode ? '退出并排对比' : '对比底图/上版本'}
            </button>
            <button
              type="button"
              onClick={() => setMaskModalOpen(true)}
              className="panel-elevated inline-flex items-center gap-1.5 rounded-xl px-3 py-2 font-medium cursor-pointer"
            >
              <Paintbrush className="h-3.5 w-3.5" /> 遮罩局部重绘
            </button>
            <button
              type="button"
              onClick={async () => {
                const res = await apiJson<any>(`/api/images/${activeImg.id}/export`, 'POST')
                notify(`已导出至：${res.export_dir}`)
              }}
              className="inline-flex items-center gap-1.5 rounded-xl bg-[var(--accent-color)] px-3.5 py-2 font-medium text-white cursor-pointer"
            >
              <Download className="h-3.5 w-3.5" /> 导出原图 + 设计说明.md
            </button>
          </div>
        )}
      </div>

      {!activeImg ? (
        <div className="card-surface text-muted rounded-2xl p-10 text-center text-sm">
          当前项目暂无概念图。请先在「生成任务单」页提交一次出图。
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-12">
          {/* 左：画布 + 问题框叠加 + 版本树 + 缩略图条 */}
          <div className="space-y-4 lg:col-span-8">
            <div className="card-surface overflow-hidden rounded-2xl p-3">
              {compareMode && compareLeft ? (
                <div className="grid gap-2 md:grid-cols-2">
                  <div>
                    <div className="text-muted mb-1 text-xs">{parentImg ? `父版本 #${parentImg.id}` : '参考草图/白盒'}</div>
                    <img src={compareLeft} alt="对照底图" className="w-full rounded-lg border border-[var(--border-subtle)]" />
                  </div>
                  <div>
                    <div className="text-muted mb-1 text-xs">当前版本 #{activeImg.id} · {activeImg.variant_label}</div>
                    <img src={activeImg.file_url} alt={activeImg.variant_label} className="w-full rounded-lg border border-[var(--border-subtle)]" />
                  </div>
                </div>
              ) : (
                <div className="relative overflow-hidden rounded-xl bg-black/30">
                  <img src={activeImg.file_url} alt={activeImg.variant_label} className="block w-full" />
                  {/* 审稿问题区域框叠加 */}
                  {(latestReview?.issues || []).map((iss, idx) => {
                    const [rx, ry, rw, rh] = iss.region || [0, 0, 0, 0]
                    const isHi = hoveredIssue === iss
                    return (
                      <div
                        key={idx}
                        style={{
                          left: `${rx * 100}%`,
                          top: `${ry * 100}%`,
                          width: `${rw * 100}%`,
                          height: `${rh * 100}%`,
                        }}
                        className={`pointer-events-none absolute rounded border-2 transition ${
                          isHi
                            ? 'border-rose-400 bg-rose-500/20 shadow-[0_0_0_2px_rgba(244,63,94,0.5)]'
                            : 'border-amber-400/75 bg-amber-400/5'
                        }`}
                      >
                        <span className="inline-block rounded-br bg-black/75 px-1.5 py-0.5 text-[10px] text-white">
                          #{idx + 1} {iss.dimension}
                        </span>
                      </div>
                    )
                  })}
                </div>
              )}

              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                <div>
                  <span className="font-semibold">
                    #{activeImg.id} · {activeImg.variant_label}
                  </span>
                  <span className="text-muted ml-2">
                    R{activeImg.round_num} · {activeImg.render_preset} · {activeImg.width}×{activeImg.height}
                  </span>
                </div>
                <div className="flex items-center gap-3">
                  <button
                    type="button"
                    onClick={async () => {
                      await apiJson(`/api/images/${activeImg.id}`, 'PATCH', { selected: !activeImg.selected })
                      await onRefresh()
                    }}
                    className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 cursor-pointer ${
                      activeImg.selected ? 'bg-rose-500/15 text-rose-500' : 'panel-elevated'
                    }`}
                  >
                    <Heart className={`h-3.5 w-3.5 ${activeImg.selected ? 'fill-rose-500' : ''}`} />
                    {activeImg.selected ? '已收藏选中' : '收藏'}
                  </button>
                  <div className="flex items-center gap-0.5">
                    {[1, 2, 3, 4, 5].map((n) => (
                      <button
                        key={n}
                        type="button"
                        onClick={async () => {
                          await apiJson(`/api/images/${activeImg.id}`, 'PATCH', { rating: n })
                          await onRefresh()
                        }}
                        className="cursor-pointer"
                      >
                        <Star
                          className={`h-4 w-4 ${n <= activeImg.rating ? 'fill-amber-400 text-amber-400' : 'text-slate-400'}`}
                        />
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            </div>

            {/* 版本演化树 */}
            <div className="card-surface space-y-2 rounded-2xl p-3">
              <div className="flex items-center gap-1.5 text-xs font-semibold">
                <GitBranch className="h-3.5 w-3.5 text-[var(--accent-color)]" /> 版本演化树与全部概念图 ({detail.images.length})
              </div>
              <div className="flex gap-2.5 overflow-x-auto pb-1">
                {detail.images.map((im) => {
                  const score = im.reviews?.[0]?.overall
                  return (
                    <button
                      key={im.id}
                      type="button"
                      onClick={() => setSelectedId(im.id)}
                      className={`panel-elevated w-40 shrink-0 overflow-hidden rounded-xl text-left cursor-pointer ${
                        im.id === activeImg.id ? 'ring-2 ring-[var(--accent-color)]' : ''
                      }`}
                    >
                      <div className="relative aspect-[16/9] bg-black/25">
                        <img src={im.thumb_url} alt={im.variant_label} className="h-full w-full object-cover" />
                        {score !== undefined && (
                          <span className="absolute right-1 bottom-1 rounded bg-black/75 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300">
                            {score} 分
                          </span>
                        )}
                        {im.parent_id && (
                          <span className="absolute top-1 left-1 rounded bg-sky-600/85 px-1 py-0.5 text-[10px] text-white">
                            ↳ 自 #{im.parent_id}
                          </span>
                        )}
                      </div>
                      <div className="truncate px-2 py-1.5 text-[11px] font-medium">{im.variant_label}</div>
                    </button>
                  )
                })}
              </div>
            </div>
          </div>

          {/* 右：主美 9 维审稿面板 + 快速甲方反馈 */}
          <div className="space-y-4 lg:col-span-4">
            <div className="card-surface space-y-3 rounded-2xl p-4">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold">AI 主美 9 维审稿报告</h2>
                <button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true)
                    try {
                      await apiJson(`/api/images/${activeImg.id}/review`, 'POST')
                      await onRefresh()
                      notify('已刷新审稿评分')
                    } finally {
                      setBusy(false)
                    }
                  }}
                  className="panel-elevated inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] cursor-pointer"
                >
                  <RefreshCw className="h-3 w-3" /> 重审
                </button>
              </div>

              {latestReview ? (
                <>
                  <div className="panel-elevated flex items-center justify-between rounded-xl px-3.5 py-2.5">
                    <div>
                      <div className="text-muted text-[11px]">综合评分（审稿：{latestReview.reviewer}）</div>
                      <div className="text-2xl font-bold text-[var(--accent-color)]">{latestReview.overall} / 10</div>
                    </div>
                    <CheckCircle2
                      className={`h-8 w-8 ${latestReview.overall >= 7 ? 'text-emerald-500' : 'text-amber-500'}`}
                    />
                  </div>

                  <RadarChart scores={latestReview.scores} />

                  <div className="space-y-2">
                    <div className="text-xs font-semibold">检出问题（悬停高亮图中红框）：</div>
                    {latestReview.issues.length === 0 ? (
                      <p className="text-muted text-xs">未检出明显违规项。</p>
                    ) : (
                      latestReview.issues.map((iss, i) => (
                        <div
                          key={i}
                          onMouseEnter={() => setHoveredIssue(iss)}
                          onMouseLeave={() => setHoveredIssue(null)}
                          className="panel-elevated cursor-pointer rounded-lg p-2 text-xs hover:border-rose-400"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-semibold">
                              #{i + 1} {iss.dimension}
                            </span>
                            <span
                              className={`rounded px-1.5 py-0.5 text-[10px] ${
                                iss.severity === 'high'
                                  ? 'bg-rose-500/20 text-rose-500'
                                  : iss.severity === 'medium'
                                    ? 'bg-amber-500/20 text-amber-500'
                                    : 'bg-slate-500/20 text-slate-400'
                              }`}
                            >
                              {iss.severity}
                            </span>
                          </div>
                          <p className="text-muted mt-1 text-[11px]">{iss.desc_zh}</p>
                        </div>
                      ))
                    )}
                  </div>

                  {latestReview.edit_plan?.instruction_zh && (
                    <div className="panel-elevated space-y-2 rounded-xl p-2.5 text-xs">
                      <div className="font-semibold">主美建议下一轮修改：</div>
                      <p className="text-muted text-[11px]">{latestReview.edit_plan.instruction_zh}</p>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => handleEdit(latestReview.edit_plan.instruction_zh || '', null)}
                        className="w-full rounded-lg bg-[var(--accent-color)] py-1.5 text-xs font-medium text-white cursor-pointer"
                      >
                        一键采纳主美意见迭代改图
                      </button>
                    </div>
                  )}
                </>
              ) : (
                <p className="text-muted text-xs">暂无审稿记录，点击右上角“重审”即可生成 9 维报告。</p>
              )}
            </div>

            {/* 甲方口语修改区 */}
            <div className="card-surface space-y-2.5 rounded-2xl p-4">
              <h2 className="text-sm font-semibold">口语提修改意见（整图对话改图）</h2>
              <textarea
                rows={3}
                value={quickFeedback}
                onChange={(e) => setQuickFeedback(e.target.value)}
                placeholder="例如：把左边的断桥改得更险峻一些，山巅主殿檐下多加两盏暖琥珀灯笼，整体水雾再浓一点"
                className="panel-elevated w-full rounded-lg px-3 py-2 text-xs"
              />
              <button
                type="button"
                disabled={busy || !quickFeedback.trim()}
                onClick={() => handleEdit(quickFeedback.trim(), null)}
                className="w-full rounded-xl bg-[var(--accent-color)] py-2 text-xs font-medium text-white disabled:opacity-50 cursor-pointer"
              >
                {busy ? '处理中…' : '按我的意见生成下一版本'}
              </button>
            </div>
          </div>
        </div>
      )}

      {activeImg && (
        <MaskCanvasModal
          open={maskModalOpen}
          imageUrl={activeImg.file_url}
          width={activeImg.width}
          height={activeImg.height}
          onClose={() => setMaskModalOpen(false)}
          onSubmit={handleEdit}
        />
      )}
    </div>
  )
}
