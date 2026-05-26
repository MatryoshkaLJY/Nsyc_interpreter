"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { use, useEffect, useMemo, useState } from "react"
import {
  Bug,
  CheckCircle2,
  Circle,
  Download,
  FileText,
  Loader2,
  Play,
  RotateCw,
  Save,
  Trash2,
  XCircle,
} from "lucide-react"

import {
  StageStatus,
  SubtitleLine,
  Task,
  continueTask,
  deleteTask,
  finalVideoDownloadUrl,
  finalVideoUrl,
  getSubtitles,
  getTask,
  getTaskLog,
  rerunTask,
  resumeTask,
  saveTaskRoi,
  saveSubtitles,
  taskRoiFrameUrl,
} from "@/lib/api"
import { useI18n } from "@/lib/i18n"
import { statusBadgeClass } from "@/lib/status"
import { AppHeader } from "@/components/app-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Progress } from "@/components/ui/progress"
import { ScrollArea } from "@/components/ui/scroll-area"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { SubtitleRoiEditor } from "@/components/subtitle-roi-editor"

function stageIcon(status: StageStatus) {
  if (status === "succeeded") return <CheckCircle2 className="size-5 text-[#00aeec]" />
  if (status === "failed") return <XCircle className="size-5 text-[#ff0033]" />
  if (status === "running") return <Loader2 className="size-5 animate-spin text-[#fb7299]" />
  return <Circle className="size-5 text-muted-foreground" />
}

function formatTime(value: string | null) {
  if (!value) return ""
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString()
}

function durationOf(start: string | null, end: string | null) {
  if (!start) return ""
  const startMs = new Date(start).getTime()
  const endMs = end ? new Date(end).getTime() : Date.now()
  if (!Number.isFinite(startMs) || !Number.isFinite(endMs)) return ""
  const seconds = Math.max(0, Math.round((endMs - startMs) / 1000))
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.floor(seconds / 60)
  const rem = seconds % 60
  return `${minutes}m${rem.toString().padStart(2, "0")}s`
}

function rgb([r, g, b]: [number, number, number]) {
  return `rgb(${r}, ${g}, ${b})`
}

function msToSeconds(ms: number) {
  return (ms / 1000).toFixed(3)
}

function secondsToMs(value: string) {
  const parsed = Number.parseFloat(value)
  return Number.isFinite(parsed) ? Math.max(0, Math.round(parsed * 1000)) : 0
}

function speakerOptions(lines: SubtitleLine[]) {
  const set = new Set(lines.map((line) => line.speaker_id || "speaker_1"))
  const optionCount = Math.max(4, set.size + 1)
  for (let i = 1; i <= optionCount; i += 1) {
    set.add(`speaker_${i}`)
  }
  return Array.from(set).sort((a, b) => a.localeCompare(b, undefined, { numeric: true }))
}

