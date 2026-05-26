"use client"

import { type PointerEvent, useEffect, useMemo, useRef, useState } from "react"

import { SubtitleArea } from "@/lib/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

function clamp(value: number) {
  return Math.max(0, Math.min(1, value))
}

function normalizeArea(start: { x: number; y: number }, end: { x: number; y: number }): SubtitleArea | null {
  const ymin = Math.min(start.y, end.y)
  const ymax = Math.max(start.y, end.y)
  const xmin = Math.min(start.x, end.x)
  const xmax = Math.max(start.x, end.x)
  if (ymax - ymin < 0.02 || xmax - xmin < 0.02) return null
  return [
    Number(ymin.toFixed(4)),
    Number(ymax.toFixed(4)),
    Number(xmin.toFixed(4)),
    Number(xmax.toFixed(4)),
  ]
}

function areaStyle(area: SubtitleArea) {
  const [ymin, ymax, xmin, xmax] = area
  return {
    left: `${xmin * 100}%`,
    top: `${ymin * 100}%`,
    width: `${(xmax - xmin) * 100}%`,
    height: `${(ymax - ymin) * 100}%`,
  }
}

export function areaLabel(area: SubtitleArea) {
  return `y ${Math.round(area[0] * 100)}-${Math.round(area[1] * 100)}%, x ${Math.round(area[2] * 100)}-${Math.round(area[3] * 100)}%`
}

function updateAreaPart(area: SubtitleArea, index: number, value: string): SubtitleArea {
  const next = [...area] as SubtitleArea
  next[index] = clamp(Number(value) / 100)
  if (next[1] <= next[0]) next[1] = clamp(next[0] + 0.02)
  if (next[3] <= next[2]) next[3] = clamp(next[2] + 0.02)
  return next.map((part) => Number(part.toFixed(4))) as SubtitleArea
}

function areasKey(areas: SubtitleArea[]) {
  return JSON.stringify(areas)
}

type SubtitleRoiEditorProps = {
  initialAreas: SubtitleArea[]
  frameUrl: (timeMs: number) => string
  onSave: (areas: SubtitleArea[]) => Promise<void>
  saveLabel?: string
  className?: string
}

