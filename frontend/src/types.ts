export interface Project {
  id: number
  name: string
  description: string
  cover_url: string
  archived: boolean
  ref_count?: number
  image_count?: number
  scene_count?: number
  bible_version?: number
  created_at: string
  updated_at: string
}

export interface ReferenceItem {
  id: number
  project_id: number
  category: 'design' | 'render' | 'content' | 'supplement'
  filename: string
  file_url: string
  original_url: string
  thumb_url: string
  sha256: string
  width: number
  height: number
  note: string
  weight: number
  tags: string[]
  crop_box: number[] | null
  suggested_crop: number[] | null
  collage_panels: number[][]
  has_watermark: boolean
  sort_order: number
  analysis: Record<string, any> | null
  created_at: string
}

export interface PaletteColor {
  hex: string
  role: string
  ratio: number
}

export interface StyleBibleContent {
  version: number
  summary_zh: string
  design: {
    genre: string
    cultural_sources: string[]
    proportion: {
      roof_to_height_ratio: number
      building_chunkiness: string
      notes: string
    }
    exaggeration_level: number
    shape_language: string[]
    silhouette_notes: string
    must_have: string[]
    avoid: string[]
  }
  render: {
    preset: string
    shadow_edge: string
    outline: string
    palette: PaletteColor[]
    light_temp: string
    saturation: string
    value_range: string
    material_approach: string
    atmosphere: string
    must_have: string[]
    avoid: string[]
  }
  content: {
    elements: Array<{ name: string; category: string; function: string; priority: string }>
    building_functions: string[]
    vegetation: { species: string[]; density: string; distribution: string }
    rocks_terrain: string
    water: { forms: string[]; notes: string }
    layout_patterns: string[]
  }
  prompt_fragments: {
    en_positive: string
    zh_positive: string
    negative: string
  }
  reference_picks: {
    design: number[]
    render: number[]
    content: number[]
  }
  user_overrides: Record<string, any>
}

export interface StyleBible {
  id: number
  project_id: number
  version: number
  summary_zh: string
  content: StyleBibleContent
  conflicts: any[]
  created_by: string
  created_at: string
}

export interface SceneItem {
  id: number
  project_id: number
  name: string
  prompt_zh: string
  content_notes_zh: string
  building_map: Record<string, string>
  render_preset: string
  aspect_ratio: string
  created_at: string
  updated_at: string
}

export interface SketchItem {
  id: number
  project_id: number
  scene_id: number | null
  filename: string
  file_url: string
  thumb_url: string
  overlay_url: string
  lineart_url: string
  width: number
  height: number
  sketch_type: 'topdown' | 'birdseye' | 'axonometric' | 'perspective'
  uses_color_legend: boolean
  building_map: Record<string, string>
  camera: Record<string, any>
  analysis: Record<string, any> | null
  created_at: string
}

export interface ReviewIssue {
  dimension: string
  severity: 'high' | 'medium' | 'low'
  desc_zh: string
  region: [number, number, number, number]
}

export interface ReviewItem {
  id: number
  image_id: number
  reviewer: string
  model_used: string
  overall: number
  scores: Record<string, number>
  issues: ReviewIssue[]
  edit_plan: { mode?: string; instruction_zh?: string; instruction_en?: string }
  comment_zh: string
  created_at: string
}

export interface GeneratedImage {
  id: number
  project_id: number
  scene_id: number | null
  job_id: number
  parent_id: number | null
  file_url: string
  thumb_url: string
  width: number
  height: number
  variant_label: string
  round_num: number
  prompt_used: string
  render_preset: string
  selected: boolean
  rating: number
  meta: Record<string, any>
  reviews: ReviewItem[]
  created_at: string
}

export interface JobItem {
  id: number
  project_id: number
  scene_id: number | null
  job_type: string
  engine_mode: string
  provider: string
  model: string
  tier: string
  style_bible_version: number
  brief: Record<string, any>
  params: Record<string, any>
  status: string
  progress: number
  status_message: string
  error_message: string
  cost_estimate: number
  cost_actual: number
  created_at: string
  updated_at: string
}

export interface ProjectDetail {
  project: Project
  refs: ReferenceItem[]
  bibles: StyleBible[]
  scenes: SceneItem[]
  sketches: SketchItem[]
  images: GeneratedImage[]
}

export interface RenderPreset {
  id: string
  label_zh: string
  short_desc: string
  shadow_edge: string
  outline: string
  positive_zh: string
  positive_en: string
  negative_en: string
  review_checklist: string[]
}

export interface AppSettings {
  host: string
  port: number
  allow_lan: boolean
  has_lan_passcode: boolean
  engine_mode: 'agent' | 'api' | 'mock'
  vlm_provider: 'gemini' | 'openai' | 'mock'
  image_provider: 'gemini' | 'openai' | 'mock'
  review_provider: 'agent' | 'gemini' | 'openai' | 'mock'
  proxy_mode: 'system' | 'custom' | 'none'
  proxy_url: string
  monthly_budget_usd: number
  monthly_spent_usd: number
  single_job_limit_usd: number
  auto_review_enabled: boolean
  review_threshold: number
  max_review_rounds: number
  comfyui_url: string
  gemini_api_key_masked: string
  openai_api_key_masked: string
  has_gemini_key: boolean
  has_openai_key: boolean
  models: Record<string, any>
  render_presets?: Record<string, RenderPreset>
  sample_bibles?: Array<{ id: string; name: string }>
}
