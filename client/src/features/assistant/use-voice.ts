import { isAxiosError } from "axios"
import { useCallback, useEffect, useRef, useState } from "react"

import { getApiErrorMessage } from "@/lib/api/errors"
import { assistantApi, isChart, type Answer, type Chart, type Coverage, type FactProposal, type VoiceUsage } from "./api"

type VoiceState = "idle" | "connecting" | "listening" | "thinking" | "speaking"
type RealtimeEvent = {
  type: string
  response?: {
    id: string
    status: string
    output?: { type: string; call_id: string; name: string; arguments: string }[]
    usage?: VoiceUsage
  }
}

type Connection = {
  abort: AbortController
  peer: RTCPeerConnection
  stream?: MediaStream
  timer?: number
  lease?: string
  responses: number
  turnTools: number
}
const MAX_RESPONSES = 20

export function useVoice(
  setAudioStream: (stream: MediaStream | null) => void,
  playAudio: () => Promise<void>,
  onChart: (chart: Chart) => void,
  onFact: (proposal: FactProposal) => void,
  onDetails: (details: Answer) => void,
) {
  const active = useRef<Connection>(null)

  const [state, setState] = useState<VoiceState>("idle")
  const [error, setError] = useState("")
  const [coverage, setCoverage] = useState<Coverage>()
  const [needsAudio, setNeedsAudio] = useState(false)

  const stop = useCallback(() => {
    const call = active.current
    active.current = null
    if (call) {
      call.abort.abort()
      window.clearTimeout(call.timer)
      call.peer.close()
      call.stream?.getTracks().forEach((track) => track.stop())
    }
    setAudioStream(null)
    setState("idle")
    setNeedsAudio(false)
  }, [setAudioStream])

  useEffect(() => {
    window.addEventListener("pagehide", stop)
    return () => {
      window.removeEventListener("pagehide", stop)
      stop()
    }
  }, [stop])

  async function enableAudio() {
    try {
      await playAudio()
      setNeedsAudio(false)
    } catch {
      if (active.current) setNeedsAudio(true)
    }
  }

  async function completed(call: Connection, channel: RTCDataChannel, response: RealtimeEvent["response"]) {
    const lease = call.lease
    if (!response || !lease) return
    if (response.usage) {
      try {
        await assistantApi.usage(lease, response.id, response.usage)
      } catch (reason) {
        if (active.current === call) {
          stop()
          setError(getApiErrorMessage(reason, "Voice couldn't verify usage. Tap Talk to try again."))
        }
        return
      }
    }
    if (active.current !== call) return
    call.responses += 1
    if (call.responses > MAX_RESPONSES) {
      stop()
      setError("This voice session reached its response limit. Tap Talk to continue.")
      return
    }
    if (response.status === "failed" || response.status === "incomplete") {
      stop()
      setError("Voice couldn't finish that response. Try Talk again or use chat.")
      return
    }
    if (response.status !== "completed") return
    const tools = response.output?.filter((output) => output.type === "function_call") ?? []
    if (!tools.length) return
    setState("thinking")
    const outputs = await Promise.all(tools.map(async (tool) => {
      try {
        if (call.turnTools >= 5) return { error: "This reply reached its tool limit." }
        call.turnTools += 1
        const result = await assistantApi.tool(lease, tool.name, JSON.parse(tool.arguments), call.abort.signal)
        if (active.current !== call) return result
        if (isChart(result)) onChart(result)
        if (tool.name === "propose_business_fact") {
          const proposal = result as FactProposal
          onFact(proposal)
          return { key: proposal.key, label: proposal.label, value: proposal.value }
        }
        if (tool.name === "ask_claude_deep") onDetails(result as Answer)
        return result
      } catch (reason) {
        const message = getApiErrorMessage(reason, "That information is temporarily unavailable.")
        if (active.current === call && isAxiosError(reason) && [404, 429].includes(reason.response?.status ?? 0)) {
          stop()
          setError(message)
        }
        return { error: message }
      }
    }))
    if (active.current !== call || channel.readyState !== "open") return
    tools.forEach((tool, index) => channel.send(JSON.stringify({
      type: "conversation.item.create",
      item: { type: "function_call_output", call_id: tool.call_id, output: JSON.stringify(outputs[index]) },
    })))
    channel.send(JSON.stringify({
      type: "response.create",
      response: { tool_choice: call.turnTools >= 5 ? "none" : "auto" },
    }))
  }

  async function start() {
    if (active.current) return
    setError("")
    setCoverage(undefined)
    if (!navigator.mediaDevices?.getUserMedia || typeof RTCPeerConnection === "undefined") {
      setError("Voice needs microphone access in a supported browser over HTTPS.")
      return
    }

    let call: Connection | undefined
    try {
      const peer = new RTCPeerConnection()
      call = { abort: new AbortController(), peer, responses: 0, turnTools: 0 }
      const connection = call
      active.current = connection
      setState("connecting")
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true } })
      if (active.current !== connection) {
        stream.getTracks().forEach((track) => track.stop())
        return
      }
      connection.stream = stream
      stream.getAudioTracks().forEach((track) => peer.addTrack(track, stream))
      peer.ontrack = ({ streams, track }) => {
        if (active.current !== connection) return
        setAudioStream(streams[0] ?? new MediaStream([track]))
        void enableAudio()
      }
      peer.onconnectionstatechange = () => {
        if (active.current === connection && ["failed", "disconnected"].includes(peer.connectionState)) {
          stop()
          setError("Voice disconnected. Tap Talk to reconnect.")
        }
      }
      const channel = peer.createDataChannel("oai-events")
      channel.onopen = () => { if (active.current === connection) setState("listening") }
      channel.onclose = () => {
        if (active.current === connection) {
          stop()
          setError("Voice disconnected. Tap Talk to reconnect.")
        }
      }
      channel.onmessage = (message) => {
        if (active.current !== connection || typeof message.data !== "string") return
        const event = JSON.parse(message.data) as RealtimeEvent
        if (event.type === "response.done") {
          void completed(connection, channel, event.response).catch(() => {
            if (active.current === connection) {
              stop()
              setError("Voice disconnected. Tap Talk to reconnect.")
            }
          })
        }
        if (event.type === "input_audio_buffer.speech_started") connection.turnTools = 0
        if (event.type === "response.created") setState("thinking")
        if (event.type === "output_audio_buffer.started") setState("speaking")
        if (["output_audio_buffer.stopped", "output_audio_buffer.cleared", "input_audio_buffer.speech_started"].includes(event.type)) {
          setState("listening")
        }
      }
      const offer = await peer.createOffer()
      await peer.setLocalDescription(offer)
      if (!offer.sdp) throw new Error("Voice could not open a connection.")
      const session = await assistantApi.voice(offer.sdp, connection.abort.signal)
      if (active.current !== connection) return
      connection.lease = session.lease
      connection.timer = window.setTimeout(() => {
        stop()
        setError("This voice session ended. Tap Talk to continue.")
      }, session.duration_seconds * 1000)
      setCoverage(session)
      await peer.setRemoteDescription({ type: "answer", sdp: session.sdp })
    } catch (reason) {
      if (call && active.current !== call) return
      stop()
      setError(reason instanceof DOMException && reason.name === "NotAllowedError"
        ? "Allow microphone access in Safari or your browser settings, then tap Talk."
        : getApiErrorMessage(reason, "Voice is temporarily unavailable. You can still use chat."))
    }
  }

  return { state, error, coverage, needsAudio, enableAudio, start, stop }
}
