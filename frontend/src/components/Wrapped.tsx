import { useEffect, useId, useMemo, useRef, useState, type PointerEvent, type ReactNode } from 'react'
import { ChevronLeft, ChevronRight, Download, Printer, X } from 'lucide-react'

import {
  getAllAssets,
  getAssessments,
  getRemediationActions,
  getRisks,
  getWrapped,
  type ScorePart,
  type Wrapped as WrappedData,
} from '../services/api'
import { todayISO } from '../utils/dates'
import { fortressFromParts, plural } from '../utils/fortress'
import { buildReport, type NextAction } from '../utils/report'
import { SCORE_BAND_LABELS, scoreBand, type ScoreBand } from '../utils/score'
import { downloadBlob, svgToPng } from '../utils/svgImage'
import { useWorkspace, type Say } from '../workspace'
import { FortressScene } from './Fortress'
import LoadError from './LoadError'
import { useLoading } from '../utils/useLoading'

// Each card is one SVG, 1080 × 1350 (a portrait shape that shares well). It
// carries its own font and colours, so it saves as an image exactly as shown.
const CARD_W = 1080
const CARD_H = 1350
const LEFT = 80
const TEXT_WIDTH = CARD_W - LEFT * 2
const FONT = "Inter, ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"
const WHITE = '#f8fafc'
const MUTED = '#cbd5e1'
const ACCENT = '#67e8f9'
const SWIPE_PX = 50

const BACKGROUNDS: Record<ScoreBand | 'none', [string, string]> = {
  weak: ['#261c40', '#0b0f1a'],
  fair: ['#1e293b', '#0b1220'],
  good: ['#0c2f52', '#06101f'],
  strong: ['#3b1a68', '#8a2f12'],
  none: ['#1e293b', '#0b1220'],
}

const PART_NAMES: Record<ScorePart, string> = {
  controls: 'your checklist',
  devices: 'your devices',
  network: 'your network',
  accounts: 'your online accounts',
  risks: 'closing open risks',
  actions: 'following through on actions',
}

// -----------------------------------------
// Months
// -----------------------------------------

function currentMonth() {
  return todayISO().slice(0, 7)
}

