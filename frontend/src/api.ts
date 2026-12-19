export class ApiError extends Error {
  status: number
  detail: any
  constructor(status: number, detail: any) {
    const msg =
      typeof detail === 'string'
        ? detail
        : detail?.message || detail?.detail || `请求失败 (${status})`
    super(msg)
    this.status = status
    this.detail = detail
  }
}

export async function apiFetch<T = any>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(path, {
    credentials: 'include',
    ...init,
  })
  const text = await resp.text()
  let data: any = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = text
  }
  if (!resp.ok) {
    throw new ApiError(resp.status, data?.detail ?? data)
  }
  return data as T
}

export function apiJson<T = any>(path: string, method: string, body?: any): Promise<T> {
  return apiFetch<T>(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
}
