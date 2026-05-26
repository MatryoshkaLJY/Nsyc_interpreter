"use client"

import Image from "next/image"
import { use, useCallback, useEffect, useMemo, useState } from "react"
import { RefreshCw } from "lucide-react"

import {
  SubtitleDebugLine,
  SubtitleDebugResponse,
  getSubtitleDebug,
  saveSubtitleAreas,
  subtitleDebugFrameUrl,
  subtitleCropUrl,
} from "@/lib/api"
import { AppHeader } from "@/components/app-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { SubtitleRoiEditor, areaLabel } from "@/components/subtitle-roi-editor"
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"

function rgb([r, g, b]: [number, number, number]) {
  return `rgb(${r}, ${g}, ${b})`
}

function rgbText([r, g, b]: [number, number, number]) {
  return `${r}, ${g}, ${b}`
}

function isNearWhite([r, g, b]: [number, number, number]) {
  return Math.min(r, g, b) >= 210 && Math.max(r, g, b) - Math.min(r, g, b) <= 36
}

function formatSeconds(ms: number) {
  return `${(ms / 1000).toFixed(3)}s`
}

function speakerCounts(lines: SubtitleDebugLine[]) {
  const counts = new Map<string, number>()
  for (const line of lines) {
    counts.set(line.clustered_speaker_id, (counts.get(line.clustered_speaker_id) || 0) + 1)
  }
  return Array.from(counts.entries()).sort((a, b) =>
    a[0].localeCompare(b[0], undefined, { numeric: true })
  )
}

