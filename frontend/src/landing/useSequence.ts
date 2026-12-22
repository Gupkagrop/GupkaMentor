import { useEffect, useRef, useState } from 'react'
import { useInView, useReducedMotion } from 'motion/react'

// Один показ при входе в кадр. Вне экрана отсчёт приостанавливается.
export function useSequence(delays: readonly number[]) {
  const ref = useRef<HTMLDivElement>(null)
  const inView = useInView(ref, { amount: 0.25 })
  const reduced = useReducedMotion()
  const [step, setStep] = useState(0)
  const [visible, setVisible] = useState(true)
  useEffect(() => {
    const sync = () => setVisible(!document.hidden)
    sync()
    document.addEventListener('visibilitychange', sync)
    return () => document.removeEventListener('visibilitychange', sync)
  }, [])
  const elapsed = useRef(0)
  const finished = step >= delays.length || Boolean(reduced)

  const running = inView && visible && !finished

  useEffect(() => {
    if (!running) return
    const start = performance.now()
    let fired = false
    const timer = window.setTimeout(() => {
      fired = true
      elapsed.current = 0
      setStep(step + 1)
    }, Math.max(0, delays[step] - elapsed.current))
    return () => {
      window.clearTimeout(timer)
      if (!fired) {
        elapsed.current += performance.now() - start
      }
    }
  }, [running, step, delays])

  return { ref, running, step: finished ? delays.length : step, finish: () => setStep(delays.length) }
}