export function SubtitleRoiEditor({
  initialAreas,
  frameUrl,
  onSave,
  saveLabel = "保存 ROI",
  className,
}: SubtitleRoiEditorProps) {
  const [areas, setAreas] = useState<SubtitleArea[]>(initialAreas)
  const [dirty, setDirty] = useState(false)
  const [dragStart, setDragStart] = useState<{ x: number; y: number } | null>(null)
  const [draftArea, setDraftArea] = useState<SubtitleArea | null>(null)
  const [frameSeconds, setFrameSeconds] = useState("3")
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState("")
  const initialAreasKey = useMemo(() => areasKey(initialAreas), [initialAreas])
  const syncedInitialKey = useRef(initialAreasKey)

  useEffect(() => {
    if (initialAreasKey === syncedInitialKey.current || dirty) return
    setAreas(initialAreas)
    syncedInitialKey.current = initialAreasKey
    setMessage("")
  }, [dirty, initialAreas, initialAreasKey])

  const timeMs = useMemo(() => {
    const value = Number.parseFloat(frameSeconds)
    return Number.isFinite(value) ? Math.max(0, Math.round(value * 1000)) : 0
  }, [frameSeconds])

  const pointFromEvent = (event: PointerEvent<HTMLDivElement>) => {
    const rect = event.currentTarget.getBoundingClientRect()
    return {
      x: clamp((event.clientX - rect.left) / Math.max(1, rect.width)),
      y: clamp((event.clientY - rect.top) / Math.max(1, rect.height)),
    }
  }

  const updateAreas = (updater: (current: SubtitleArea[]) => SubtitleArea[]) => {
    setDirty(true)
    setMessage("")
    setAreas(updater)
  }

  const handleSave = async () => {
    setSaving(true)
    setMessage("")
    try {
      await onSave(areas)
      syncedInitialKey.current = areasKey(areas)
      setDirty(false)
      setMessage("ROI 已保存")
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "保存 ROI 失败")
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className={className}>
      <div className="mb-3 flex flex-wrap items-end gap-2">
        <div className="grid gap-1">
          <label htmlFor="roi-frame-seconds" className="text-xs text-muted-foreground">
            预览时间
          </label>
          <Input
            id="roi-frame-seconds"
            value={frameSeconds}
            inputMode="decimal"
            className="w-24"
            onChange={(event) => setFrameSeconds(event.target.value)}
          />
        </div>
        <span className="pb-2 text-xs text-muted-foreground">秒</span>
      </div>

      <div
        className="relative w-full touch-none select-none overflow-hidden rounded-md border border-border bg-black"
        onDragStart={(event) => event.preventDefault()}
        onPointerDown={(event) => {
          const point = pointFromEvent(event)
          setDragStart(point)
          setDraftArea(null)
          event.currentTarget.setPointerCapture(event.pointerId)
        }}
        onPointerMove={(event) => {
          if (!dragStart) return
          setDraftArea(normalizeArea(dragStart, pointFromEvent(event)))
        }}
        onPointerUp={(event) => {
          if (dragStart) {
            const area = normalizeArea(dragStart, pointFromEvent(event))
            if (area) updateAreas((current) => [...current, area].slice(0, 8))
          }
          setDragStart(null)
          setDraftArea(null)
          if (event.currentTarget.hasPointerCapture(event.pointerId)) {
            event.currentTarget.releasePointerCapture(event.pointerId)
          }
        }}
        onPointerCancel={(event) => {
          setDragStart(null)
          setDraftArea(null)
          if (event.currentTarget.hasPointerCapture(event.pointerId)) {
            event.currentTarget.releasePointerCapture(event.pointerId)
          }
        }}
      >
        <img
          src={frameUrl(timeMs)}
          alt="subtitle roi frame"
          draggable={false}
          className="pointer-events-none block w-full select-none"
        />
        {[...areas, ...(draftArea ? [draftArea] : [])].map((area, index) => (
          <div
            key={`${area.join("-")}-${index}`}
            className={
              index >= areas.length
                ? "pointer-events-none absolute border-2 border-dashed border-[#fb7299] bg-[#fb7299]/10"
                : "pointer-events-none absolute border-2 border-[#00aeec] bg-[#00aeec]/10"
            }
            style={areaStyle(area)}
          >
            <span className="absolute left-1 top-1 rounded-sm bg-black/65 px-1 text-[10px] text-white">
              {index + 1}
            </span>
          </div>
        ))}
      </div>

      <div className="mt-3 grid gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {areas.map((area, index) => (
            <Badge key={`${area.join("-")}-${index}`} variant="outline" className="h-auto gap-2 py-1">
              ROI {index + 1}: {areaLabel(area)}
              <button
                type="button"
                className="text-red-600"
                onClick={() => updateAreas((current) => current.filter((_, itemIndex) => itemIndex !== index))}
              >
                删除
              </button>
            </Badge>
          ))}
          <Button variant="outline" onClick={() => updateAreas(() => [])} disabled={!areas.length || saving}>
            清空
          </Button>
          <Button onClick={handleSave} disabled={!areas.length || saving}>
            {saving ? "保存中" : saveLabel}
          </Button>
          {message ? <span className="text-sm text-muted-foreground">{message}</span> : null}
        </div>

        {areas.length ? (
          <div className="grid gap-2">
            {areas.map((area, areaIndex) => (
              <div key={`inputs-${areaIndex}`} className="grid gap-2 rounded-md border border-border bg-background p-3 sm:grid-cols-[70px_repeat(4,minmax(0,1fr))]">
                <div className="self-center text-xs font-medium text-muted-foreground">ROI {areaIndex + 1}</div>
                {["ymin", "ymax", "xmin", "xmax"].map((label, partIndex) => (
                  <label key={label} className="grid gap-1 text-xs text-muted-foreground">
                    {label}
                    <Input
                      value={Math.round(area[partIndex] * 100).toString()}
                      inputMode="decimal"
                      onChange={(event) =>
                        updateAreas((current) =>
                          current.map((item, index) =>
                            index === areaIndex ? updateAreaPart(item, partIndex, event.target.value) : item
                          )
                        )
                      }
                    />
                  </label>
                ))}
              </div>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  )
}