function shiftMonth(month: string, by: number) {
  const [year, number] = month.split('-').map(Number)
  const date = new Date(year, number - 1 + by, 1)
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`
}

function monthName(month: string, withYear = false) {
  const [year, number] = month.split('-').map(Number)
  return new Date(year, number - 1, 1).toLocaleDateString('en-US', withYear ? { month: 'long', year: 'numeric' } : { month: 'long' })
}

/** End with a full stop, unless it already ends a sentence. */
function sentence(text: string) {
  return /[.!?…]$/.test(text.trim()) ? text.trim() : `${text.trim()}.`
}

function shortDate(iso: string) {
  const [year, month, day] = iso.split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}

/** Months to choose from, newest first: from the first with any history to this one. */
function monthChoices(first: string | null, shown: string) {
  const last = currentMonth()
  const earliest = [first ?? last, shown].sort()[0]
  const months: string[] = []
  for (let month = last; month >= earliest; month = shiftMonth(month, -1)) months.push(month)
  return months
}

// -----------------------------------------
// Drawing text
// -----------------------------------------

let measurer: CanvasRenderingContext2D | null | undefined

/** How wide text will be in the card's font (estimated if the browser can't measure). */
function textWidth(text: string, size: number, weight: number) {
  if (measurer === undefined) measurer = document.createElement('canvas').getContext('2d')
  if (!measurer) return text.length * size * 0.55
  measurer.font = `${weight} ${size}px ${FONT}`
  return measurer.measureText(text).width
}

/** Break text into lines that fit the width. */
function wrap(text: string, size: number, width: number, maxLines = 4, weight = 400): string[] {
  const lines: string[] = []
  let line = ''
  for (const word of text.split(/\s+/)) {
    const next = line ? `${line} ${word}` : word
    if (!line || textWidth(next, size, weight) <= width) {
      line = next
    } else {
      lines.push(line)
      line = word
    }
  }
  if (line) lines.push(line)
  if (lines.length > maxLines) {
    const kept = lines.slice(0, maxLines)
    kept[maxLines - 1] = `${kept[maxLines - 1].replace(/[\s.,;:]*$/, '')}…`
    return kept
  }
  return lines
}

function Lines({
  x = LEFT,
  y,
  text,
  size,
  width = TEXT_WIDTH,
  weight = 400,
  fill = WHITE,
  anchor = 'start',
  maxLines,
}: {
  x?: number
  y: number
  text: string
  size: number
  width?: number
  weight?: number
  fill?: string
  anchor?: 'start' | 'middle' | 'end'
  maxLines?: number
}) {
  return (
    <text x={x} y={y} fontSize={size} fontWeight={weight} fill={fill} textAnchor={anchor}>
      {wrap(text, size, width, maxLines, weight).map((line, i) => (
        <tspan key={i} x={x} dy={i === 0 ? 0 : size * 1.22}>
          {line}
        </tspan>
      ))}
    </text>
  )
}

// -----------------------------------------
// Cards
// -----------------------------------------

interface Card {
  id: string
  /** Short name for the dots and announcements. */
  name: string
  /** Everything the card says, for screen readers. */
  alt: string
  body: ReactNode
}

interface CardContext {
  data: WrappedData
  quest: NextAction | null | undefined
  say: Say
}

function buildCards({ data, quest, say }: CardContext): Card[] {
  const cards: Card[] = []
  const month = monthName(data.month)
  const endDay = shortDate(data.through)
  const { score_start: start, score_end: end } = data
  const band = end === null ? null : scoreBand(end)

  // 1. The headline
  {
    const title = data.complete ? `Your ${month} in security` : `Your ${month} so far`
    const change = start !== null && end !== null ? end - start : null
    const changeText =
      change === null ? '' : change > 0 ? `Up ${plural(change, 'point')}` : change < 0 ? `Down ${plural(-change, 'point')}` : 'Held steady'
    const calm = data.quiet && end !== null ? `A calm month. Your fortress held at ${end}.` : ''
    const joined = [
      data.devices_joined_on && `Devices joined your score on ${shortDate(data.devices_joined_on)}, so its parts were rescaled then.`,
      data.network_joined_on && `Your network joined your score on ${shortDate(data.network_joined_on)}, so its parts were rescaled then.`,
      data.accounts_joined_on && `Online accounts joined your score on ${shortDate(data.accounts_joined_on)}, so its parts were rescaled then.`,
    ].filter(Boolean).join(' ')
    let alt = `${title}. `
    if (start !== null && end !== null) alt += `Score ${start} at the start, ${end} at the end: ${changeText}, ${SCORE_BAND_LABELS[band!]}. `
    else if (end !== null) alt += `Your first score: ${end}, ${SCORE_BAND_LABELS[band!]}. `
    else alt += 'No score yet. ' + say('Assess your first control', 'Answer your first checklist question') + ' to start your fortress. '
    alt += `${calm} ${joined}`.trim()

    cards.push({
      id: 'headline',
      name: 'Your month',
      alt: alt.trim(),
      body: (
        <>
          <Lines y={330} text={title} size={88} weight={800} maxLines={2} />
          {start !== null && end !== null && (
            <>
              <text x={LEFT} y={760} fontSize={200} fontWeight={800} fill={MUTED}>{start}</text>
              <text x={CARD_W / 2} y={720} fontSize={110} fill={ACCENT} textAnchor="middle">→</text>
              <text x={CARD_W - LEFT} y={760} fontSize={200} fontWeight={800} fill={WHITE} textAnchor="end">{end}</text>
              <text x={LEFT} y={830} fontSize={36} fill={MUTED}>{shortDate(`${data.month}-01`)}</text>
              <text x={CARD_W - LEFT} y={830} fontSize={36} fill={MUTED} textAnchor="end">{endDay}</text>
              <text x={LEFT} y={950} fontSize={52} fontWeight={700} fill={ACCENT}>
                {changeText} · {SCORE_BAND_LABELS[band!]}
              </text>
            </>
          )}
          {start === null && end !== null && (
            <>
              <text x={LEFT} y={620} fontSize={48} fill={MUTED}>Your first score</text>
              <text x={LEFT} y={860} fontSize={260} fontWeight={800} fill={WHITE}>{end}</text>
              <text x={LEFT} y={950} fontSize={52} fontWeight={700} fill={ACCENT}>{SCORE_BAND_LABELS[band!]}</text>
            </>
          )}
          {end === null && (
            <Lines y={700} text={say('No score yet. Assess your first control to start your fortress.', 'No score yet. Answer your first checklist question to start your fortress.')} size={56} fill={MUTED} />
          )}
          {calm && <Lines y={1060} text={calm} size={44} />}
          {joined && <Lines y={1080} text={joined} size={34} fill={MUTED} maxLines={3} />}
        </>
      ),
    })
  }

  // 2. What you fixed
  const fixed = [
    { count: data.actions_completed, word: 'action', many: 'actions', verb: 'completed' },
    { count: data.risks_mitigated, word: 'risk', many: 'risks', verb: 'mitigated' },
    { count: data.controls_in_place, word: say('control', 'checklist item'), many: say('controls', 'checklist items'), verb: 'put in place' },
  ]
  if (fixed.some((item) => item.count > 0)) {
    cards.push({
      id: 'fixed',
      name: 'What you fixed',
      alt: `What you fixed: ${fixed.map((item) => `${plural(item.count, item.word, item.many)} ${item.verb}`).join(', ')}.`,
      body: (
        <>
          <Lines y={330} text="What you fixed" size={80} weight={800} />
          {fixed.map((item, i) => (
            <g key={item.word}>
              <text x={LEFT} y={600 + i * 230} fontSize={180} fontWeight={800} fill={item.count > 0 ? ACCENT : '#64748b'}>
                {item.count}
              </text>
              <text x={420} y={555 + i * 230} fontSize={52} fontWeight={700} fill={WHITE}>
                {item.count === 1 ? item.word : item.many}
              </text>
              <text x={420} y={615 + i * 230} fontSize={40} fill={MUTED}>{item.verb}</text>
            </g>
          ))}
        </>
      ),
    })
  }

  // 3. The biggest win
  const win = data.biggest_win
  if (win?.kind === 'score_rise') {
    const because = `Mostly from ${PART_NAMES[win.part]}.`
    cards.push({
      id: 'win',
      name: 'Biggest win',
      alt: `Your biggest win: up ${plural(win.rise, 'point')} on ${shortDate(win.on)}. ${because}`,
      body: (
        <>
          <Lines y={330} text="Your biggest win" size={80} weight={800} />
          <text x={LEFT} y={680} fontSize={260} fontWeight={800} fill={ACCENT}>+{win.rise}</text>
          <text x={LEFT} y={790} fontSize={52} fill={WHITE}>{win.rise === 1 ? 'point' : 'points'} on {shortDate(win.on)}</text>
          <Lines y={900} text={because} size={44} fill={MUTED} />
        </>
      ),
    })
  } else if (win?.kind === 'risk_mitigated') {
    cards.push({
      id: 'win',
      name: 'Biggest win',
      alt: `Your biggest win: you mitigated "${win.title}", a ${win.level} risk.`,
      body: (
        <>
          <Lines y={330} text="Your biggest win" size={80} weight={800} />
          <text x={LEFT} y={560} fontSize={48} fill={MUTED}>You mitigated</text>
          <Lines y={680} text={win.title} size={72} weight={800} fill={ACCENT} maxLines={3} />
          <text x={LEFT} y={680 + wrap(win.title, 72, TEXT_WIDTH, 3, 800).length * 88 + 40} fontSize={48} fill={WHITE}>
            a {win.level} risk
          </text>
        </>
      ),
    })
  }

  // 4. Steady habits (left out of a quiet month that had nothing to show here)
  if (data.scored_days > 0 && !(data.quiet && data.clear_days === 0)) {
    const { clear_days: clear, scored_days: scored, devices } = data
    const radius = 200
    const circumference = 2 * Math.PI * radius
    const share = clear / scored
    const deviceLine =
      devices.tracked > 0
        ? `${devices.steady} of ${plural(devices.tracked, 'device')} reported every day.` +
          (devices.not_enough_history > 0 ? ` ${devices.not_enough_history} more: not enough history kept to tell.` : '')
        : devices.not_enough_history > 0
          ? `Not enough device history kept to tell which reported every day.`
          : ''
    cards.push({
      id: 'habits',
      name: 'Steady habits',
      alt: `Steady habits: ${clear} of ${plural(scored, 'day')} with nothing overdue. ${deviceLine}`.trim(),
      body: (
        <>
          <Lines y={330} text="Steady habits" size={80} weight={800} />
          <circle cx={CARD_W / 2} cy={660} r={radius} fill="none" stroke="#ffffff" strokeOpacity={0.12} strokeWidth={36} />
          {clear > 0 && (
            <circle
              cx={CARD_W / 2}
              cy={660}
              r={radius}
              fill="none"
              stroke={ACCENT}
              strokeWidth={36}
              strokeLinecap="round"
              strokeDasharray={`${share * circumference} ${circumference}`}
              transform={`rotate(-90 ${CARD_W / 2} 660)`}
            />
          )}
          <text x={CARD_W / 2} y={690} fontSize={150} fontWeight={800} fill={WHITE} textAnchor="middle">{clear}</text>
          <text x={CARD_W / 2} y={750} fontSize={40} fill={MUTED} textAnchor="middle">of {plural(scored, 'day')}</text>
          <text x={CARD_W / 2} y={960} fontSize={52} fontWeight={700} fill={WHITE} textAnchor="middle">with nothing overdue</text>
          {deviceLine && <Lines x={CARD_W / 2} y={1060} text={deviceLine} size={38} fill={MUTED} anchor="middle" maxLines={3} />}
        </>
      ),
    })
  }

  // 5. Top closers (business workspaces only; never a bottom ranking)
  if (data.profile === 'business' && data.top_closers.length > 0) {
    const lines = data.top_closers.map((person) => `${person.name} closed ${plural(person.closed, 'task')}`)
    cards.push({
      id: 'team',
      name: 'Top closers',
      alt: `Top closers: ${lines.join('; ')}. Thank you for following through.`,
      body: (
        <>
          <Lines y={330} text="Top closers" size={80} weight={800} />
          <text x={LEFT} y={420} fontSize={40} fill={MUTED}>Who marked the most tasks done</text>
          {data.top_closers.map((person, i) => (
            <g key={person.name}>
              <circle cx={LEFT + 60} cy={600 + i * 190} r={60} fill={ACCENT} fillOpacity={0.16} />
              <text x={LEFT + 60} y={622 + i * 190} fontSize={60} fontWeight={800} fill={ACCENT} textAnchor="middle">{i + 1}</text>
              <text x={LEFT + 160} y={595 + i * 190} fontSize={58} fontWeight={700} fill={WHITE}>
                {wrap(person.name, 58, TEXT_WIDTH - 160, 1, 700)[0]}
              </text>
              <text x={LEFT + 160} y={650 + i * 190} fontSize={40} fill={MUTED}>closed {plural(person.closed, 'task')}</text>
            </g>
          ))}
          <text x={LEFT} y={1150} fontSize={44} fill={WHITE}>Thank you for following through.</text>
        </>
      ),
    })
  }

  // 6. The fortress at the end of the month
  if (data.end_parts) {
    const fortress = fortressFromParts(data.end_parts, say)
    const caption = `Drawn from your score's parts that day: ${fortress.score} out of 100, ${fortress.bandLabel}.`
    cards.push({
      id: 'fortress',
      name: 'Your fortress',
      alt: `Your fortress on ${endDay}. ${fortress.summary} ${caption}`,
      body: (
        <>
          <Lines y={330} text={`Your fortress on ${endDay}`} size={80} weight={800} maxLines={2} />
          <rect x={38} y={478} width={1004} height={554} rx={18} fill="#000" fillOpacity={0.25} />
          <FortressScene
            fortress={fortress}
            interactive={false}
            title={`Your fortress on ${endDay}`}
            frame={{ x: 40, y: 480, width: 1000, height: 550 }}
          />
          <Lines y={1100} text={caption} size={36} fill={MUTED} maxLines={2} />
        </>
      ),
    })
  }

  // 7. Next month's quest (undefined: not loaded, or it couldn't be)
  if (quest !== undefined) {
    const title = quest?.title ?? 'Keep your fortress standing'
    const reason = quest ? `Why it's next: ${sentence(quest.reason)}` : "Look over one checklist answer you haven't reviewed in a while."
    const next = monthName(shiftMonth(data.month, 1))
    const reasonY = 600 + wrap(title, 64, TEXT_WIDTH, 4, 800).length * 78 + 50
    cards.push({
      id: 'quest',
      name: 'Your quest',
      alt: `Your quest for ${next}: ${sentence(title)} ${reason} Do it, and watch your fortress grow.`,
      body: (
        <>
          <Lines y={330} text={`Your quest for ${next}`} size={80} weight={800} maxLines={2} />
          <Lines y={600} text={title} size={64} weight={800} fill={ACCENT} maxLines={4} />
          <Lines y={reasonY} text={reason} size={40} fill={MUTED} maxLines={3} />
          <text x={LEFT} y={1150} fontSize={44} fill={WHITE}>Do it, and watch your fortress grow.</text>
        </>
      ),
    })
  }

  return cards
}

