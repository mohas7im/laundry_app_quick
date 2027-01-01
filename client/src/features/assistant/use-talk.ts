import { useCallback, useEffect, useRef, useState } from "react"
import { isCancel } from "axios"

import { getApiErrorMessage } from "@/lib/api/errors"
import { assistantApi, AssistantError } from "./api"
import { allLines, isMalayalam, waitingFor } from "./waiting"

export type TalkState = "off" | "starting" | "listening" | "hearing" | "thinking" | "speaking"
/** Ask the assistant; `onText` gets the answer so far. Resolves with the whole spoken answer. */
export type Language = "en" | "ml"
const languageKey = "comfort-assistant-language"

function savedLanguage(): Language {
  try { return localStorage.getItem(languageKey) === "ml" ? "ml" : "en" } catch { return "en" }
}
type Ask = (question: string, signal: AbortSignal, onText: (text: string) => void) => Promise<string>

const RATE = 16_000
const QUIET_MS = 1_100      // this long without speech: he finished
const GO_ON_MS = 3_500      // his sentence stopped halfway: this long to finish it
const LONGEST_MS = 30_000
const SHORTEST_MS = 280
const AWAY_MS = 90_000      // nobody spoke: hang up, so the microphone is never left on
const WAIT_LINE_MS = 650    // no answer yet: say that we are looking

type Call = {
  abort: AbortController
  context: AudioContext
  stream: MediaStream
  input: ScriptProcessorNode
  output: AnalyserNode
  lines: Map<string, Promise<AudioBuffer>>
  turn?: AbortController
  source?: AudioBufferSourceNode
  frame: number
  turns: number
  talking: boolean
  /** The first half of a sentence he has not finished yet. */
  held: string
  goOn: number
}

function wav(chunks: Float32Array[], rate: number): Blob {
  const length = chunks.reduce((sum, chunk) => sum + chunk.length, 0)
  const all = new Float32Array(length)
  let at = 0
  for (const chunk of chunks) { all.set(chunk, at); at += chunk.length }
  const step = rate / RATE
  const count = Math.floor(length / step)
  const view = new DataView(new ArrayBuffer(44 + count * 2))
  const word = (offset: number, text: string) => [...text].forEach((letter, index) => view.setUint8(offset + index, letter.charCodeAt(0)))
  word(0, "RIFF"); view.setUint32(4, 36 + count * 2, true); word(8, "WAVEfmt ")
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true)
  view.setUint32(24, RATE, true); view.setUint32(28, RATE * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true)
  word(36, "data"); view.setUint32(40, count * 2, true)
  for (let i = 0; i < count; i++) {
    // The mean of the samples in each step, which also removes the tones above 8 kHz.
    const from = Math.floor(i * step), to = Math.max(from + 1, Math.floor((i + 1) * step))
    let sum = 0
    for (let j = from; j < to; j++) sum += all[j]
    view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, sum / (to - from))) * 32767, true)
  }
  return new Blob([view], { type: "audio/wav" })
}

/** "I want to add a new option in our": he is looking for the next word. */
function unfinished(text: string): boolean {
  if (isMalayalam(text)) return false  // Its speech recognition gives no full stops to go by.
  return !/[.?!]$/.test(text) || /\b(a|an|the|our|my|your|in|on|at|of|for|to|from|with|and|or|but|so|because|if|i|is|are|was|want|need|plan)[.,]*$/i.test(text)
}

/** Whole sentences in `text` from `start`; the unfinished end only when `all`. */
function sentences(text: string, start: number, all: boolean): { parts: string[]; end: number } {
  const parts: string[] = []
  let end = start
  for (const match of text.slice(start).matchAll(/[^.!?]*(?:[.!?](?!\s)[^.!?]*)*[.!?]+\s/g)) {
    parts.push(match[0].trim())
    end = start + match.index + match[0].length
  }
  if (all && text.slice(end).trim()) { parts.push(text.slice(end).trim()); end = text.length }
  return { parts: parts.filter(Boolean), end }
}

