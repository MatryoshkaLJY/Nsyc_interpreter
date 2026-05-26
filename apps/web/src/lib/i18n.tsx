"use client"

import { createContext, ReactNode, useContext, useEffect, useMemo, useState } from "react"

export type UiLanguage = "en" | "zh"

const STORAGE_KEY = "nsyc-ui-language"

export const LANGUAGE_OPTIONS: { value: UiLanguage; label: string }[] = [
  { value: "zh", label: "中文" },
  { value: "en", label: "English" },
]

type Messages = {
  common: Record<string, string>
  home: Record<string, string>
  task: Record<string, string>
  settings: Record<string, string>
  status: Record<string, string>
  stages: Record<string, string>
}

const messages: Record<UiLanguage, Messages> = {
  zh: {
    common: {
      back: "返回",
      cancel: "取消",
      close: "关闭",
      loading: "加载中",
      sentenceEnd: "。",
      waiting: "等待中",
      save: "保存",
    },
    home: {
      createTitle: "新建配音任务",
      urlLabel: "Bilibili 链接",
      reviewMode: "字幕校对",
      autoReview: "全自动",
      manualReview: "OCR 后暂停校对",
      submitting: "提交中",
      createTask: "创建任务",
      taskHistory: "任务历史",
      empty: "暂无任务。输入 Bilibili 视频链接后开始。",
      loadError: "加载任务失败",
      createError: "创建任务失败",
      tools: "运行环境",
      blockers: "存在阻塞项",
      ready: "关键工具可用",
    },
    task: {
      overview: "任务概览",
      title: "标题",
      taskId: "任务 ID",
      reviewMode: "校对模式",
      created: "创建时间",
      started: "开始时间",
      completed: "完成时间",
      session: "会话目录",
      loading: "正在加载任务...",
      finalVideo: "最终视频",
      download: "下载",
      stages: "处理阶段",
      review: "字幕校对",
      reviewHelp: "修改 OCR 文本、起止时间和 speaker 后继续生成配音。",
      continue: "保存并继续",
      continuing: "继续中",
      saveError: "保存字幕失败",
      continueError: "继续任务失败",
      resumeHelp: "从失败阶段继续执行。已经成功的阶段会复用缓存结果。",
      resuming: "继续中",
      resumeTask: "继续任务",
      runLog: "运行日志",
      emptyLog: "任务开始后会显示日志。",
      dangerZone: "危险操作",
      rerunHelp: "清空会话目录，并从头重新运行这个链接。",
      rerunTask: "重跑任务",
      rerunTitle: "确认重跑这个任务？",
      rerunDescription: "现有日志、会话目录和最终视频会被删除，然后重新排队。",
      rerunning: "重跑中",
      confirmRerun: "确认重跑",
      deleteHelp: "删除这个任务、运行日志，以及对应的整个会话目录：",
      deleteTask: "删除任务",
      deleteTitle: "确认删除这个任务？",
      deleteDescription: "这会永久删除任务记录、日志文件和整个会话目录。此操作无法撤销。",
      deleting: "删除中",
      confirmDelete: "确认删除",
      runningLocked: "运行中的任务不能重跑或删除，请等待任务完成或失败。",
      loadError: "加载任务失败",
      deleteError: "删除任务失败",
      rerunError: "重跑任务失败",
      resumeError: "继续任务失败",
      start: "开始",
      end: "结束",
      speaker: "Speaker",
      text: "文本",
    },
    settings: {
      button: "设置",
      title: "运行设置",
      description: "设置会由 FastAPI 后端保存在本机。",
      language: "界面语言",
      proxyPort: "yt-dlp 代理端口",
      videoEncoder: "视频编码器",
      vseInstallDir: "VSE 安装目录",
      ocrMode: "OCR 模式",
      fast: "fast",
      auto: "auto",
      accurate: "accurate",
      save: "保存设置",
      saved: "设置已保存。",
      saveError: "保存设置失败",
    },
    status: {
      queued: "排队中",
      running: "运行中",
      waiting_roi: "等待选择 ROI",
      waiting_review: "等待校对",
      succeeded: "已完成",
      failed: "失败",
      pending: "等待中",
    },
    stages: {
      download: "下载视频",
      demucs: "分离人声与背景音",
      subtitle_ocr: "硬字幕 OCR",
      speaker_cluster: "按字幕颜色聚类",
      reference_audio: "提取参考人声",
      tts: "生成中文配音",
      align: "时长对齐",
      mix: "混音",
      remux: "重混进视频",
      done: "已完成",
    },
  },
  en: {
    common: {
      back: "Back",
      cancel: "Cancel",
      close: "Close",
      loading: "loading",
      sentenceEnd: ".",
      waiting: "Waiting",
      save: "Save",
    },
    home: {
      createTitle: "Create dubbing task",
      urlLabel: "Bilibili URL",
      reviewMode: "Subtitle review",
      autoReview: "Auto",
      manualReview: "Pause after OCR",
      submitting: "Submitting",
      createTask: "Create task",
      taskHistory: "Task history",
      empty: "No tasks yet. Submit a Bilibili video URL to start.",
      loadError: "Failed to load tasks",
      createError: "Failed to create task",
      tools: "Runtime tools",
      blockers: "Blocking issues",
      ready: "Required tools ready",
    },
    task: {
      overview: "Task overview",
      title: "Title",
      taskId: "Task ID",
      reviewMode: "Review mode",
      created: "Created",
      started: "Started",
      completed: "Completed",
      session: "Session",
      loading: "Loading task...",
      finalVideo: "Final video",
      download: "Download",
      stages: "Stages",
      review: "Subtitle review",
      reviewHelp: "Edit OCR text, timings, and speaker IDs before continuing.",
      continue: "Save and continue",
      continuing: "Continuing",
      saveError: "Failed to save subtitles",
      continueError: "Failed to continue task",
      resumeHelp: "Resume from the failed stage. Already-succeeded stages will be reused from cache.",
      resuming: "Resuming",
      resumeTask: "Resume task",
      runLog: "Run log",
      emptyLog: "Logs will appear once the task starts.",
      dangerZone: "Danger zone",
      rerunHelp: "Wipe the session directory and run this URL again from scratch.",
      rerunTask: "Rerun task",
      rerunTitle: "Rerun this task?",
      rerunDescription: "Existing logs, session directory and final video will be deleted, then the URL is re-queued.",
      rerunning: "Rerunning",
      confirmRerun: "Confirm rerun",
      deleteHelp: "Delete this task, its log, and the entire session directory under",
      deleteTask: "Delete task",
      deleteTitle: "Delete this task?",
      deleteDescription: "This permanently removes the task record, log file, and session directory.",
      deleting: "Deleting",
      confirmDelete: "Confirm delete",
      runningLocked: "Running tasks cannot be rerun or deleted. Wait until it finishes or fails.",
      loadError: "Failed to load task",
      deleteError: "Failed to delete task",
      rerunError: "Failed to rerun task",
      resumeError: "Failed to resume task",
      start: "Start",
      end: "End",
      speaker: "Speaker",
      text: "Text",
    },
    settings: {
      button: "Settings",
      title: "Runtime settings",
      description: "Stored locally by the FastAPI backend.",
      language: "Interface language",
      proxyPort: "yt-dlp proxy port",
      videoEncoder: "Video encoder",
      vseInstallDir: "VSE install directory",
      ocrMode: "OCR mode",
      fast: "fast",
      auto: "auto",
      accurate: "accurate",
      save: "Save settings",
      saved: "Settings saved.",
      saveError: "Failed to save settings",
    },
    status: {
      queued: "queued",
      running: "running",
      waiting_roi: "waiting ROI",
      waiting_review: "waiting review",
      succeeded: "succeeded",
      failed: "failed",
      pending: "pending",
    },
    stages: {
      download: "Download",
      demucs: "Demucs",
      subtitle_ocr: "Subtitle OCR",
      speaker_cluster: "Speaker cluster",
      reference_audio: "Reference audio",
      tts: "VoxCPM2 TTS",
      align: "Align",
      mix: "Mix",
      remux: "Remux",
      done: "Done",
    },
  },
}