export default function SubtitleDebugPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const [debug, setDebug] = useState<SubtitleDebugResponse | null>(null)
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    setLoading(true)
    setError("")
    try {
      const next = await getSubtitleDebug(id)
      setDebug(next)
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载字幕调试数据失败")
    } finally {
      setLoading(false)
    }
  }, [id])

  useEffect(() => {
    load()
  }, [load])

  const nearWhiteCount = useMemo(
    () => debug?.lines.filter((line) => isNearWhite(line.color_rgb)).length || 0,
    [debug]
  )
  const counts = useMemo(() => speakerCounts(debug?.lines || []), [debug])

  return (
    <main className="min-h-screen bg-[linear-gradient(135deg,#fff7fb_0%,#f2fbff_55%,#f7fff9_100%)] text-foreground">
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-4 py-6 sm:px-6 lg:px-8">
        <AppHeader backHref={`/tasks/${id}`} />

        <Card>
          <CardHeader className="gap-3">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <CardTitle>字幕提取与聚类调试</CardTitle>
                <p className="mt-1 break-all text-xs text-muted-foreground">{id}</p>
              </div>
              <Button variant="outline" onClick={load} disabled={loading}>
                <RefreshCw className={loading ? "size-4 animate-spin" : "size-4"} />
                刷新
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            {error ? (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
                {error}
              </div>
            ) : null}
            {debug ? (
              <div className="grid gap-4">
                <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm md:grid-cols-[140px_1fr]">
                  <dt className="text-muted-foreground">字幕数</dt>
                  <dd>{debug.lines.length}</dd>
                  <dt className="text-muted-foreground">重聚类 speaker</dt>
                  <dd className="flex flex-wrap gap-2">
                    {counts.map(([speaker, count]) => (
                      <Badge key={speaker} variant="outline">
                        {speaker}: {count}
                      </Badge>
                    ))}
                  </dd>
                  <dt className="text-muted-foreground">近白颜色</dt>
                  <dd>{nearWhiteCount}</dd>
                  <dt className="text-muted-foreground">裁剪滤镜</dt>
                  <dd className="break-all font-mono text-xs">{debug.crop_filter}</dd>
                  <dt className="text-muted-foreground">字幕区域</dt>
                  <dd className="font-mono text-xs">
                    {debug.subtitle_areas.map((area, index) => (
                      <span key={`${area.join("-")}-${index}`} className="mr-3">
                        ROI {index + 1}: {areaLabel(area)}
                      </span>
                    ))}
                  </dd>
                  <dt className="text-muted-foreground">采样宽度</dt>
                  <dd>{debug.color_sample_width}px</dd>
                  <dt className="text-muted-foreground">字幕文件</dt>
                  <dd className="break-all text-xs text-muted-foreground">{debug.subtitles_file}</dd>
                  <dt className="text-muted-foreground">视频文件</dt>
                  <dd className="break-all text-xs text-muted-foreground">{debug.video_file}</dd>
                </dl>
                <SubtitleRoiEditor
                  initialAreas={debug.subtitle_areas}
                  frameUrl={(timeMs) => subtitleDebugFrameUrl(id, debug.lines[0]?.id, 960)}
                  onSave={async (nextAreas) => {
                    await saveSubtitleAreas(nextAreas)
                    await load()
                  }}
                  saveLabel="保存为默认 ROI"
                />
              </div>
            ) : loading ? (
              <div className="py-8 text-center text-sm text-muted-foreground">加载中</div>
            ) : null}
          </CardContent>
        </Card>

        {debug ? (
          <div className="grid gap-3">
            {debug.lines.map((line, index) => {
              const nearWhite = isNearWhite(line.color_rgb)
              const savedSpeaker = line.speaker_id || "未设置"
              const speakerChanged = savedSpeaker !== line.clustered_speaker_id

              return (
                <Card key={line.id}>
                  <CardContent className="grid gap-4 p-4 lg:grid-cols-[minmax(260px,420px)_minmax(0,1fr)]">
                    <div className="min-w-0">
                      <div className="relative aspect-[16/6] w-full overflow-hidden rounded-md border border-border bg-black">
                        <Image
                          src={subtitleCropUrl(id, line.id, 720)}
                          alt={`subtitle crop ${line.id}`}
                          fill
                          unoptimized
                          sizes="(min-width: 1024px) 420px, 100vw"
                          className="object-contain"
                        />
                      </div>
                    </div>
                    <div className="grid min-w-0 gap-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant="secondary">#{index + 1}</Badge>
                        <span className="font-mono text-xs text-muted-foreground">{line.id}</span>
                        <span className="text-xs text-muted-foreground">
                          {formatSeconds(line.start_ms)} - {formatSeconds(line.end_ms)}
                        </span>
                        {nearWhite ? (
                          <Badge className="border-amber-200 bg-amber-50 text-amber-800" variant="outline">
                            近白
                          </Badge>
                        ) : null}
                      </div>

                      <p className="break-words text-sm leading-6">{line.text}</p>

                      <div className="grid gap-2 text-sm sm:grid-cols-2 xl:grid-cols-4">
                        <div className="rounded-md border border-border bg-background px-3 py-2">
                          <p className="text-xs text-muted-foreground">采样颜色</p>
                          <div className="mt-2 flex items-center gap-2">
                            <span
                              className="size-5 shrink-0 rounded-sm border border-border"
                              style={{ backgroundColor: rgb(line.color_rgb) }}
                            />
                            <span className="font-mono text-xs">{rgbText(line.color_rgb)}</span>
                          </div>
                        </div>
                        <div className="rounded-md border border-border bg-background px-3 py-2">
                          <p className="text-xs text-muted-foreground">当前 speaker</p>
                          <p className="mt-2 font-mono text-xs">{savedSpeaker}</p>
                        </div>
                        <div className="rounded-md border border-border bg-background px-3 py-2">
                          <p className="text-xs text-muted-foreground">重聚类 speaker</p>
                          <p className="mt-2 font-mono text-xs">{line.clustered_speaker_id}</p>
                        </div>
                        <div className="rounded-md border border-border bg-background px-3 py-2">
                          <p className="text-xs text-muted-foreground">聚类差异</p>
                          <p className={speakerChanged ? "mt-2 text-xs text-amber-700" : "mt-2 text-xs text-emerald-700"}>
                            {speakerChanged ? "不同" : "一致"}
                          </p>
                        </div>
                      </div>
                    </div>
                  </CardContent>
                </Card>
              )
            })}
          </div>
        ) : null}
      </div>
    </main>
  )
}
