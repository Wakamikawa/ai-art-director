import React, { useEffect, useState } from 'react'
import { ModalDialog } from './ModalDialog'
import { ReferenceItem } from '../types'

interface CropModalProps {
  refItem: ReferenceItem | null
  onClose: () => void
  onApply: (refId: number, cropBox: number[]) => Promise<void>
  onReset: (refId: number) => Promise<void>
}

export const CropModal: React.FC<CropModalProps> = ({ refItem, onClose, onApply, onReset }) => {
  const [topPct, setTopPct] = useState(0)
  const [bottomPct, setBottomPct] = useState(0)
  const [leftPct, setLeftPct] = useState(0)
  const [rightPct, setRightPct] = useState(0)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (!refItem) return
    const box = refItem.crop_box || refItem.suggested_crop
    if (box && refItem.width > 0 && refItem.height > 0) {
      const [x, y, w, h] = box
      setLeftPct(Math.round((x / refItem.width) * 100))
      setTopPct(Math.round((y / refItem.height) * 100))
      setRightPct(Math.round(((refItem.width - (x + w)) / refItem.width) * 100))
      setBottomPct(Math.round(((refItem.height - (y + h)) / refItem.height) * 100))
    } else {
      setTopPct(0)
      setBottomPct(0)
      setLeftPct(0)
      setRightPct(0)
    }
  }, [refItem])

  if (!refItem) return null

  const calcBox = () => {
    const x = Math.round((leftPct / 100) * refItem.width)
    const y = Math.round((topPct / 100) * refItem.height)
    const w = Math.max(10, Math.round(((100 - leftPct - rightPct) / 100) * refItem.width))
    const h = Math.max(10, Math.round(((100 - topPct - bottomPct) / 100) * refItem.height))
    return [x, y, w, h]
  }

  return (
    <ModalDialog open={Boolean(refItem)} onClose={onClose} title={`裁剪参考图：${refItem.filename}`}>
      <div className="space-y-4">
        <div className="relative mx-auto max-w-[600px] overflow-hidden rounded-lg border border-[var(--border-subtle)] bg-black">
          <img src={refItem.original_url} alt={refItem.filename} className="block w-full" />
          <div
            className="pointer-events-none absolute border-2 border-emerald-400 shadow-[0_0_0_9999px_rgba(0,0,0,0.55)]"
            style={{
              top: `${topPct}%`,
              bottom: `${bottomPct}%`,
              left: `${leftPct}%`,
              right: `${rightPct}%`,
            }}
          />
        </div>

        <div className="grid grid-cols-2 gap-3 text-xs">
          <label className="flex flex-col gap-1">
            裁除顶部：{topPct}%
            <input type="range" min={0} max={45} value={topPct} onChange={(e) => setTopPct(Number(e.target.value))} />
          </label>
          <label className="flex flex-col gap-1">
            裁除底部（去黑条/版权栏）：{bottomPct}%
            <input type="range" min={0} max={45} value={bottomPct} onChange={(e) => setBottomPct(Number(e.target.value))} />
          </label>
          <label className="flex flex-col gap-1">
            裁除左侧：{leftPct}%
            <input type="range" min={0} max={45} value={leftPct} onChange={(e) => setLeftPct(Number(e.target.value))} />
          </label>
          <label className="flex flex-col gap-1">
            裁除右侧：{rightPct}%
            <input type="range" min={0} max={45} value={rightPct} onChange={(e) => setRightPct(Number(e.target.value))} />
          </label>
        </div>

        <div className="flex justify-between">
          <button
            type="button"
            disabled={saving}
            onClick={async () => {
              setSaving(true)
              try {
                await onReset(refItem.id)
                onClose()
              } finally {
                setSaving(false)
              }
            }}
            className="panel-elevated rounded-lg px-3 py-2 text-xs cursor-pointer"
          >
            恢复原图
          </button>
          <div className="flex gap-2">
            <button type="button" onClick={onClose} className="panel-elevated rounded-lg px-4 py-2 text-xs cursor-pointer">
              取消
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={async () => {
                setSaving(true)
                try {
                  await onApply(refItem.id, calcBox())
                  onClose()
                } finally {
                  setSaving(false)
                }
              }}
              className="rounded-lg bg-[var(--accent-color)] px-4 py-2 text-xs font-medium text-white cursor-pointer"
            >
              应用裁剪
            </button>
          </div>
        </div>
      </div>
    </ModalDialog>
  )
}
