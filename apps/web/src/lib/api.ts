function configuredApiBase(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim()
  if (configured) return configured.replace(/\/$/, "")

  if (typeof window === "undefined") return "http://127.0.0.1:8000"
  return ""
}

export const API_BASE = configuredApiBase()

export type StageStatus = "pending" | "running" | "succeeded" | "failed"
export type TaskStatus = "queued" | "running" | "waiting_roi" | "waiting_review" | "succeeded" | "failed"
export type ReviewMode = "auto" | "manual"

export type TaskStage = {
  task_id: string
  name: string
  label: string
  status: StageStatus
  started_at: string | null
  completed_at: string | null
  last_message: string | null
  error_message: string | null
}

export type Task = {
  id: string
  url: string
  title: string | null
  review_mode: ReviewMode
  review_completed: boolean
  roi_completed: boolean
  subtitle_areas: SubtitleArea[]
  status: TaskStatus
  current_stage: string | null
  session_path: string | null
  final_video_path: string | null
  error_message: string | null
  created_at: string
  started_at: string | null
  completed_at: string | null
  stages: TaskStage[]
}

export type TaskSummary = {
  id: string
  url: string
  title: string | null
  review_mode: ReviewMode
  review_completed: boolean
  roi_completed: boolean
  subtitle_areas: SubtitleArea[]
  status: TaskStatus
  current_stage: string | null
  final_video_path: string | null
  error_message: string | null
  created_at: string
  started_at: string | null
  completed_at: string | null
}

export type SubtitleLine = {
  id: string
  start_ms: number
  end_ms: number
  text: string
  color_rgb: [number, number, number]
  speaker_id: string | null
  confidence: number
}

export type SubtitleArea = [number, number, number, number]

export type SubtitleDebugLine = SubtitleLine & {
  clustered_speaker_id: string
}

export type SubtitleDebugResponse = {
  task_id: string
  video_file: string
  subtitles_file: string
  crop_filter: string
  crop_filters: string[]
  subtitle_area: SubtitleArea
  subtitle_areas: SubtitleArea[]
  color_sample_width: number
  speakers: string[]
  lines: SubtitleDebugLine[]
}

export type TaskRoiResponse = {
  task_id: string
  video_file: string
  subtitle_areas: SubtitleArea[]
  roi_completed: boolean
}

export type ToolInfo = {
  status: "ok" | "missing" | "error" | "warning"
  path: string
  version: string
  message: string
}

export type HealthTools = {
  tools: Record<string, ToolInfo>
}

export type YtdlpSettings = {
  proxy_port: string
}

export type VideoEncoderOption = {
  value: string
  label: string
}

export type FFmpegSettings = {
  video_encoder: string
  video_encoders: VideoEncoderOption[]
}

export type VSESettings = {
  install_dir: string
  ocr_mode: "fast" | "auto" | "accurate"
  ocr_modes: Array<"fast" | "auto" | "accurate">
  subtitle_areas: SubtitleArea[]
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options?.headers || {}),
    },
    cache: "no-store",
  })
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(body.detail || `Request failed: ${response.status}`)
  }
  if (response.status === 204) {
    return undefined as T
  }
  return response.json()
}

export function getHealthTools() {
  return request<HealthTools>("/api/health/tools")
}

export function getCurrentTask() {
  return request<Task | null>("/api/tasks/current")
}

export async function getTaskLog(taskId: string): Promise<string> {
  const response = await fetch(`${API_BASE}/api/tasks/${taskId}/log`, { cache: "no-store" })
  if (!response.ok) {
    throw new Error(`Failed to load log: ${response.status}`)
  }
  return response.text()
}

export function listTasks(limit = 100) {
  return request<{ tasks: TaskSummary[] }>(`/api/tasks?limit=${limit}`)
}

export function getTask(taskId: string) {
  return request<Task>(`/api/tasks/${taskId}`)
}

export function deleteTask(taskId: string) {
  return request<void>(`/api/tasks/${taskId}`, { method: "DELETE" })
}

export function rerunTask(taskId: string) {
  return request<Task>(`/api/tasks/${taskId}/rerun`, { method: "POST" })
}

