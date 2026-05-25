"use client"

import { FormEvent, useEffect, useState } from "react"
import { Settings } from "lucide-react"

import {
  getFFmpegSettings,
  getVSESettings,
  getYtdlpSettings,
  saveFFmpegSettings,
  saveVSESettings,
  saveYtdlpSettings,
  type VideoEncoderOption,
  type VSESettings,
} from "@/lib/api"
import { LANGUAGE_OPTIONS, useI18n } from "@/lib/i18n"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

type SettingsForm = {
  proxyPort: string
  videoEncoder: string
  vseInstallDir: string
  ocrMode: VSESettings["ocr_mode"]
}

const defaultSettings: SettingsForm = {
  proxyPort: "",
  videoEncoder: "copy",
  vseInstallDir: "",
  ocrMode: "auto",
}

const defaultVideoEncoderOptions: VideoEncoderOption[] = [
  { value: "copy", label: "copy (preserve original video)" },
  { value: "libx264", label: "libx264 (CPU)" },
]

export function SettingsDialog() {
  const { language, setLanguage, t } = useI18n()
  const [open, setOpen] = useState(false)
  const [settings, setSettings] = useState(defaultSettings)
  const [message, setMessage] = useState("")
  const [videoEncoderOptions, setVideoEncoderOptions] =
    useState<VideoEncoderOption[]>(defaultVideoEncoderOptions)
  const [ocrModes, setOcrModes] = useState<VSESettings["ocr_modes"]>(["fast", "auto", "accurate"])

  useEffect(() => {
    if (!open) return
    Promise.all([getYtdlpSettings(), getFFmpegSettings(), getVSESettings()])
      .then(([ytdlp, ffmpeg, vse]) => {
        setSettings({
          proxyPort: ytdlp.proxy_port,
          videoEncoder: ffmpeg.video_encoder || "copy",
          vseInstallDir: vse.install_dir,
          ocrMode: vse.ocr_mode,
        })
        setVideoEncoderOptions(
          ffmpeg.video_encoders.length ? ffmpeg.video_encoders : defaultVideoEncoderOptions
        )
        setOcrModes(vse.ocr_modes.length ? vse.ocr_modes : ["fast", "auto", "accurate"])
        setMessage("")
      })
      .catch((err) => setMessage(err instanceof Error ? err.message : t.settings.saveError))
  }, [open, t.settings.saveError])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setMessage("")
    try {
      const ytdlp = await saveYtdlpSettings({ proxy_port: settings.proxyPort })
      const ffmpeg = await saveFFmpegSettings({ video_encoder: settings.videoEncoder })
      const vse = await saveVSESettings({
        install_dir: settings.vseInstallDir,
        ocr_mode: settings.ocrMode,
      })
      setSettings({
        proxyPort: ytdlp.proxy_port,
        videoEncoder: ffmpeg.video_encoder,
        vseInstallDir: vse.install_dir,
        ocrMode: vse.ocr_mode,
      })
      setVideoEncoderOptions(
        ffmpeg.video_encoders.length ? ffmpeg.video_encoders : defaultVideoEncoderOptions
      )
      setOcrModes(vse.ocr_modes)
      setMessage(t.settings.saved)
    } catch (err) {
      setMessage(err instanceof Error ? err.message : t.settings.saveError)
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button variant="outline" />}>
        <Settings className="size-4" />
        {t.settings.button}
      </DialogTrigger>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-hidden sm:max-w-xl">
        <form onSubmit={submit} className="flex max-h-[calc(100dvh-4rem)] min-h-0 flex-col">
          <DialogHeader className="shrink-0 pr-8">
            <DialogTitle>{t.settings.title}</DialogTitle>
            <DialogDescription>{t.settings.description}</DialogDescription>
          </DialogHeader>
          <div className="mt-4 grid min-h-0 gap-4 overflow-y-auto pr-1 pb-4">
            <div className="grid gap-2">
              <Label htmlFor="uiLanguage">{t.settings.language}</Label>
              <Select
                value={language}
                onValueChange={(value) => {
                  if (value === "en" || value === "zh") setLanguage(value)
                }}
              >
                <SelectTrigger id="uiLanguage">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {LANGUAGE_OPTIONS.map((option) => (
                    <SelectItem key={option.value} value={option.value}>
                      {option.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid gap-2">
              <Label htmlFor="proxyPort">{t.settings.proxyPort}</Label>
              <Input
                id="proxyPort"
                inputMode="numeric"
                value={settings.proxyPort}
                onChange={(event) =>
                  setSettings((current) => ({ ...current, proxyPort: event.target.value }))
                }
                placeholder="7890"
              />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="videoEncoder">{t.settings.videoEncoder}</Label>
              <Select
                value={settings.videoEncoder}
                onValueChange={(value) =>
                  setSettings((current) => ({ ...current, videoEncoder: value || "copy" }))
                }
              >
                <SelectTrigger id="videoEncoder">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {videoEncoderOptions.map((encoder) => (
                    <SelectItem key={encoder.value} value={encoder.value}>
                      {encoder.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid gap-2">
              <Label htmlFor="vseInstallDir">{t.settings.vseInstallDir}</Label>
              <Input
                id="vseInstallDir"
                value={settings.vseInstallDir}
                onChange={(event) =>
                  setSettings((current) => ({ ...current, vseInstallDir: event.target.value }))
                }
                placeholder="/path/to/video-subtitle-extractor"
              />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="ocrMode">{t.settings.ocrMode}</Label>
              <Select
                value={settings.ocrMode}
                onValueChange={(value) =>
                  setSettings((current) => ({
                    ...current,
                    ocrMode:
                      value === "fast" || value === "accurate" || value === "auto"
                        ? value
                        : "auto",
                  }))
                }
              >
                <SelectTrigger id="ocrMode">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {ocrModes.map((mode) => (
                    <SelectItem key={mode} value={mode}>
                      {t.settings[mode]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            {message ? <p className="text-sm text-muted-foreground">{message}</p> : null}
          </div>
          <DialogFooter className="shrink-0">
            <Button type="submit">{t.settings.save}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
