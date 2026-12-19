import React, { useEffect, useState } from 'react'
import { CheckCircle2, Globe, KeyRound, RefreshCw, Save, Shield, Wifi, XCircle } from 'lucide-react'
import { AppSettings } from '../types'
import { apiFetch, apiJson } from '../api'

interface SettingsPageProps {
  settings: AppSettings
  onRefresh: () => Promise<void>
  notify: (msg: string) => void
}

export const SettingsPage: React.FC<SettingsPageProps> = ({ settings, onRefresh, notify }) => {
  const [form, setForm] = useState<any>({ ...settings })
  const [geminiKey, setGeminiKey] = useState('')
  const [openaiKey, setOpenaiKey] = useState('')
  const [lanPasscode, setLanPasscode] = useState('')
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<any>(null)
  const [discovered, setDiscovered] = useState<{ gemini: string[]; openai: string[] }>({ gemini: [], openai: [] })
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    setForm({ ...settings })
  }, [settings])

  const handleSave = async () => {
    setSaving(true)
    try {
      const payload: any = {
        engine_mode: form.engine_mode,
        vlm_provider: form.vlm_provider,
        image_provider: form.image_provider,
        review_provider: form.review_provider,
        proxy_mode: form.proxy_mode,
        proxy_url: form.proxy_url,
        monthly_budget_usd: Number(form.monthly_budget_usd),
        single_job_limit_usd: Number(form.single_job_limit_usd),
        auto_review_enabled: Boolean(form.auto_review_enabled),
        review_threshold: Number(form.review_threshold),
        max_review_rounds: Number(form.max_review_rounds),
        allow_lan: Boolean(form.allow_lan),
        comfyui_url: form.comfyui_url,
        models: form.models,
      }
      if (geminiKey.trim()) payload.gemini_api_key = geminiKey.trim()
      if (openaiKey.trim()) payload.openai_api_key = openaiKey.trim()
      if (lanPasscode.trim()) payload.lan_passcode = lanPasscode.trim()
      await apiJson('/api/settings', 'PUT', payload)
      setGeminiKey('')
      setOpenaiKey('')
      setLanPasscode('')
      await onRefresh()
      notify('设置已保存（API Key 已安全加密写入 Windows 凭据管理器）')
    } catch (err: any) {
      notify(err?.message || '保存失败')
    } finally {
      setSaving(false)
    }
  }

  const runTest = async () => {
    setTesting(true)
    try {
      const res = await apiJson<any>('/api/settings/test-connection', 'POST')
      setTestResult(res)
      if (res.gemini?.models) setDiscovered((d) => ({ ...d, gemini: res.gemini.models }))
      if (res.openai?.models) setDiscovered((d) => ({ ...d, openai: res.openai.models }))
    } finally {
      setTesting(false)
    }
  }

  const discoverModels = async () => {
    setTesting(true)
    try {
      const res = await apiFetch<any>('/api/settings/discover-models')
      setDiscovered({ gemini: res.gemini || [], openai: res.openai || [] })
      notify(`拉取完成：Gemini ${res.gemini?.length || 0} 个，OpenAI ${res.openai?.length || 0} 个`)
    } finally {
      setTesting(false)
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">系统设置、代理与远程访问</h1>
          <p className="text-muted text-sm">API Key 仅保存在 Windows 凭据管理器，绝不明文落盘；代理仅对外部云端 API 生效。</p>
        </div>
        <button
          type="button"
          disabled={saving}
          onClick={handleSave}
          className="inline-flex items-center gap-2 rounded-xl bg-[var(--accent-color)] px-5 py-2.5 text-sm font-semibold text-white cursor-pointer"
        >
          <Save className="h-4 w-4" /> {saving ? '保存中…' : '保存全部设置'}
        </button>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        {/* 密钥与代理 */}
        <div className="card-surface space-y-4 rounded-2xl p-4">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <KeyRound className="h-4 w-4 text-[var(--accent-color)]" /> 云端 API 密钥与代理配置
          </h2>

          <div className="space-y-2.5 text-xs">
            <div>
              <label className="text-muted mb-1 block">
                Gemini API Key（当前：{settings.has_gemini_key ? settings.gemini_api_key_masked : '未配置'}）
              </label>
              <input
                type="password"
                value={geminiKey}
                onChange={(e) => setGeminiKey(e.target.value)}
                placeholder="输入新 Key（留空保持不变），Ultra 5x 开发者额度在 AI Studio 领取"
                className="panel-elevated w-full rounded-lg px-3 py-2"
              />
            </div>
            <div>
              <label className="text-muted mb-1 block">
                OpenAI API Key（可选，当前：{settings.has_openai_key ? settings.openai_api_key_masked : '未配置'}）
              </label>
              <input
                type="password"
                value={openaiKey}
                onChange={(e) => setOpenaiKey(e.target.value)}
                placeholder="可选，用于跨厂商审稿或 GPT-Image 对比"
                className="panel-elevated w-full rounded-lg px-3 py-2"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-muted mb-1 block">代理模式（访问 Gemini/OpenAI 必需）</label>
                <select
                  value={form.proxy_mode}
                  onChange={(e) => setForm({ ...form, proxy_mode: e.target.value })}
                  className="panel-elevated w-full rounded-lg px-3 py-2"
                >
                  <option value="system">跟随系统环境变量</option>
                  <option value="custom">自定义 HTTP / SOCKS5 代理</option>
                  <option value="none">直连（不使用代理）</option>
                </select>
              </div>
              <div>
                <label className="text-muted mb-1 block">自定义代理地址</label>
                <input
                  value={form.proxy_url}
                  onChange={(e) => setForm({ ...form, proxy_url: e.target.value })}
                  placeholder="http://127.0.0.1:7890"
                  className="panel-elevated w-full rounded-lg px-3 py-2 font-mono"
                />
              </div>
            </div>

            <div className="flex flex-wrap gap-2 pt-1">
              <button
                type="button"
                disabled={testing}
                onClick={runTest}
                className="panel-elevated inline-flex items-center gap-1.5 rounded-lg px-3 py-2 font-medium cursor-pointer"
              >
                <Wifi className="h-3.5 w-3.5" /> {testing ? '探测中…' : '测试连接（Gemini & OpenAI）'}
              </button>
              <button
                type="button"
                disabled={testing}
                onClick={discoverModels}
                className="panel-elevated inline-flex items-center gap-1.5 rounded-lg px-3 py-2 font-medium cursor-pointer"
              >
                <RefreshCw className="h-3.5 w-3.5" /> 在线拉取可用模型
              </button>
            </div>

            {testResult && (
              <div className="space-y-1.5 pt-1">
                {(['gemini', 'openai'] as const).map((k) => {
                  const r = testResult[k]
                  if (!r) return null
                  return (
                    <div key={k} className="panel-elevated flex items-center justify-between rounded-lg px-3 py-2">
                      <span className="font-semibold uppercase">{k}</span>
                      {r.ok ? (
                        <span className="inline-flex items-center gap-1 text-emerald-500">
                          <CheckCircle2 className="h-3.5 w-3.5" /> 连通 ({r.latency_ms}ms · {r.model_count} 模型)
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-rose-500">
                          <XCircle className="h-3.5 w-3.5" /> {r.error}
                        </span>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        </div>

        {/* 模型与预算 */}
        <div className="card-surface space-y-4 rounded-2xl p-4">
          <h2 className="text-sm font-semibold">引擎模式、模型 ID 与预算守卫</h2>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <div>
              <label className="text-muted mb-1 block">默认运行引擎</label>
              <select
                value={form.engine_mode}
                onChange={(e) => setForm({ ...form, engine_mode: e.target.value })}
                className="panel-elevated w-full rounded-lg px-2.5 py-2"
              >
                <option value="agent">Agent 模式（消耗 Antigravity 套餐）</option>
                <option value="api">API 模式（独立直连 Gemini/OpenAI）</option>
                <option value="mock">Mock 离线演练模式</option>
              </select>
            </div>
            <div>
              <label className="text-muted mb-1 block">审稿模型来源（推荐跨厂商）</label>
              <select
                value={form.review_provider}
                onChange={(e) => setForm({ ...form, review_provider: e.target.value })}
                className="panel-elevated w-full rounded-lg px-2.5 py-2"
              >
                <option value="agent">Antigravity 主模型（跨厂商）</option>
                <option value="gemini">Gemini VLM</option>
                <option value="openai">OpenAI VLM（跨厂商）</option>
                <option value="mock">Mock</option>
              </select>
            </div>
            <div>
              <label className="text-muted mb-1 block">月度预算上限 (USD · Ultra 5x ≈ $40)</label>
              <input
                type="number"
                step={1}
                value={form.monthly_budget_usd}
                onChange={(e) => setForm({ ...form, monthly_budget_usd: e.target.value })}
                className="panel-elevated w-full rounded-lg px-2.5 py-2"
              />
            </div>
            <div>
              <label className="text-muted mb-1 block">单次任务确认上限 (USD)</label>
              <input
                type="number"
                step={0.1}
                value={form.single_job_limit_usd}
                onChange={(e) => setForm({ ...form, single_job_limit_usd: e.target.value })}
                className="panel-elevated w-full rounded-lg px-2.5 py-2"
              />
            </div>
            <div>
              <label className="text-muted mb-1 block">自动审稿及格分阈值 (0~10)</label>
              <input
                type="number"
                step={0.5}
                min={1}
                max={10}
                value={form.review_threshold}
                onChange={(e) => setForm({ ...form, review_threshold: e.target.value })}
                className="panel-elevated w-full rounded-lg px-2.5 py-2"
              />
            </div>
            <div>
              <label className="text-muted mb-1 block">最大自动迭代轮数</label>
              <input
                type="number"
                min={1}
                max={4}
                value={form.max_review_rounds}
                onChange={(e) => setForm({ ...form, max_review_rounds: e.target.value })}
                className="panel-elevated w-full rounded-lg px-2.5 py-2"
              />
            </div>
          </div>

          <label className="flex items-center gap-2 text-xs cursor-pointer">
            <input
              type="checkbox"
              checked={Boolean(form.auto_review_enabled)}
              onChange={(e) => setForm({ ...form, auto_review_enabled: e.target.checked })}
            />
            出图后自动运行 9 维主美审稿，低于阈值自动迭代一轮
          </label>

          <div className="grid grid-cols-2 gap-2 text-xs">
            <div>
              <label className="text-muted mb-1 block">Gemini VLM 模型 ID</label>
              <input
                list="gemini-models-list"
                value={form.models?.gemini_vlm || ''}
                onChange={(e) => setForm({ ...form, models: { ...form.models, gemini_vlm: e.target.value } })}
                className="panel-elevated w-full rounded-lg px-2.5 py-1.5 font-mono"
              />
            </div>
            <div>
              <label className="text-muted mb-1 block">Gemini 正式生图模型 ID</label>
              <input
                list="gemini-models-list"
                value={form.models?.gemini_image_standard || ''}
                onChange={(e) =>
                  setForm({ ...form, models: { ...form.models, gemini_image_standard: e.target.value } })
                }
                className="panel-elevated w-full rounded-lg px-2.5 py-1.5 font-mono"
              />
            </div>
          </div>
          <datalist id="gemini-models-list">
            {discovered.gemini.map((m) => (
              <option key={m} value={m} />
            ))}
          </datalist>
        </div>

        {/* 局域网与 Tailscale 外网说明 */}
        <div className="card-surface space-y-3 rounded-2xl p-4 lg:col-span-2">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <Shield className="h-4 w-4 text-[var(--accent-color)]" /> 局域网与手机/异地安全访问（Tailscale）
          </h2>
          <div className="grid gap-4 md:grid-cols-2 text-xs">
            <div className="space-y-2.5">
              <label className="flex items-center gap-2 font-medium cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean(form.allow_lan)}
                  onChange={(e) => setForm({ ...form, allow_lan: e.target.checked })}
                />
                允许局域网 / Tailscale 设备访问（监听 0.0.0.0:{form.port}，需重启应用生效）
              </label>
              <div>
                <label className="text-muted mb-1 block">
                  远端访问口令（当前：{settings.has_lan_passcode ? '已设置' : '未设置'}，本机 127.0.0.1 免口令）
                </label>
                <input
                  type="password"
                  value={lanPasscode}
                  onChange={(e) => setLanPasscode(e.target.value)}
                  placeholder="设置或修改远端登录口令"
                  className="panel-elevated w-full rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="text-muted mb-1 block">本地 ComfyUI 地址（M5 预留）</label>
                <input
                  value={form.comfyui_url || ''}
                  onChange={(e) => setForm({ ...form, comfyui_url: e.target.value })}
                  className="panel-elevated w-full rounded-lg px-3 py-2 font-mono"
                />
              </div>
            </div>

            <div className="panel-elevated space-y-1.5 rounded-xl p-3">
              <div className="flex items-center gap-1.5 font-semibold">
                <Globe className="h-3.5 w-3.5 text-[var(--accent-color)]" /> 手机 / 异地电脑安全连接步骤（推荐 Tailscale）
              </div>
              <ol className="text-muted list-decimal space-y-1 pl-4 leading-relaxed">
                <li>在本机与手机/外部电脑安装免费个人版 <strong>Tailscale</strong> 并登录同一账号。</li>
                <li>在上方勾选「允许局域网/Tailscale 访问」，设置一个强口令，点击保存并重启本应用。</li>
                <li>查看本机 Tailscale 分配的 <code>100.x.y.z</code> 加密内网 IP，在手机浏览器打开 <code>http://100.x.y.z:{form.port}</code> 并输入口令即可安全使用。</li>
                <li>无需路由器端口映射，不向公网暴露端口；本地项目文件与后续 ComfyUI 均保留在家里电脑上。</li>
              </ol>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
