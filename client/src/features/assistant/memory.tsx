import { useEffect, useState, type FormEvent } from "react"

import { Button } from "@/components/ui/button"
import { getApiErrorMessage } from "@/lib/api/errors"
import type { Page } from "@/lib/api/http"
import { shopDateFormat } from "@/lib/format"
import { assistantApi, type Memory } from "./api"

const date = shopDateFormat({ day: "numeric", month: "short", year: "numeric" })

function MemoryNote({ note, changed }: { note: Memory; changed: () => void }) {
  const [text, setText] = useState(note.text)
  const [editing, setEditing] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  async function update(commit: () => Promise<unknown>) {
    setBusy(true)
    setError("")
    try {
      await commit()
      changed()
    } catch (reason) {
      setError(getApiErrorMessage(reason, "Couldn’t update this note. Try again."))
    } finally {
      setBusy(false)
    }
  }

  function save(event: FormEvent) {
    event.preventDefault()
    if (text.trim()) void update(() => assistantApi.saveMemory(note.id, { text: text.trim() }))
  }

  return <article className="assistant-record">
    <p className="assistant-memory-label">{note.kind.replaceAll("_", " ")} · {date.format(new Date(note.source_message_date))}
      {!note.active && " · Awaiting confirmation"}</p>
    {editing ? <form className="assistant-record" onSubmit={save}>
      <textarea aria-label="Memory note" value={text} maxLength={280} onChange={(event) => setText(event.target.value)} />
      <div className="assistant-controls">
        <Button type="submit" disabled={busy || !text.trim()}>Save</Button>
        <Button variant="outline" type="button" disabled={busy} onClick={() => setEditing(false)}>Cancel</Button>
      </div>
    </form> : <p>{note.text}</p>}
    {!editing && <div className="assistant-controls">
      {!note.active && <Button disabled={busy || deleting} onClick={() => void update(() => assistantApi.saveMemory(note.id, { active: true }))}>Confirm</Button>}
      <Button variant="outline" disabled={busy || deleting} onClick={() => setEditing(true)}>Edit</Button>
      {deleting ? <>
        <Button variant="destructive" disabled={busy} onClick={() => void update(() => assistantApi.deleteMemory(note.id))}>Delete note</Button>
        <Button variant="outline" disabled={busy} onClick={() => setDeleting(false)}>Cancel</Button>
      </> : <Button variant="ghost" disabled={busy} onClick={() => setDeleting(true)}>Delete</Button>}
    </div>}
    {error && <p role="alert">{error}</p>}
  </article>
}

export function MemoryPanel() {
  const [page, setPage] = useState(1)
  const [records, setRecords] = useState<Page<Memory>>()
  const [error, setError] = useState("")
  const [version, setVersion] = useState(0)
  function refresh() { setVersion((current) => current + 1) }

  useEffect(() => {
    const controller = new AbortController()
    assistantApi.memories(page, controller.signal).then((result) => {
      if (controller.signal.aborted) return
      if (page > 1 && result.items.length === 0) setPage(page - 1)
      else setRecords(result)
      setError("")
    }).catch(() => {
      if (!controller.signal.aborted) setError("Couldn’t load your notes.")
    })
    return () => controller.abort()
  }, [page, version])

  return <section className="assistant-records" aria-labelledby="owner-title">
    <h1 id="owner-title">What I’ve learned about you</h1>
    {error ? <p role="alert">{error}{" "}<button type="button" className="underline" onClick={refresh}>Try again</button></p>
      : !records ? <p role="status">Loading notes…</p>
        : !records.items.length ? <p>No notes yet, Boss.</p>
          : records.items.map((note) => <MemoryNote key={note.id + ":" + version} note={note} changed={refresh} />)}
    {records && records.total_pages > 1 && <div className="assistant-controls">
      <Button variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
      <Button variant="outline" disabled={page >= records.total_pages} onClick={() => setPage(page + 1)}>Next</Button>
    </div>}
  </section>
}
