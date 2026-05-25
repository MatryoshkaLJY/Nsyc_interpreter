"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { FormEvent, useEffect, useMemo, useState } from "react"
import { ChevronRight, Play, RefreshCw } from "lucide-react"

import {
  HealthTools,
  ReviewMode,
  TaskSummary,
  createTask,
  getHealthTools,
  listTasks,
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
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { ScrollArea } from "@/components/ui/scroll-area"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

const REVIEW_MODE_STORAGE_KEY = "nsyc-review-mode"

function isActive(status: string) {
  return status === "queued" || status === "running" || status === "waiting_review"
}

function isReviewMode(value: string | null): value is ReviewMode {
  return value === "auto" || value === "manual"
}

function formatTime(value: string | null) {
  if (!value) return ""
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString()
}

function shortUrl(url: string) {
  return url.replace(/^https?:\/\/(www\.)?/, "")
}

function activeCount(tasks: TaskSummary[]) {
  return tasks.filter((task) => isActive(task.status)).length
}

function toolBadgeClass(status: string) {
  if (status === "ok") return "bg-[#00aeec] text-white border-transparent"
  if (status === "warning") return "bg-amber-100 text-amber-800 border-transparent"
  return "bg-[#ff0033]/10 text-[#ff0033] border-transparent"
}

export default function Home() {
  const router = useRouter()
  const { activeTasksText, stageLabel, statusLabel, t } = useI18n()
  const [url, setUrl] = useState("")
  const [reviewMode, setReviewMode] = useState<ReviewMode>("auto")
  const [tasks, setTasks] = useState<TaskSummary[]>([])
  const [health, setHealth] = useState<HealthTools | null>(null)
  const [error, setError] = useState("")
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    const saved = window.localStorage.getItem(REVIEW_MODE_STORAGE_KEY)
    if (isReviewMode(saved)) {
      window.setTimeout(() => setReviewMode(saved), 0)
    }
  }, [])

  async function refreshTasks() {
    const { tasks: list } = await listTasks()
    setTasks(list)
  }

  async function refreshHealth() {
    const next = await getHealthTools()
    setHealth(next)
  }

  useEffect(() => {
    let cancelled = false

    const load = async () => {
      try {
        const [{ tasks: list }, tools] = await Promise.all([listTasks(), getHealthTools()])
        if (!cancelled) {
          setTasks(list)
          setHealth(tools)
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : t.home.loadError)
      }
    }

    load()
    const interval = window.setInterval(() => {
      listTasks().then(({ tasks: list }) => {
        if (!cancelled) setTasks(list)
      }).catch(() => undefined)
    }, 2000)
    return () => {
      cancelled = true
      window.clearInterval(interval)
    }
  }, [t.home.loadError])

  function changeReviewMode(value: string | null) {
    if (!isReviewMode(value)) return
    setReviewMode(value)
    window.localStorage.setItem(REVIEW_MODE_STORAGE_KEY, value)
  }

  async function submitTask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    const submittedUrl = url.trim()
    if (!submittedUrl) return
    setSubmitting(true)
    try {
      const created = await createTask(submittedUrl, reviewMode)
      setUrl("")
      refreshTasks().catch(() => undefined)
      refreshHealth().catch(() => undefined)
      router.push(`/tasks/${created.id}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : t.home.createError)
    } finally {
      setSubmitting(false)
    }
  }

  const queued = activeCount(tasks)
  const canSubmit = Boolean(url.trim() && !submitting)
  const blockers = useMemo(() => {
    if (!health) return []
    return Object.entries(health.tools).filter(([, info]) => info.status !== "ok")
  }, [health])

  return (
    <main className="min-h-screen bg-[linear-gradient(135deg,#fff7fb_0%,#f2fbff_55%,#f7fff9_100%)] text-foreground">
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 px-4 py-6 sm:px-6 lg:px-8">
        <AppHeader />

        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
          <Card>
            <CardHeader>
              <CardTitle>{t.home.createTitle}</CardTitle>
            </CardHeader>
            <CardContent>
              <form onSubmit={submitTask} className="space-y-4">
                <div className="space-y-2">
                  <Label htmlFor="bilibili-url">{t.home.urlLabel}</Label>
                  <Input
                    id="bilibili-url"
                    value={url}
                    onChange={(event) => setUrl(event.target.value)}
                    placeholder="https://www.bilibili.com/video/BV..."
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="review-mode">{t.home.reviewMode}</Label>
                  <Select value={reviewMode} onValueChange={changeReviewMode}>
                    <SelectTrigger id="review-mode" className="h-10">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="auto">{t.home.autoReview}</SelectItem>
                      <SelectItem value="manual">{t.home.manualReview}</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="flex items-center justify-between gap-3">
                  {queued > 0 ? (
                    <p className="text-xs text-muted-foreground">
                      {activeTasksText(queued)}
                    </p>
                  ) : (
                    <span />
                  )}
                  <Button type="submit" disabled={!canSubmit}>
                    <Play className="size-4" />
                    {submitting ? t.home.submitting : t.home.createTask}
                  </Button>
                </div>
              </form>

              {error ? (
                <div className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
                  {error}
                </div>
              ) : null}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle>{t.home.tools}</CardTitle>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                onClick={() => refreshHealth().catch(() => undefined)}
              >
                <RefreshCw className="size-4" />
              </Button>
            </CardHeader>
            <CardContent>
              {health ? (
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-sm text-muted-foreground">
                      {blockers.length ? t.home.blockers : t.home.ready}
                    </p>
                    <Badge className={blockers.length ? toolBadgeClass("error") : toolBadgeClass("ok")}>
                      {blockers.length || "ok"}
                    </Badge>
                  </div>
                  <div className="grid gap-2">
                    {Object.entries(health.tools).map(([name, info]) => (
                      <div key={name} className="rounded-md border border-border px-3 py-2">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-xs">{name}</span>
                          <Badge className={toolBadgeClass(info.status)}>{info.status}</Badge>
                        </div>
                        <p className="mt-1 truncate text-xs text-muted-foreground">
                          {info.version || info.path || info.message || "—"}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="py-6 text-center text-sm text-muted-foreground">{t.common.loading}</div>
              )}
            </CardContent>
          </Card>
        </div>

        <Card>
          <CardHeader>
            <CardTitle>{t.home.taskHistory} ({tasks.length})</CardTitle>
          </CardHeader>
          <CardContent className="px-0">
            {tasks.length === 0 ? (
              <div className="px-6 py-12 text-center text-sm text-muted-foreground">
                {t.home.empty}
              </div>
            ) : (
              <ScrollArea className="max-h-[70dvh]">
                <ul className="flex flex-col">
                  {tasks.map((item) => (
                    <li key={item.id} className="border-b border-border/60 last:border-b-0">
                      <Link
                        href={`/tasks/${item.id}`}
                        className="flex w-full items-center gap-3 px-6 py-3 text-sm transition-colors hover:bg-muted/60"
                      >
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-left font-medium text-zinc-900">
                            {item.title || shortUrl(item.url)}
                          </p>
                          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                            <Badge className={statusBadgeClass(item.status)}>{statusLabel(item.status)}</Badge>
                            <span>{formatTime(item.created_at)}</span>
                            <span>{item.review_mode}</span>
                            {isActive(item.status) && item.current_stage ? (
                              <span>{stageLabel(item.current_stage)}</span>
                            ) : null}
                          </div>
                        </div>
                        <ChevronRight className="size-4 shrink-0 text-muted-foreground" />
                      </Link>
                    </li>
                  ))}
                </ul>
              </ScrollArea>
            )}
          </CardContent>
        </Card>
      </div>
    </main>
  )
}
