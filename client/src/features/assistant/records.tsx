import { useEffect, useState, type FormEvent } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { getApiErrorMessage, getApiFieldErrors } from "@/lib/api/errors"
import type { Page } from "@/lib/api/http"
import { assistantApi, type Fact, type FactProposal, type Idea } from "./api"

function useRecords<T>(load: (page: number) => Promise<Page<T>>) {
  const [number, setNumber] = useState(1)
  const [data, setData] = useState<Page<T>>()
  const [error, setError] = useState("")
  const [reload, setReload] = useState(0)
  useEffect(() => {
    let cancelled = false
    load(number).then((page) => {
      if (!cancelled) setData(page)
    }).catch((reason) => {
      if (!cancelled) setError(getApiErrorMessage(reason, "Couldn't load these records."))
    })
    return () => { cancelled = true }
  }, [load, number, reload])

  function refresh(page = number) {
    setData(undefined)
    setError("")
    setNumber(page)
    setReload((revision) => revision + 1)
  }
  return { data, error, refresh }
}

function useEditor() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [fields, setFields] = useState<Record<string, string>>({})
  async function save(action: () => Promise<void>) {
    setBusy(true)
    setError("")
    setFields({})
    try {
      await action()
    } catch (reason) {
      setError(getApiErrorMessage(reason, "Couldn't save your changes."))
      setFields(getApiFieldErrors(reason))
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, fields, save }
}

function Pages({ data, refresh }: { data: Page<unknown>; refresh: (page: number) => void }) {
  if (data.total_pages <= 1) return null
  return <div className="assistant-controls">
    <Button variant="outline" disabled={data.page_number <= 1} onClick={() => refresh(data.page_number - 1)}>Previous</Button>
    <span>Page {data.page_number} of {data.total_pages}</span>
    <Button variant="outline" disabled={data.page_number >= data.total_pages} onClick={() => refresh(data.page_number + 1)}>Next</Button>
  </div>
}

const factFields = [
  { name: "key", label: "Fact", length: 100 },
  { name: "value", label: "Value", length: 500 },
  { name: "source", label: "Source", length: 200 },
  { name: "effective_date", label: "Effective date", length: undefined },
] as const

export function FactConfirmation({ fact, onDismiss }: { fact: FactProposal; onDismiss: () => void }) {
  const editor = useEditor()
  const [saved, setSaved] = useState(false)
  return <section className="card assistant-voice" aria-label="Confirm business fact">
    <h2>{fact.label}</h2>
    <p>{fact.value}</p>
    {editor.error && <p role="alert">{editor.error}</p>}
    {saved ? <p role="status">Saved in Facts, Boss.</p> : <div className="assistant-controls">
      <Button disabled={editor.busy} onClick={() => void editor.save(async () => {
        await assistantApi.confirmFact(fact.confirmation)
        setSaved(true)
      })}>{editor.busy ? "Saving…" : "Confirm"}</Button>
      <Button variant="outline" disabled={editor.busy} onClick={onDismiss}>Dismiss</Button>
    </div>}
  </section>
}

export function Facts() {
  const { data, error, refresh } = useRecords(assistantApi.facts)
  const [selected, setSelected] = useState<Fact>()
  const [formKey, setFormKey] = useState(0)
  const editor = useEditor()

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    void editor.save(async () => {
      await assistantApi.saveFact({
        key: String(form.get("key")), value: String(form.get("value")), source: String(form.get("source")),
        effective_date: String(form.get("effective_date")),
      }, selected?.id)
      setSelected(undefined)
      setFormKey((key) => key + 1)
      refresh()
    })
  }

  return <section className="card assistant-records" aria-label="Business facts">
    <h2>Business facts</h2>
    <form key={formKey} className="assistant-form" onSubmit={submit}>
      <h3>{selected ? "Edit fact" : "Add a fact"}</h3>
      {factFields.map(({ name, label, length }) => <label key={name}>{label}
        <Input name={name} type={name === "effective_date" ? "date" : "text"} maxLength={length}
          defaultValue={selected?.[name]} required disabled={editor.busy} />
        {editor.fields[name] && <span role="alert">{editor.fields[name]}</span>}
      </label>)}
      {editor.error && <p role="alert">{editor.error}</p>}
      <div className="assistant-controls">
        <Button type="submit" disabled={editor.busy}>{editor.busy ? "Saving…" : "Save fact"}</Button>
        {selected && <Button type="button" variant="outline" disabled={editor.busy}
          onClick={() => { setSelected(undefined); setFormKey((key) => key + 1) }}>Cancel</Button>}
      </div>
    </form>
    {error && <p role="alert">{error} <Button variant="outline" onClick={() => refresh()}>Retry</Button></p>}
    {!data && !error && <p role="status">Loading facts…</p>}
    {data?.items.length === 0 && <p>You can start here, Boss, or tell me a little about the business in Talk &amp; chat.</p>}
    {data?.items.map((fact) => <article className="assistant-record" key={fact.id}>
      <h3>{fact.key}</h3><p>{fact.value}</p><small>{fact.source} · Effective {fact.effective_date}</small>
      <Button variant="outline" disabled={editor.busy}
        onClick={() => { setSelected(fact); setFormKey((key) => key + 1) }}>Edit {fact.key}</Button>
      {fact.history.length > 0 && <details><summary>History ({fact.history.length})</summary>
        <ul>{fact.history.map((entry, index) => <li key={index}>
          {entry.key} · {entry.value} · {entry.source} · Effective {entry.effective_date}
        </li>)}</ul>
      </details>}
    </article>)}
    {data && <Pages data={data} refresh={refresh} />}
  </section>
}