type LanguageContextValue = {
  language: UiLanguage
  setLanguage: (language: UiLanguage) => void
  t: Messages
  activeTasksText: (count: number) => string
  statusLabel: (status?: string | null) => string
  stageLabel: (name?: string | null, fallback?: string | null) => string
}

const LanguageContext = createContext<LanguageContextValue | null>(null)

function isLanguage(value: string | null): value is UiLanguage {
  return value === "en" || value === "zh"
}

function setDocumentLanguage(language: UiLanguage) {
  document.documentElement.lang = language === "zh" ? "zh-CN" : "en"
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguageState] = useState<UiLanguage>("zh")

  useEffect(() => {
    const saved = window.localStorage.getItem(STORAGE_KEY)
    if (!isLanguage(saved)) return
    window.setTimeout(() => setLanguageState(saved), 0)
  }, [])

  useEffect(() => {
    setDocumentLanguage(language)
  }, [language])

  const value = useMemo<LanguageContextValue>(() => {
    const t = messages[language]
    return {
      language,
      setLanguage: (next) => {
        setLanguageState(next)
        window.localStorage.setItem(STORAGE_KEY, next)
        setDocumentLanguage(next)
      },
      t,
      activeTasksText: (count) =>
        language === "zh"
          ? `${count} 个任务正在排队、运行或等待校对`
          : `${count} task${count > 1 ? "s" : ""} active or waiting`,
      statusLabel: (status) => {
        if (!status) return t.common.loading
        return t.status[status] || status
      },
      stageLabel: (name, fallback) => {
        if (name && name in t.stages) return t.stages[name]
        if (fallback && fallback in t.stages) return t.stages[fallback]
        return fallback || name || t.common.waiting
      },
    }
  }, [language])

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>
}

export function useI18n() {
  const context = useContext(LanguageContext)
  if (!context) {
    throw new Error("useI18n must be used inside LanguageProvider")
  }
  return context
}
