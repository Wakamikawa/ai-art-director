import React, { useEffect, useId, useRef } from 'react'
import { X } from 'lucide-react'

interface ModalDialogProps {
  open: boolean
  onClose: () => void
  title: string
  children: React.ReactNode
  widthClass?: string
}

/**
 * 原生 <dialog> 模态弹窗：
 * - showModal() 顶层渲染与自动焦点管理
 * - closedby="any" 轻触关闭 + 对旧浏览器的 pointer 坐标回退
 * - 不使用冗余 role="dialog" / aria-modal 或锁定 body overflow
 */
export const ModalDialog: React.FC<ModalDialogProps> = ({
  open,
  onClose,
  title,
  children,
  widthClass = 'w-[min(92vw,720px)]',
}) => {
  const ref = useRef<HTMLDialogElement | null>(null)
  const titleId = useId()

  useEffect(() => {
    const el = ref.current
    if (!el) return
    if (open && !el.open) {
      el.showModal()
    } else if (!open && el.open) {
      el.close()
    }
  }, [open])

  useEffect(() => {
    const el = ref.current
    if (!el) return
    const handleClose = () => {
      el.returnValue = ''
      onClose()
    }
    el.addEventListener('close', handleClose)

    // 针对不支持 closedby="any" 的浏览器的轻触外部关闭回退
    let pressedOutside = false
    const isOutside = (e: PointerEvent) => {
      const r = el.getBoundingClientRect()
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom
    }
    const onDown = (e: PointerEvent) => {
      pressedOutside = isOutside(e)
    }
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && isOutside(e)) el.close()
    }
    const needsFallback = !('closedBy' in HTMLDialogElement.prototype)
    if (needsFallback) {
      el.addEventListener('pointerdown', onDown)
      el.addEventListener('pointerup', onUp)
    }

    return () => {
      el.removeEventListener('close', handleClose)
      if (needsFallback) {
        el.removeEventListener('pointerdown', onDown)
        el.removeEventListener('pointerup', onUp)
      }
    }
  }, [onClose])

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      {...({ closedby: 'any' } as any)}
      className={`${widthClass} m-auto`}
    >
      <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-5 py-3.5">
        <h1 id={titleId} className="text-base font-semibold">
          {title}
        </h1>
        <button
          type="button"
          aria-label="关闭弹窗"
          onClick={() => ref.current?.close()}
          className="rounded-lg p-1.5 hover:bg-[var(--bg-elevated)] cursor-pointer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>
      <div className="max-h-[78vh] overflow-y-auto p-5">{children}</div>
    </dialog>
  )
}