const ideaFields = [
  { name: "problem", label: "Problem", length: 2000 },
  { name: "proposal", label: "Proposal", length: 3000 },
  { name: "acceptance_criteria", label: "Acceptance criteria", length: 2000 },
] as const

export function Ideas({ proposed }: { proposed: string }) {
  const { data, error, refresh } = useRecords(assistantApi.ideas)
  const editor = useEditor()
  const [confirm, setConfirm] = useState<number>()
  const [notice, setNotice] = useState("")

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const target = event.currentTarget
    const form = new FormData(target)
    void editor.save(async () => {
      await assistantApi.saveIdea({
        title: String(form.get("title")), problem: String(form.get("problem")), proposal: String(form.get("proposal")),
        acceptance_criteria: String(form.get("acceptance_criteria")),
      })
      target.reset()
      if (target.elements.namedItem("proposal") instanceof HTMLTextAreaElement) {
        (target.elements.namedItem("proposal") as HTMLTextAreaElement).value = ""
      }
      setNotice("Draft saved.")
      refresh(1)
    })
  }

  return <section className="card assistant-records" aria-label="Ideas">
    <h2>Ideas</h2>
    <form className="assistant-form" onSubmit={submit}>
      <h3>Draft an idea</h3>
      <label>Title<Input name="title" maxLength={160} required disabled={editor.busy} />
        {editor.fields.title && <span role="alert">{editor.fields.title}</span>}
      </label>
      {ideaFields.map(({ name, label, length }) => <label key={name}>{label}
        <Textarea name={name} maxLength={length} required disabled={editor.busy}
          defaultValue={name === "proposal" ? proposed : undefined} />
        {editor.fields[name] && <span role="alert">{editor.fields[name]}</span>}
      </label>)}
      <Button type="submit" disabled={editor.busy}>{editor.busy ? "Working…" : "Save draft"}</Button>
    </form>
    {editor.error && <p role="alert">{editor.error}</p>}
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert">{error} <Button variant="outline" onClick={() => refresh()}>Retry</Button></p>}
    {!data && !error && <p role="status">Loading ideas…</p>}
    {data?.items.length === 0 && <p>No ideas saved yet.</p>}
    {data?.items.map((idea: Idea) => <article className="assistant-record" key={idea.id}>
      <h3>{idea.title}</h3><small>{idea.status === "shared" ? "Shared with Salman" : "Draft"}</small>
      <dl>{ideaFields.map(({ name, label }) => <div key={name}>
        <dt>{label}</dt><dd>{idea[name]}</dd>
      </div>)}</dl>
      {idea.status === "draft" && (confirm === idea.id
        ? <div className="assistant-controls">
          <Button disabled={editor.busy} onClick={() => void editor.save(async () => {
            await assistantApi.share(idea.id)
            setConfirm(undefined)
            setNotice("Idea shared with Salman.")
            refresh()
          })}>Send email</Button>
          <Button variant="outline" disabled={editor.busy} onClick={() => setConfirm(undefined)}>Cancel</Button>
        </div>
        : <Button variant="outline" disabled={editor.busy} onClick={() => setConfirm(idea.id)}>Share with Salman</Button>)}
    </article>)}
    {data && <Pages data={data} refresh={refresh} />}
  </section>
}
