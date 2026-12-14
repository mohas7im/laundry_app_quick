import { useLayoutEffect, useRef } from "react"

export function useAssistantViewport(active: boolean) {
  const shell = useRef<HTMLDivElement>(null)

  useLayoutEffect(() => {
    const element = shell.current
    if (!active || !element) return
    const viewport = window.visualViewport
    let restingHeight = window.innerHeight
    let restingWidth = window.innerWidth

    function resize() {
      if (!element) return
      const top = element.getBoundingClientRect().top + window.scrollY - (parseFloat(getComputedStyle(element).top) || 0)
      const height = viewport?.scale === 1 ? viewport.height : window.innerHeight
      const composing = document.activeElement?.id === "assistant-question"
      if (!composing || restingWidth !== window.innerWidth) {
        restingHeight = window.innerHeight
        restingWidth = window.innerWidth
      }
      // iOS Safari reduces the visual viewport when the keyboard covers the layout viewport.
      const keyboard = composing && matchMedia("(pointer: coarse)").matches &&
        Math.max(restingHeight, window.innerHeight) - height > 100
      const visibleTop = keyboard ? viewport?.pageTop ?? 0 : 0
      const offset = keyboard ? Math.max(0, visibleTop - top) : 0
      element.style.setProperty("--assistant-viewport-height", `${height - Math.max(0, top - visibleTop)}px`)
      element.style.setProperty("--assistant-viewport-offset", `${offset}px`)
      element.toggleAttribute("data-assistant-keyboard", keyboard)
    }

    resize()
    const observer = new ResizeObserver(resize)
    observer.observe(document.body)
    viewport?.addEventListener("resize", resize)
    viewport?.addEventListener("scroll", resize)
    window.addEventListener("resize", resize)
    element.addEventListener("focusin", resize)
    element.addEventListener("focusout", resize)
    return () => {
      observer.disconnect()
      viewport?.removeEventListener("resize", resize)
      viewport?.removeEventListener("scroll", resize)
      window.removeEventListener("resize", resize)
      element.removeEventListener("focusin", resize)
      element.removeEventListener("focusout", resize)
      element.removeAttribute("data-assistant-keyboard")
    }
  }, [active])

  return shell
}