export function useTalk(ask: Ask) {
  const active = useRef<Call | null>(null)
  const askRef = useRef(ask)
  const face = useRef<HTMLDivElement>(null)
  const listening = useRef(false)
  const [language, setLanguage] = useState(savedLanguage)
  const speech = useRef(language)
  const [state, setState] = useState<TalkState>("off")
  const [heard, setHeard] = useState("")
  const [spoken, setSpoken] = useState("")
  const [error, setError] = useState("")

  useEffect(() => { askRef.current = ask })

  const stop = useCallback(() => {
    const call = active.current
    active.current = null
    listening.current = false
    setState("off")
    if (!call) return
    call.abort.abort()
    window.clearTimeout(call.goOn)
    call.turn?.abort()
    cancelAnimationFrame(call.frame)
    call.input.onaudioprocess = null
    call.stream.getTracks().forEach((track) => track.stop())
    void call.context.close()
  }, [])

  useEffect(() => {
    const hidden = () => { if (document.hidden) stop() }
    window.addEventListener("pagehide", stop)
    document.addEventListener("visibilitychange", hidden)
    return () => {
      window.removeEventListener("pagehide", stop)
      document.removeEventListener("visibilitychange", hidden)
      stop()
    }
  }, [stop])

  function listen(call: Call) {
    if (active.current !== call) return
    listening.current = true
    setState("listening")
  }

  function sound(call: Call, text: string, signal: AbortSignal): Promise<AudioBuffer> {
    const ready = call.lines.get(text)
    if (ready) return ready
    const made = assistantApi.say(text, signal).then((data) => call.context.decodeAudioData(data))
    made.catch(() => {})  // It is awaited in turn; a failure before that is not "unhandled".
    return made
  }

  /** The waiting lines, one after the other, so that the server keeps its strength for the answers. */
  async function prepare(call: Call) {
    const language = speech.current
    for (const line of allLines[language]) {
      if (call.abort.signal.aborted || speech.current !== language) return
      if (call.lines.has(line)) continue
      try {
        const buffer = await sound(call, line, call.abort.signal)
        call.lines.set(line, Promise.resolve(buffer))
      } catch { /* Without it he hears nothing for a moment; the answer still comes. */ }
    }
  }

  function play(call: Call, buffer: AudioBuffer, signal: AbortSignal): Promise<void> {
    return new Promise((resolve) => {
      if (signal.aborted) return resolve()
      const source = call.context.createBufferSource()
      source.buffer = buffer
      source.connect(call.output)
      const done = () => { call.source = undefined; signal.removeEventListener("abort", cut); resolve() }
      const cut = () => { source.onended = null; try { source.stop() } catch { /* it had not started */ } done() }
      source.onended = done
      signal.addEventListener("abort", cut)
      call.source = source
      setState("speaking")
      source.start()
    })
  }

  /** Without a recording: answer the half sentence that he did not finish. */
  async function answer(call: Call, recording?: Blob) {
    window.clearTimeout(call.goOn)
    const turn = new AbortController()
    call.turn = turn
    const { signal } = turn
    setState("hearing")
    setError("")
    let wait = 0
    try {
      let question = call.held
      call.held = ""
      if (recording) {
        const { text } = await assistantApi.hear(recording, speech.current, signal)
        if (signal.aborted) return
        if (/\p{L}[\p{L}\p{M}]/u.test(text)) {
          const first = !question
          question = `${question} ${text}`.trim()
          if (first && unfinished(text)) {
            call.held = question
            setHeard(question + " …")
            setSpoken("")
            listen(call)
            call.goOn = window.setTimeout(() => {
              if (active.current !== call || call.talking || !listening.current) return
              listening.current = false
              void answer(call)
            }, GO_ON_MS)
            return
          }
        }
        if (!question) return listen(call)
      }
      setHeard(question)
      setSpoken("")
      setState("thinking")

      // Sentences are made ahead while the one before is still playing.
      let queue = Promise.resolve()
      let begun = false, text = "", at = 0
      const say = (sentence: string) => {
        const audio = sound(call, sentence, signal)
        queue = queue.then(async () => {
          const buffer = await audio
          if (!signal.aborted) await play(call, buffer, signal)
          if (!signal.aborted) setState("thinking")
        })
        queue.catch(() => {})
      }
      wait = window.setTimeout(() => {
        if (begun || signal.aborted) return
        const { line } = waitingFor(question, call.turns)
        setSpoken(line)
        say(line)
      }, WAIT_LINE_MS)
      const write = (soFar: string, all: boolean) => {
        if (soFar.length < text.length) at = 0  // "Let me look" was replaced by the answer.
        text = soFar.replace(/\n\s*\W*(source|data)\b[^\n]*:[\s\S]*$/i, "")  // for the eyes, not the ears
        const { parts, end } = sentences(text, at, all)
        at = end
        if (parts.length) { begun = true; window.clearTimeout(wait) }
        parts.forEach(say)
        if (begun) setSpoken(text)
      }
      const whole = await askRef.current(question, signal, (soFar) => write(soFar, false))
      if (signal.aborted) return
      write(whole, true)
      await queue
      call.turns += 1
      if (!signal.aborted) listen(call)
    } catch (reason) {
      if (signal.aborted || isCancel(reason)) return
      const message = reason instanceof AssistantError ? reason.message
        : getApiErrorMessage(reason, "I didn't get that, Boss. Please say it again.")
      setError(message)
      listen(call)
    } finally {
      window.clearTimeout(wait)
    }
  }

  /** Tap on the face: stop talking, listen again. */
  function interrupt() {
    const call = active.current
    if (!call || listening.current) return
    call.turn?.abort()
    call.held = ""
    listen(call)
  }

  async function start() {
    if (active.current) return
    setError(""); setHeard(""); setSpoken("")
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("This browser can't use the microphone. Open the app in Safari or Chrome.")
      return
    }
    setState("starting")
    // Made inside the tap, or iPhone keeps the sound off.
    const context = new AudioContext()
    void context.resume()
    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
    } catch (reason) {
      void context.close()
      setState("off")
      setError(reason instanceof DOMException && reason.name === "NotAllowedError"
        ? "Please allow the microphone for this page, Boss, then tap the microphone again."
        : "I can't find a microphone, Boss.")
      return
    }
    const input = context.createScriptProcessor(2048, 1, 1)
    const output = context.createAnalyser()
    output.fftSize = 512
    output.connect(context.destination)
    context.createMediaStreamSource(stream).connect(input)
    input.connect(context.destination)  // It only runs when connected; it writes silence.
    const call: Call = { abort: new AbortController(), context, stream, input, output, lines: new Map(), frame: 0, turns: 0, talking: false, held: "", goOn: 0 }
    active.current = call
    void prepare(call)

    const block = 2048 / context.sampleRate * 1000
    let noise = .004, loud = 0, quiet = 0, length = 0, away = 0
    let kept: Float32Array[] = []
    const reset = () => { loud = quiet = length = 0; call.talking = false; kept = [] }
    input.onaudioprocess = ({ inputBuffer }) => {
      if (!listening.current) { if (kept.length) reset(); return }
      const samples = inputBuffer.getChannelData(0)
      let sum = 0
      for (const sample of samples) sum += sample * sample
      const level = Math.sqrt(sum / samples.length)
      face.current?.style.setProperty("--level", String(Math.min(1, level * 9)))
      const speech = level > Math.max(.011, noise * 3)
      if (!speech && !call.talking) noise = noise * .95 + level * .05
      kept.push(samples.slice())
      if (!call.talking) {
        loud = speech ? loud + block : 0
        away += block
        if (kept.length > 400 / block) kept.shift()  // what he said just before we noticed
        if (loud > 110) { call.talking = true; length = loud; away = 0 }
        if (away > AWAY_MS) stop()
        return
      }
      length += block
      quiet = speech ? 0 : quiet + block
      if (quiet < QUIET_MS && length < LONGEST_MS) return
      if (length - quiet < SHORTEST_MS) return reset()
      const recording = wav(kept, context.sampleRate)
      reset()
      listening.current = false
      void answer(call, recording)
    }
    const levels = new Uint8Array(output.fftSize)
    const move = () => {
      call.frame = requestAnimationFrame(move)
      if (!call.source) return
      output.getByteTimeDomainData(levels)
      let peak = 0
      for (const level of levels) peak = Math.max(peak, Math.abs(level - 128))
      face.current?.style.setProperty("--level", String(Math.min(1, peak / 70)))
    }
    move()
    listen(call)
  }

  function speak(next: Language) {
    speech.current = next
    setLanguage(next)
    try { localStorage.setItem(languageKey, next) } catch { /* For this visit only. */ }
    const call = active.current
    if (!call) return
    void prepare(call)
    setHeard(""); setSpoken(""); setError("")
    if (!listening.current) interrupt()
  }

  return { language, speak, state, heard, spoken, error, face, start, stop, interrupt }
}
