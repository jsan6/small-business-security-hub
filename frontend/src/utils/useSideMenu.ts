import { useEffect, useRef, useState } from 'react'

const WIDE = '(min-width: 1024px)' // Tailwind's lg, where the menu is always in view

/**
 * The menu that slides in on a phone. While it's away, keyboards and screen
 * readers skip it. Opening moves to it, and Escape closes it and goes back.
 */
export function useSideMenu() {
  const [open, setOpen] = useState(false)
  const [wide, setWide] = useState(() => window.matchMedia(WIDE).matches)
  const closeButton = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    const query = window.matchMedia(WIDE)
    const update = () => setWide(query.matches)
    query.addEventListener('change', update)
    return () => query.removeEventListener('change', update)
  }, [])

  useEffect(() => {
    if (!open) return
    const before = document.activeElement
    closeButton.current?.focus()
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && setOpen(false)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      if (before instanceof HTMLElement && before.isConnected) before.focus()
    }
  }, [open])

  return { open, setOpen, closeButton, away: !open && !wide }
}
