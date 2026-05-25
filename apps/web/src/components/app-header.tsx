"use client"

import Link from "next/link"
import { ArrowLeft } from "lucide-react"

import { Button } from "@/components/ui/button"
import { SettingsDialog } from "@/components/settings-dialog"
import { useI18n } from "@/lib/i18n"

export function AppHeader({ backHref }: { backHref?: string }) {
  const { t } = useI18n()

  return (
    <header className="flex flex-col gap-4 border-b border-[#00aeec]/25 pb-5 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-center gap-3">
        {backHref ? (
          <Button
            variant="ghost"
            size="icon-sm"
            nativeButton={false}
            render={<Link href={backHref} aria-label={t.common.back} />}
          >
            <ArrowLeft className="size-4" />
          </Button>
        ) : null}
        <Link href="/" className="flex items-center gap-3">
          <span className="grid size-9 place-items-center rounded-md bg-[#00aeec] text-sm font-bold text-white">
            中
          </span>
          <span className="text-lg font-semibold tracking-normal text-zinc-950">
            NSYC Interpreter
          </span>
        </Link>
      </div>
      <SettingsDialog />
    </header>
  )
}
