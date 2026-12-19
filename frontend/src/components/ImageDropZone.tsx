import React, { useRef, useState } from 'react'
import { UploadCloud } from 'lucide-react'

export interface DropZoneProps {
  zoneId: string
  title: string
  subtitle: string
  active: boolean
  onActivate: () => void
  onHoverChange?: (hovered: boolean) => void
  onFiles: (files: File[]) => void
  onUrl: (url: string) => void
  onMoveRefCard?: (refId: number) => void
  children?: React.ReactNode
}

async function readEntryFiles(entry: any): Promise<File[]> {
  if (!entry) return []
  if (entry.isFile) {
    return new Promise((resolve) => {
      entry.file(
        (f: File) => resolve(f.type.startsWith('image/') || /\.(png|jpe?g|webp|gif|bmp|heic)$/i.test(f.name) ? [f] : []),
        () => resolve([])
      )
    })
  }
  if (entry.isDirectory) {
    const reader = entry.createReader()
    const files: File[] = []
    const readBatch = (): Promise<any[]> =>
      new Promise((resolve) => reader.readEntries((entries: any[]) => resolve(entries || []), () => resolve([])))
    let batch = await readBatch()
    while (batch.length > 0) {
      for (const child of batch) {
        files.push(...(await readEntryFiles(child)))
      }
      batch = await readBatch()
    }
    return files
  }
  return []
}

function extractImageUrlFromTransfer(dt: DataTransfer): string | null {
  const html = dt.getData('text/html')
  if (html) {
    const match = html.match(/<img[^>]+src=["']([^"']+)["']/i)
    if (match?.[1] && /^https?:\/\//i.test(match[1])) {
      return match[1]
    }
  }
  const uri = dt.getData('text/uri-list') || dt.getData('text/plain')
  if (uri) {
    const first = uri
      .split(/\r?\n/)
      .map((s) => s.trim())
      .find((s) => s && !s.startsWith('#'))
    if (first && /^https?:\/\//i.test(first)) return first
  }
  return null
}

/**
 * 规格书 §9.1 通用图片投放区：
 * 支持文件/文件夹拖拽、浏览器网页直接拖图、点击选图、缩略图跨栏拖拽改类别，配合全局 Ctrl+V 粘贴。
 */
export const ImageDropZone: React.FC<DropZoneProps> = ({
  title,
  subtitle,
  active,
  onActivate,
  onHoverChange,
  onFiles,
  onUrl,
  onMoveRefCard,
  children,
}) => {
  const [dragOver, setDragOver] = useState(false)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const handleDrop = async (e: React.DragEvent) => {
    e.preventDefault()
    e.stopPropagation()
    setDragOver(false)
    onActivate()

    const movedRefId = e.dataTransfer.getData('application/x-ref-id')
    if (movedRefId && onMoveRefCard) {
      const idNum = Number(movedRefId)
      if (!Number.isNaN(idNum)) {
        onMoveRefCard(idNum)
        return
      }
    }

    // 1. 检查是否拖入文件或文件夹
    const items = Array.from(e.dataTransfer.items || [])
    const entries = items
      .map((it) => (typeof (it as any).webkitGetAsEntry === 'function' ? (it as any).webkitGetAsEntry() : null))
      .filter(Boolean)

    if (entries.length > 0) {
      const collected: File[] = []
      for (const entry of entries) {
        collected.push(...(await readEntryFiles(entry)))
      }
      if (collected.length > 0) {
        onFiles(collected)
        return
      }
    }

    const directFiles = Array.from(e.dataTransfer.files || []).filter(
      (f) => f.type.startsWith('image/') || /\.(png|jpe?g|webp|gif|bmp|heic)$/i.test(f.name)
    )
    if (directFiles.length > 0) {
      onFiles(directFiles)
      return
    }

    // 2. 尝试解析浏览器网页拖图 URL
    const webUrl = extractImageUrlFromTransfer(e.dataTransfer)
    if (webUrl) {
      onUrl(webUrl)
    }
  }

  return (
    <section
      onClick={onActivate}
      onMouseEnter={() => onHoverChange?.(true)}
      onMouseLeave={() => onHoverChange?.(false)}
      onDragOver={(e) => {
        e.preventDefault()
        if (!dragOver) setDragOver(true)
      }}
      onDragLeave={(e) => {
        if (e.currentTarget.contains(e.relatedTarget as Node)) return
        setDragOver(false)
      }}
      onDrop={handleDrop}
      className={`card-surface flex flex-col rounded-xl p-4 transition-colors ${
        dragOver ? 'drop-active' : active ? 'ring-2 ring-[var(--accent-color)]/60' : ''
      }`}
    >
      <div className="mb-3 flex items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold">{title}</h2>
            {active && (
              <span className="rounded bg-[var(--accent-color)]/15 px-1.5 py-0.5 text-[11px] font-medium text-[var(--accent-color)]">
                Ctrl+V 粘贴目标
              </span>
            )}
          </div>
          <p className="text-muted mt-0.5 text-xs">{subtitle}</p>
        </div>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation()
            onActivate()
            fileInputRef.current?.click()
          }}
          className="panel-elevated inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium hover:opacity-90 cursor-pointer"
        >
          <UploadCloud className="h-3.5 w-3.5" />
          选择图片
        </button>
        <input
          ref={fileInputRef}
          type="file"
          multiple
          accept="image/*"
          className="hidden"
          onChange={(e) => {
            const list = Array.from(e.target.files || [])
            if (list.length > 0) onFiles(list)
            e.target.value = ''
          }}
        />
      </div>

      {children}

      <div className="text-muted mt-3 rounded-lg border border-dashed border-[var(--border-subtle)] px-3 py-2 text-center text-xs">
        支持拖入图片/文件夹 · 网页直接拖图 · 悬停或点击此处按 <kbd className="rounded border px-1">Ctrl+V</kbd> 粘贴截图或链接
      </div>
    </section>
  )
}
