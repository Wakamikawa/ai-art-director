import React, { useEffect, useRef, useState } from 'react'
import { Eraser, Paintbrush, RotateCcw } from 'lucide-react'
import { ModalDialog } from './ModalDialog'

interface MaskCanvasModalProps {
  open: boolean
  imageUrl: string
  width: number
  height: number
  onClose: () => void
  onSubmit: (instruction: string, maskDataUrl: string | null) => Promise<void>
}

export const MaskCanvasModal: React.FC<MaskCanvasModalProps> = ({
  open,
  imageUrl,
  width,
  height,
  onClose,
  onSubmit,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const [brushSize, setBrushSize] = useState(28)
  const [tool, setTool] = useState<'brush' | 'eraser'>('brush')
  const [instruction, setInstruction] = useState('')
  const [hasStrokes, setHasStrokes] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const drawingRef = useRef(false)

  const dispW = 680
  const dispH = Math.max(240, Math.round((dispW * (height || 576)) / (width || 1024)))

  useEffect(() => {
    if (!open) return
    const ctx = canvasRef.current?.getContext('2d')
    if (ctx) {
      ctx.clearRect(0, 0, dispW, dispH)
    }
    setHasStrokes(false)
    setInstruction('')
  }, [open, imageUrl, dispH])

  const getPos = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect()
    return {
      x: ((e.clientX - rect.left) * dispW) / rect.width,
      y: ((e.clientY - rect.top) * dispH) / rect.height,
    }
  }

  const paintAt = (x: number, y: number) => {
    const ctx = canvasRef.current?.getContext('2d')
    if (!ctx) return
    ctx.save()
    ctx.globalCompositeOperation = tool === 'eraser' ? 'destination-out' : 'source-over'
    ctx.fillStyle = 'rgba(239, 68, 68, 0.58)'
    ctx.beginPath()
    ctx.arc(x, y, brushSize / 2, 0, Math.PI * 2)
    ctx.fill()
    ctx.restore()
    if (tool === 'brush') setHasStrokes(true)
  }

  const exportOpenAiMask = (): string | null => {
    if (!hasStrokes || !canvasRef.current) return null
    // 生成同尺寸 OpenAI 规范遮罩 PNG：未涂抹区域 alpha=255（保留），涂抹区域 alpha=0（重绘）
    const outW = width || dispW
    const outH = height || dispH
    const out = document.createElement('canvas')
    out.width = outW
    out.height = outH
    const octx = out.getContext('2d')!
    octx.fillStyle = 'rgba(0, 0, 0, 1)'
    octx.fillRect(0, 0, outW, outH)
    octx.globalCompositeOperation = 'destination-out'
    octx.drawImage(canvasRef.current, 0, 0, outW, outH)
    return out.toDataURL('image/png')
  }

  const handleConfirm = async () => {
    if (!instruction.trim()) return
    setSubmitting(true)
    try {
      await onSubmit(instruction.trim(), exportOpenAiMask())
      onClose()
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <ModalDialog open={open} onClose={onClose} title="局部重绘 / 涂抹遮罩编辑" widthClass="w-[min(94vw,780px)]">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <button
            type="button"
            onClick={() => setTool('brush')}
            className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 cursor-pointer ${
              tool === 'brush' ? 'bg-[var(--accent-color)] text-white' : 'panel-elevated'
            }`}
          >
            <Paintbrush className="h-3.5 w-3.5" /> 涂抹重绘区
          </button>
          <button
            type="button"
            onClick={() => setTool('eraser')}
            className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 cursor-pointer ${
              tool === 'eraser' ? 'bg-[var(--accent-color)] text-white' : 'panel-elevated'
            }`}
          >
            <Eraser className="h-3.5 w-3.5" /> 橡皮擦
          </button>
          <label className="flex items-center gap-2">
            画笔大小：{brushSize}px
            <input
              type="range"
              min={8}
              max={80}
              value={brushSize}
              onChange={(e) => setBrushSize(Number(e.target.value))}
            />
          </label>
          <button
            type="button"
            onClick={() => {
              canvasRef.current?.getContext('2d')?.clearRect(0, 0, dispW, dispH)
              setHasStrokes(false)
            }}
            className="panel-elevated ml-auto inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 cursor-pointer"
          >
            <RotateCcw className="h-3.5 w-3.5" /> 清空遮罩
          </button>
        </div>

        <div className="relative mx-auto overflow-hidden rounded-lg border border-[var(--border-subtle)] bg-black/40" style={{ maxWidth: dispW }}>
          <img src={imageUrl} alt="待编辑概念图" className="block w-full select-none" draggable={false} />
          <canvas
            ref={canvasRef}
            width={dispW}
            height={dispH}
            onPointerDown={(e) => {
              drawingRef.current = true
              e.currentTarget.setPointerCapture(e.pointerId)
              const p = getPos(e)
              paintAt(p.x, p.y)
            }}
            onPointerMove={(e) => {
              if (!drawingRef.current) return
              const p = getPos(e)
              paintAt(p.x, p.y)
            }}
            onPointerUp={() => {
              drawingRef.current = false
            }}
            className="absolute inset-0 h-full w-full cursor-crosshair touch-none"
          />
        </div>

        <div className="space-y-1.5">
          <label className="block text-xs font-medium">修改意见（可直接用中文描述期望修改的内容）：</label>
          <textarea
            rows={2}
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            placeholder="例如：把红框处的断桥改成更残破的青苔石拱，桥头加一尊微弱暖光的石灯笼"
            className="panel-elevated w-full rounded-lg px-3 py-2 text-sm"
          />
        </div>

        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="panel-elevated rounded-lg px-4 py-2 text-sm cursor-pointer">
            取消
          </button>
          <button
            type="button"
            disabled={submitting || !instruction.trim()}
            onClick={handleConfirm}
            className="rounded-lg bg-[var(--accent-color)] px-4 py-2 text-sm font-medium text-white disabled:opacity-50 cursor-pointer"
          >
            {submitting ? '提交中…' : hasStrokes ? '提交局部遮罩重绘' : '提交整图指令编辑'}
          </button>
        </div>
      </div>
    </ModalDialog>
  )
}