export default function TaskDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const router = useRouter()
  const { stageLabel, statusLabel, t } = useI18n()
  const [task, setTask] = useState<Task | null>(null)
  const [subtitles, setSubtitles] = useState<SubtitleLine[]>([])
  const [log, setLog] = useState("")
  const [error, setError] = useState("")
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState("")
  const [rerunOpen, setRerunOpen] = useState(false)
  const [rerunning, setRerunning] = useState(false)
  const [rerunError, setRerunError] = useState("")
  const [resuming, setResuming] = useState(false)
  const [resumeError, setResumeError] = useState("")
  const [continuing, setContinuing] = useState(false)
  const [reviewError, setReviewError] = useState("")

  const handleDelete = async () => {
    setDeleting(true)
    setDeleteError("")
    try {
      await deleteTask(id)
      router.replace("/")
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : t.task.deleteError)
      setDeleting(false)
    }
  }

  const handleRerun = async () => {
    setRerunning(true)
    setRerunError("")
    try {
      const next = await rerunTask(id)
      setRerunOpen(false)
      setTask(next)
      setSubtitles([])
      setLog("")
    } catch (err) {
      setRerunError(err instanceof Error ? err.message : t.task.rerunError)
    } finally {
      setRerunning(false)
    }
  }

  const handleResume = async () => {
    setResuming(true)
    setResumeError("")
    try {
      const next = await resumeTask(id)
      setTask(next)
    } catch (err) {
      setResumeError(err instanceof Error ? err.message : t.task.resumeError)
    } finally {
      setResuming(false)
    }
  }

  const handleContinue = async () => {
    setContinuing(true)
    setReviewError("")
    try {
      const saved = await saveSubtitles(id, subtitles)
      setSubtitles(saved.subtitles)
      const next = await continueTask(id)
      setTask(next)
    } catch (err) {
      setReviewError(err instanceof Error ? err.message : t.task.continueError)
    } finally {
      setContinuing(false)
    }
  }

  const isRunning = task?.status === "running"
  const isFailed = task?.status === "failed"
  const isWaitingRoi = task?.status === "waiting_roi"
  const isWaitingReview = task?.status === "waiting_review"

  useEffect(() => {
    let cancelled = false
    const load = async () => {
      try {
        const next = await getTask(id)
        if (cancelled) return
        setTask(next)
        const [logText, subtitleResponse] = await Promise.all([
          getTaskLog(id),
          next.session_path ? getSubtitles(id).catch(() => ({ subtitles: [] })) : Promise.resolve({ subtitles: [] }),
        ])
        if (cancelled) return
        setLog(logText)
        if (subtitleResponse.subtitles.length) {
          setSubtitles((current) =>
            next.status === "waiting_review" && current.length ? current : subtitleResponse.subtitles
          )
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : t.task.loadError)
      }
    }
    load()
    const interval = window.setInterval(load, isWaitingReview ? 5000 : 2000)
    return () => {
      cancelled = true
      window.clearInterval(interval)
    }
  }, [id, isWaitingReview, t.task.loadError])

  const progress = useMemo(() => {
    if (!task?.stages?.length) return 0
    const completed = task.stages.filter((stage) => stage.status === "succeeded").length
    return Math.round((completed / task.stages.length) * 100)
  }, [task])

  const speakers = useMemo(() => speakerOptions(subtitles), [subtitles])

  if (error && !task) {
    return (
      <main className="min-h-screen bg-[linear-gradient(135deg,#fff7fb_0%,#f2fbff_55%,#f7fff9_100%)] text-foreground">
        <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 px-4 py-6 sm:px-6 lg:px-8">
          <AppHeader backHref="/" />
          <Card>
            <CardContent className="px-6 py-10 text-sm text-red-600">{error}</CardContent>
          </Card>
        </div>
      </main>
    )
  }

  return (
    <main className="min-h-screen bg-[linear-gradient(135deg,#fff7fb_0%,#f2fbff_55%,#f7fff9_100%)] text-foreground">
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 px-4 py-6 sm:px-6 lg:px-8">
        <AppHeader backHref="/" />

        <Card>
          <CardHeader className="gap-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <CardTitle>{t.task.overview}</CardTitle>
              <div className="flex flex-wrap items-center gap-2">
                {task?.session_path ? (
                  <Button
                    variant="outline"
                    nativeButton={false}
                    render={<Link href={`/tasks/${id}/subtitle-debug`} />}
                  >
                    <Bug className="size-4" />
                    字幕调试
                  </Button>
                ) : null}
                <Badge className={statusBadgeClass(task?.status)}>{statusLabel(task?.status)}</Badge>
              </div>
            </div>
            <Progress value={progress} />
          </CardHeader>
          <CardContent>
            {task ? (
              <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-[120px_1fr]">
                {task.title ? (
                  <>
                    <dt className="text-muted-foreground">{t.task.title}</dt>
                    <dd className="break-words font-medium">{task.title}</dd>
                  </>
                ) : null}
                <dt className="text-muted-foreground">URL</dt>
                <dd className="break-all">
                  <a href={task.url} target="_blank" rel="noreferrer" className="text-[#00aeec] hover:underline">
                    {task.url}
                  </a>
                </dd>
                <dt className="text-muted-foreground">{t.task.reviewMode}</dt>
                <dd>{task.review_mode}</dd>
                <dt className="text-muted-foreground">{t.task.taskId}</dt>
                <dd className="font-mono text-xs">{task.id}</dd>
                <dt className="text-muted-foreground">{t.task.created}</dt>
                <dd>{formatTime(task.created_at)}</dd>
                <dt className="text-muted-foreground">{t.task.started}</dt>
                <dd>{formatTime(task.started_at)}</dd>
                <dt className="text-muted-foreground">{t.task.completed}</dt>
                <dd>{formatTime(task.completed_at) || "—"}</dd>
                {task.session_path ? (
                  <>
                    <dt className="text-muted-foreground">{t.task.session}</dt>
                    <dd className="break-all text-xs text-muted-foreground">{task.session_path}</dd>
                  </>
                ) : null}
              </dl>
            ) : (
              <div className="py-6 text-center text-sm text-muted-foreground">{t.task.loading}</div>
            )}
          </CardContent>
        </Card>

        {isWaitingRoi && task?.session_path ? (
          <Card>
            <CardHeader>
              <CardTitle>选择字幕 ROI</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="text-sm text-muted-foreground">
                下载已完成。请在有字幕的画面上框选一个或多个字幕区域，然后继续处理。
              </p>
              <SubtitleRoiEditor
                initialAreas={task.subtitle_areas}
                frameUrl={(timeMs) => taskRoiFrameUrl(id, timeMs, 960)}
                onSave={async (areas) => {
                  const next = await saveTaskRoi(id, areas)
                  setTask(next)
                }}
                saveLabel="保存 ROI 并继续"
              />
            </CardContent>
          </Card>
        ) : null}

        {isWaitingReview ? (
          <Card>
            <CardHeader>
              <CardTitle>{t.task.review}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-sm text-muted-foreground">{t.task.reviewHelp}</p>
              {subtitles.length ? (
                <div className="grid gap-3">
                  {subtitles.map((line, index) => (
                    <div key={line.id} className="grid gap-3 rounded-lg border border-border bg-background p-3 lg:grid-cols-[80px_110px_110px_150px_minmax(0,1fr)]">
                      <div className="flex items-center gap-2">
                        <span
                          className="size-4 shrink-0 rounded-sm border border-border"
                          style={{ backgroundColor: rgb(line.color_rgb) }}
                        />
                        <span className="font-mono text-xs text-muted-foreground">#{line.id}</span>
                      </div>
                      <div className="grid gap-1">
                        <Label htmlFor={`start-${line.id}`} className="text-xs">{t.task.start}</Label>
                        <Input
                          id={`start-${line.id}`}
                          value={msToSeconds(line.start_ms)}
                          inputMode="decimal"
                          onChange={(event) =>
                            setSubtitles((current) =>
                              current.map((item, i) =>
                                i === index ? { ...item, start_ms: secondsToMs(event.target.value) } : item
                              )
                            )
                          }
                        />
                      </div>
                      <div className="grid gap-1">
                        <Label htmlFor={`end-${line.id}`} className="text-xs">{t.task.end}</Label>
                        <Input
                          id={`end-${line.id}`}
                          value={msToSeconds(line.end_ms)}
                          inputMode="decimal"
                          onChange={(event) =>
                            setSubtitles((current) =>
                              current.map((item, i) =>
                                i === index ? { ...item, end_ms: secondsToMs(event.target.value) } : item
                              )
                            )
                          }
                        />
                      </div>
                      <div className="grid gap-1">
                        <Label className="text-xs">{t.task.speaker}</Label>
                        <Select
                          value={line.speaker_id || "speaker_1"}
                          onValueChange={(value) =>
                            setSubtitles((current) =>
                              current.map((item, i) =>
                                i === index ? { ...item, speaker_id: value || "speaker_1" } : item
                              )
                            )
                          }
                        >
                          <SelectTrigger>
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            {speakers.map((speaker) => (
                              <SelectItem key={speaker} value={speaker}>
                                {speaker}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>
                      <div className="grid gap-1">
                        <Label htmlFor={`text-${line.id}`} className="text-xs">{t.task.text}</Label>
                        <Textarea
                          id={`text-${line.id}`}
                          value={line.text}
                          onChange={(event) =>
                            setSubtitles((current) =>
                              current.map((item, i) =>
                                i === index ? { ...item, text: event.target.value } : item
                              )
                            )
                          }
                          className="min-h-16"
                        />
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="py-6 text-center text-sm text-muted-foreground">{t.common.loading}</div>
              )}
              <div className="flex justify-end">
                <Button onClick={handleContinue} disabled={continuing || subtitles.length === 0}>
                  {continuing ? <Loader2 className="size-4 animate-spin" /> : <Save className="size-4" />}
                  {continuing ? t.task.continuing : t.task.continue}
                </Button>
              </div>
              {reviewError ? (
                <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
                  {reviewError}
                </div>
              ) : null}
            </CardContent>
          </Card>
        ) : null}

        {task?.status === "succeeded" && task.final_video_path ? (
          <Card>
            <CardHeader>
              <CardTitle>{t.task.finalVideo}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <video
                key={task.id}
                src={finalVideoUrl(task.id)}
                controls
                preload="metadata"
                className="w-full rounded-md border border-emerald-200 bg-black"
              />
              <p className="break-all text-xs text-muted-foreground">{task.final_video_path}</p>
              <Button nativeButton={false} render={<a href={finalVideoDownloadUrl(task.id)} />}>
                <Download className="size-4" />
                {t.task.download}
              </Button>
            </CardContent>
          </Card>
        ) : null}

        <Card>
          <CardHeader>
            <CardTitle>{t.task.stages}</CardTitle>
          </CardHeader>
          <CardContent>
            {task ? (
              <ol className="grid gap-3">
                {task.stages.map((stage, index) => (
                  <li
                    key={stage.name}
                    className="flex items-start gap-3 rounded-lg border border-border bg-background px-4 py-3"
                  >
                    <div className="mt-0.5">{stageIcon(stage.status)}</div>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-xs text-muted-foreground">#{index + 1}</span>
                        <p className="font-medium">{stageLabel(stage.name, stage.label)}</p>
                        <Badge className={statusBadgeClass(stage.status)}>{statusLabel(stage.status)}</Badge>
                        {stage.started_at ? (
                          <span className="text-xs text-muted-foreground">
                            {durationOf(stage.started_at, stage.completed_at)}
                          </span>
                        ) : null}
                      </div>
                      <p className="mt-1 text-sm text-muted-foreground">
                        {stage.error_message || stage.last_message || t.common.waiting}
                      </p>
                    </div>
                  </li>
                ))}
              </ol>
            ) : null}

            {task?.error_message ? (
              <div className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
                {task.error_message}
              </div>
            ) : null}
            {isFailed ? (
              <div className="mt-4 flex flex-col gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-3 sm:flex-row sm:items-center sm:justify-between">
                <p className="text-sm text-amber-800">{t.task.resumeHelp}</p>
                <Button onClick={handleResume} disabled={resuming}>
                  {resuming ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />}
                  {resuming ? t.task.resuming : t.task.resumeTask}
                </Button>
              </div>
            ) : null}
            {resumeError ? (
              <div className="mt-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
                {resumeError}
              </div>
            ) : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>{t.task.runLog}</CardTitle>
            <FileText className="size-4 text-muted-foreground" />
          </CardHeader>
          <CardContent>
            <ScrollArea className="h-80 rounded-lg border bg-zinc-950 p-3 text-xs text-zinc-100">
              {log ? (
                <pre className="whitespace-pre-wrap break-words font-mono">{log}</pre>
              ) : (
                <p className="text-zinc-400">{t.task.emptyLog}</p>
              )}
            </ScrollArea>
          </CardContent>
        </Card>

        <Card className="border-red-200">
          <CardHeader>
            <CardTitle className="text-red-700">{t.task.dangerZone}</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-sm text-muted-foreground">{t.task.rerunHelp}</p>
              <Dialog open={rerunOpen} onOpenChange={setRerunOpen}>
                <DialogTrigger
                  render={
                    <Button variant="outline" disabled={!task || isRunning}>
                      <RotateCw className="size-4" />
                      {t.task.rerunTask}
                    </Button>
                  }
                />
                <DialogContent>
                  <DialogHeader>
                    <DialogTitle>{t.task.rerunTitle}</DialogTitle>
                    <DialogDescription>{t.task.rerunDescription}</DialogDescription>
                  </DialogHeader>
                  {rerunError ? (
                    <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
                      {rerunError}
                    </div>
                  ) : null}
                  <DialogFooter>
                    <DialogClose render={<Button variant="outline" disabled={rerunning} />}>
                      {t.common.cancel}
                    </DialogClose>
                    <Button onClick={handleRerun} disabled={rerunning}>
                      {rerunning ? <Loader2 className="size-4 animate-spin" /> : <RotateCw className="size-4" />}
                      {rerunning ? t.task.rerunning : t.task.confirmRerun}
                    </Button>
                  </DialogFooter>
                </DialogContent>
              </Dialog>
            </div>
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-sm text-muted-foreground">
                {t.task.deleteHelp} <code className="font-mono text-xs">workfolder/</code>
                {t.common.sentenceEnd}
              </p>
              <Dialog open={deleteOpen} onOpenChange={setDeleteOpen}>
                <DialogTrigger
                  render={
                    <Button variant="destructive" disabled={!task || isRunning}>
                      <Trash2 className="size-4" />
                      {t.task.deleteTask}
                    </Button>
                  }
                />
                <DialogContent>
                  <DialogHeader>
                    <DialogTitle>{t.task.deleteTitle}</DialogTitle>
                    <DialogDescription>{t.task.deleteDescription}</DialogDescription>
                  </DialogHeader>
                  {deleteError ? (
                    <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
                      {deleteError}
                    </div>
                  ) : null}
                  <DialogFooter>
                    <DialogClose render={<Button variant="outline" disabled={deleting} />}>
                      {t.common.cancel}
                    </DialogClose>
                    <Button variant="destructive" onClick={handleDelete} disabled={deleting}>
                      {deleting ? <Loader2 className="size-4 animate-spin" /> : <Trash2 className="size-4" />}
                      {deleting ? t.task.deleting : t.task.confirmDelete}
                    </Button>
                  </DialogFooter>
                </DialogContent>
              </Dialog>
            </div>
            {isRunning ? (
              <p className="text-xs text-amber-600">{t.task.runningLocked}</p>
            ) : null}
          </CardContent>
        </Card>
      </div>
    </main>
  )
}
