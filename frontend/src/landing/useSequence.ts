import { useEffect, useRef, useState } from 'react'
import { useInView, useReducedMotion } from 'motion/react'

// Один показ при входе в кадр. Вне экрана отсчёт приостанавливается.
export function useSequence(delays: readonly number[]) {
  const ref = useRef<HTMLDivElement>(null)
  const inView = useInView(ref, { amount: 0.25 })
  const reduced = useReducedMotion()
  const [step, setStep] = useState(0)
  const elapsed = useRef(0)
  const finished = step >= delays.length || Boolean(reduced)

  useEffect(() => {
    if (!inView || finished) return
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
  }, [inView, finished, step, delays])

  return { ref, step: finished ? delays.length : step, finish: () => setStep(delays.length) }
}