function CardFrame({ card, data, workspace }: { card: Card; data: WrappedData; workspace: string | null }) {
  const id = useId().replace(/:/g, '')
  const band = data.score_end === null ? 'none' : scoreBand(data.score_end)
  const [top, bottom] = BACKGROUNDS[band]
  const byline = [monthName(data.month, true), workspace].filter(Boolean).join(' · ')
  return (
    <svg viewBox={`0 0 ${CARD_W} ${CARD_H}`} role="img" aria-label={card.alt} fontFamily={FONT} className="block h-auto w-full rounded-2xl">
      <defs>
        <linearGradient id={`${id}-bg`} x1="0" y1="0" x2="0.4" y2="1">
          <stop offset="0%" stopColor={top} />
          <stop offset="100%" stopColor={bottom} />
        </linearGradient>
      </defs>
      <rect width={CARD_W} height={CARD_H} fill={`url(#${id}-bg)`} />
      <g fill="#ffffff" opacity={0.5}>
        {[[880, 110, 3], [960, 200, 2], [820, 230, 2], [1000, 80, 2.5], [740, 140, 1.8]].map(([x, y, r]) => (
          <circle key={`${x}-${y}`} cx={x} cy={y} r={r} />
        ))}
      </g>
      <text x={LEFT} y={130} fontSize={30} fontWeight={700} letterSpacing={6} fill={ACCENT}>SECURITY WRAPPED</text>
      <text x={LEFT} y={182} fontSize={34} fill={MUTED}>{wrap(byline, 34, TEXT_WIDTH, 1)[0]}</text>
      {card.body}
      <line x1={LEFT} x2={CARD_W - LEFT} y1={1225} y2={1225} stroke="#ffffff" strokeOpacity={0.15} strokeWidth={2} />
      <text x={LEFT} y={1282} fontSize={26} fill={MUTED}>Drawn from what's recorded in Security Hub. Not a guarantee.</text>
    </svg>
  )
}