export function resumeTask(taskId: string) {
  return request<Task>(`/api/tasks/${taskId}/resume`, { method: "POST" })
}

export function continueTask(taskId: string) {
  return request<Task>(`/api/tasks/${taskId}/continue`, { method: "POST" })
}

export function getTaskRoi(taskId: string) {
  return request<TaskRoiResponse>(`/api/tasks/${taskId}/roi`)
}

export function saveTaskRoi(taskId: string, subtitleAreas: SubtitleArea[]) {
  return request<Task>(`/api/tasks/${taskId}/roi`, {
    method: "POST",
    body: JSON.stringify({ subtitle_areas: subtitleAreas }),
  })
}

export function createTask(url: string, reviewMode: ReviewMode) {
  return request<Task>("/api/tasks", {
    method: "POST",
    body: JSON.stringify({ url, review_mode: reviewMode }),
  })
}

export function getSubtitles(taskId: string) {
  return request<{ subtitles: SubtitleLine[] }>(`/api/tasks/${taskId}/subtitles`)
}

export function saveSubtitles(taskId: string, subtitles: SubtitleLine[]) {
  return request<{ subtitles: SubtitleLine[] }>(`/api/tasks/${taskId}/subtitles`, {
    method: "PATCH",
    body: JSON.stringify({
      subtitles: subtitles.map(({ id, start_ms, end_ms, text, speaker_id }) => ({
        id,
        start_ms,
        end_ms,
        text,
        speaker_id,
      })),
    }),
  })
}

export function getSubtitleDebug(taskId: string) {
  return request<SubtitleDebugResponse>(`/api/tasks/${taskId}/debug/subtitles`)
}

export function subtitleCropUrl(taskId: string, subtitleId: string, width = 640, areaIndex?: number) {
  const area = typeof areaIndex === "number" ? `&area_index=${areaIndex}` : ""
  return `${API_BASE}/api/tasks/${taskId}/debug/subtitles/${subtitleId}/crop?width=${width}${area}`
}

export function subtitleDebugFrameUrl(taskId: string, subtitleId?: string, width = 960) {
  const subtitle = subtitleId ? `&subtitle_id=${encodeURIComponent(subtitleId)}` : ""
  return `${API_BASE}/api/tasks/${taskId}/debug/frame?width=${width}${subtitle}`
}

export function taskRoiFrameUrl(taskId: string, timeMs = 3000, width = 960) {
  return `${API_BASE}/api/tasks/${taskId}/roi/frame?width=${width}&time_ms=${timeMs}`
}

export function getYtdlpSettings() {
  return request<YtdlpSettings>("/api/settings/ytdlp")
}

export function saveYtdlpSettings(settings: YtdlpSettings) {
  return request<YtdlpSettings>("/api/settings/ytdlp", {
    method: "POST",
    body: JSON.stringify(settings),
  })
}

export function getFFmpegSettings() {
  return request<FFmpegSettings>("/api/settings/ffmpeg")
}

export function saveFFmpegSettings(settings: { video_encoder: string }) {
  return request<FFmpegSettings>("/api/settings/ffmpeg", {
    method: "POST",
    body: JSON.stringify(settings),
  })
}

export function getVSESettings() {
  return request<VSESettings>("/api/settings/vse")
}

export function saveVSESettings(settings: { install_dir: string; ocr_mode: string; subtitle_areas?: SubtitleArea[] }) {
  return request<VSESettings>("/api/settings/vse", {
    method: "POST",
    body: JSON.stringify(settings),
  })
}

export function saveSubtitleAreas(subtitleAreas: SubtitleArea[]) {
  return request<VSESettings>("/api/settings/vse/subtitle-areas", {
    method: "POST",
    body: JSON.stringify({ subtitle_areas: subtitleAreas }),
  })
}

export function finalVideoUrl(taskId: string) {
  return `${API_BASE}/api/tasks/${taskId}/artifact/final-video`
}

export function finalVideoDownloadUrl(taskId: string) {
  return `${API_BASE}/api/tasks/${taskId}/artifact/final-video?download=1`
}
