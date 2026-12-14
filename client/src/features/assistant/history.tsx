import { useEffect, useState } from "react"
import { List } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import type { Page } from "@/lib/api/http"
import { shopDateFormat } from "@/lib/format"
import { assistantApi, type ChatTurn, type Conversation } from "./api"

const timestamp = shopDateFormat({ day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })

export function History({ onSelect, disabled }: {
  onSelect: (id: string, turns: ChatTurn[]) => void; disabled: boolean
}) {
  const [open, setOpen] = useState(false)
  const [page, setPage] = useState(1)
  const [attempt, setAttempt] = useState(0)
  const [data, setData] = useState<Page<Conversation>>()
  const [failed, setFailed] = useState(false)
  const [selection, setSelection] = useState<string>()
  const [failedSelection, setFailedSelection] = useState<string>()

  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    assistantApi.conversations(page, controller.signal).then(setData).catch(() => {
      if (!controller.signal.aborted) setFailed(true)
    })
    return () => controller.abort()
  }, [open, page, attempt])

  useEffect(() => {
    if (!open || !selection) return
    const controller = new AbortController()
    assistantApi.conversation(selection, controller.signal).then(({ id, turns }) => {
      if (controller.signal.aborted) return
      setOpen(false)
      setSelection(undefined)
      onSelect(id, turns)
    }).catch(() => {
      if (controller.signal.aborted) return
      setFailedSelection(selection)
      setSelection(undefined)
    })
    return () => controller.abort()
  }, [open, selection, onSelect])

  function goTo(pageNumber: number) {
    setData(undefined)
    setFailedSelection(undefined)
    setPage(pageNumber)
  }

  return <Dialog open={open} onOpenChange={(next) => {
    setOpen(next)
    if (next) {
      goTo(1)
      setFailed(false)
      setSelection(undefined)
    }
  }}>
    <DialogTrigger render={<Button className="assistant-history" variant="outline" size="icon"
      aria-label="History" title="History" disabled={disabled} />}><List /></DialogTrigger>
    <DialogContent className="max-h-[80dvh] grid-rows-[auto_minmax(0,1fr)_auto]">
      <DialogHeader><DialogTitle>Chat history</DialogTitle></DialogHeader>
      {failed ? <p role="alert">Couldn’t load chat history.{" "}
        <Button variant="link" onClick={() => { setFailed(false); setAttempt((value) => value + 1) }}>Try again</Button>
      </p> : !data ? <p role="status">Loading chat history…</p> : !data.items.length ? <p>No past chats yet.</p> :
        <ul className="grid gap-1 overflow-y-auto">
          {data.items.map(({ id, title, updated_at }) => <li key={id}>
            <Button className="h-auto w-full flex-col items-start gap-0 whitespace-normal break-all py-2 text-left"
              variant="ghost" disabled={!!selection} onClick={() => { setFailedSelection(undefined); setSelection(id) }}>
              <span>{title}</span>
              <time className="text-xs text-muted-foreground" dateTime={updated_at}>{timestamp.format(new Date(updated_at))}</time>
            </Button>
            {selection === id && <p role="status">Opening chat…</p>}
            {failedSelection === id && <p role="alert">Couldn’t open this chat. Tap it to retry.</p>}
          </li>)}
        </ul>}
      {data && data.total_pages > 1 && <div className="flex justify-between">
        <Button variant="outline" disabled={page === 1 || !!selection} onClick={() => goTo(page - 1)}>Previous</Button>
        <Button variant="outline" disabled={page >= data.total_pages || !!selection} onClick={() => goTo(page + 1)}>Next</Button>
      </div>}
    </DialogContent>
  </Dialog>
}