// -----------------------------------------
// The dialog
// -----------------------------------------

export default function Wrapped({ onClose, initialMonth }: { onClose: () => void; initialMonth?: string }) {
  const { name, profile, say } = useWorkspace()
  const dialogRef = useRef<HTMLDialogElement>(null)
  const cardRef = useRef<HTMLDivElement>(null)
  const swipeFrom = useRef<number | null>(null)
  const headingId = useId()
  const monthId = useId()

  // Last month by default; the current one instead if there's nothing earlier.
  const [month, setMonth] = useState(initialMonth ?? shiftMonth(currentMonth(), -1))
  const [chosen, setChosen] = useState(Boolean(initialMonth))
  const [data, setData] = useState<WrappedData | null>(null)
  // Kept while another month loads, so the list of months stays.
  const [firstMonth, setFirstMonth] = useState<string | null>(null)
  const loading = useLoading('Unable to load your month.')
  const { attempt, loaded, failed, reload } = loading
  const [status, setStatus] = useState('')
  const [index, setIndex] = useState(0)
  const [quest, setQuest] = useState<NextAction | null | undefined>(undefined)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    const dialog = dialogRef.current
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    if (dialog && !dialog.open) dialog.showModal()
    return () => opener?.focus()
  }, [])

  useEffect(() => {
    let ignore = false
    getWrapped(month)
      .then((result) => {
        if (ignore) return
        if (!chosen && result.first_month && result.month < result.first_month) {
          // Nothing before this month: show the month so far instead.
          setChosen(true)
          setMonth(currentMonth())
          return
        }
        setData(result)
        setFirstMonth(result.first_month)
        setIndex(0)
        loaded()
      })
      .catch((err) => {
        if (ignore) return
        // Not the month asked for, so don't leave the last one's cards up.
        setData(null)
        failed(err)
      })
    return () => {
      ignore = true
    }
  }, [month, chosen, attempt, loaded, failed])

  // Next month's quest: the top item from "What to do next" on the Overview.
  useEffect(() => {
    let ignore = false
    Promise.all([getAllAssets(), getAssessments(), getRisks(), getRemediationActions()])
      .then(([assets, assessments, risks, actions]) => {
        if (!ignore) setQuest(buildReport({ assets, assessments, risks, actions, today: todayISO(), profile }).nextActions[0] ?? null)
      })
      .catch(() => {
        // Leave the card out: "nothing to do" would be a guess.
        if (!ignore) setQuest(undefined)
      })
    return () => {
      ignore = true
    }
  }, [profile, attempt])

  const cards = useMemo(() => (data ? buildCards({ data, quest, say }) : []), [data, quest, say])
  const card = cards[Math.min(index, cards.length - 1)]
  const last = cards.length - 1

  function go(to: number) {
    setStatus('')
    setIndex(Math.max(0, Math.min(last, to)))
  }

  function pickMonth(value: string) {
    setChosen(true)
    setData(null)
    reload()
    setStatus('')
    setMonth(value)
  }

  // Arrow keys move between cards (not while choosing a month).
  useEffect(() => {
    function handleKey(event: globalThis.KeyboardEvent) {
      if (event.target instanceof HTMLSelectElement || event.altKey || event.metaKey || event.ctrlKey) return
      if (event.key === 'ArrowRight') {
        event.preventDefault()
        setStatus('')
        setIndex((current) => Math.min(last, current + 1))
      } else if (event.key === 'ArrowLeft') {
        event.preventDefault()
        setStatus('')
        setIndex((current) => Math.max(0, current - 1))
      }
    }
    document.addEventListener('keydown', handleKey)
    return () => document.removeEventListener('keydown', handleKey)
  }, [last])

  function handlePointerUp(event: PointerEvent<HTMLDivElement>) {
    if (swipeFrom.current === null) return
    const moved = event.clientX - swipeFrom.current
    swipeFrom.current = null
    if (moved <= -SWIPE_PX) go(index + 1)
    else if (moved >= SWIPE_PX) go(index - 1)
  }

  async function saveImage() {
    const svg = cardRef.current?.querySelector('svg')
    if (!svg || !data || !card) return
    setSaving(true)
    setStatus('')
    try {
      const image = await svgToPng(svg, CARD_W, CARD_H)
      downloadBlob(image, `security-wrapped-${data.month}-${index + 1}-${card.id}.png`)
      setStatus('Image saved to your downloads.')
    } catch {
      setStatus("Couldn't make the image in this browser. Try Print or save as PDF instead.")
    } finally {
      setSaving(false)
    }
  }

  function print() {
    document.body.classList.add('wrapped-printing')
    const done = () => {
      document.body.classList.remove('wrapped-printing')
      window.removeEventListener('afterprint', done)
    }
    window.addEventListener('afterprint', done)
    window.print()
  }

  const months = monthChoices(firstMonth, month)
  const button =
    'inline-flex items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-2 text-sm font-medium text-slate-100 hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-40 aria-disabled:cursor-not-allowed aria-disabled:opacity-40'

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={headingId}
      onClose={onClose}
      className="fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none overflow-y-auto bg-slate-950 p-0 text-slate-100 backdrop:bg-black/80"
    >
      <div className="mx-auto flex min-h-full max-w-3xl flex-col gap-4 p-4 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 id={headingId} className="text-lg font-semibold text-white">Security Wrapped</h2>
            <p className="text-sm text-slate-400">A look back at one month, from what's recorded.</p>
          </div>
          <div className="flex min-w-0 max-w-full items-center gap-2">
            <label htmlFor={monthId} className="text-sm text-slate-300">Month</label>
            <select
              id={monthId}
              value={month}
              onChange={(event) => pickMonth(event.target.value)}
              className="min-w-0 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100"
            >
              {months.map((value) => (
                <option key={value} value={value}>
                  {monthName(value, true)}{value === currentMonth() ? ' (so far)' : ''}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => dialogRef.current?.close()}
              aria-label="Close Security Wrapped"
              className="shrink-0 rounded-lg border border-slate-700 p-2 text-slate-300 hover:bg-slate-800 hover:text-white"
            >
              <X size={18} aria-hidden="true" />
            </button>
          </div>
        </div>

        <LoadError loading={loading} showsOlderData={false} />

        {!data ? (
          !loading.error && (
          <p role="status" className="py-16 text-center text-sm text-slate-400">Loading your month…</p>
          )
        ) : (
          card && (
            <>
              <div
                ref={cardRef}
                className="wrapped-print flex justify-center"
                style={{ touchAction: 'pan-y' }}
                onPointerDown={(event) => {
                  swipeFrom.current = event.clientX
                }}
                onPointerUp={handlePointerUp}
                onPointerCancel={() => {
                  swipeFrom.current = null
                }}
              >
                <div
                  key={`${data.month}-${card.id}`}
                  className="wrapped-card-in w-full"
                  style={{ maxWidth: 'max(18rem, calc((100dvh - 15rem) * 0.8))' }}
                >
                  <CardFrame card={card} data={data} workspace={name} />
                </div>
              </div>
              <p aria-live="polite" className="sr-only">
                Card {index + 1} of {cards.length}: {card.name}
              </p>

              <nav aria-label="Cards" className="flex items-center justify-between gap-3">
                <button type="button" onClick={() => go(index - 1)} aria-disabled={index === 0} className={button}>
                  <ChevronLeft size={16} aria-hidden="true" /> Back
                </button>
                <ol className="flex flex-wrap justify-center">
                  {cards.map((item, i) => (
                    <li key={item.id}>
                      <button
                        type="button"
                        onClick={() => go(i)}
                        aria-label={`Card ${i + 1} of ${cards.length}: ${item.name}`}
                        aria-current={i === index ? 'step' : undefined}
                        className="grid h-7 w-7 place-items-center rounded-full"
                      >
                        <span
                          aria-hidden="true"
                          className={`h-2.5 rounded-full transition-all ${i === index ? 'w-5 bg-cyan-300' : 'w-2.5 bg-slate-600'}`}
                        />
                      </button>
                    </li>
                  ))}
                </ol>
                <button type="button" onClick={() => go(index + 1)} aria-disabled={index === last} className={button}>
                  Next <ChevronRight size={16} aria-hidden="true" />
                </button>
              </nav>

              <div className="flex flex-wrap justify-center gap-2">
                <button type="button" onClick={saveImage} disabled={saving} className={button}>
                  <Download size={16} aria-hidden="true" /> {saving ? 'Saving…' : 'Save this card as an image'}
                </button>
                <button type="button" onClick={print} className={button}>
                  <Printer size={16} aria-hidden="true" /> Print or save as PDF
                </button>
              </div>
              <p role="status" className="min-h-5 text-center text-sm text-slate-300">{status}</p>
            </>
          )
        )}
      </div>
    </dialog>
  )
}
