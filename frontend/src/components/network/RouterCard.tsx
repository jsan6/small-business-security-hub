import { useId, useState } from 'react'
import { ExternalLink, Router as RouterIcon } from 'lucide-react'

import type { NetworkAnswers, NetworkDevice, YesNo } from '../../services/network'
import { ROUTERS, guessRouter, hasOwnSteps, routerSteps } from '../../data/routers'
import { card, heading, linkButton, primaryButton, secondaryButton, selectClass } from './ui'

export function StepList({ steps }: { steps: string[] }) {
  return (
    <ol className="mt-2 list-decimal space-y-1.5 pl-5 text-sm leading-6 text-slate-200 marker:text-slate-400">
      {steps.map((step) => <li key={step}>{step}</li>)}
    </ol>
  )
}

/** The maker's own help, and an honest word about our steps. */
export function RouterHelp({ brand }: { brand: string | undefined }) {
  const help = ROUTERS[brand ?? '']?.help
  return (
    <p className="mt-2 text-xs text-slate-400">
      {hasOwnSteps(brand) ? 'Names in the menus can differ a little by model.' : 'These steps fit most routers. Names in the menus differ by brand.'}
      {help && (
        <>
          {' '}
          <a href={help.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-cyan-300 underline">
            {help.label} <ExternalLink size={12} aria-hidden="true" /><span className="sr-only">(opens a new tab)</span>
          </a>
        </>
      )}
    </p>
  )
}

/** `answer`: which answer says it's done (backend/app/network_score.py). */
const TASKS = [
  { key: 'admin', answer: 'admin_password', title: 'Change its admin password', ask: 'Have you changed it?', why: 'Whoever knows it can change everything on your network. The factory one is often printed in the manual, for anyone to read.' },
  { key: 'update', answer: 'updates', title: 'Update it', ask: 'Is it up to date, and does it update by itself?', why: 'Your router faces the internet all day. Updates close holes that people know about.' },
  { key: 'security', answer: 'wifi_security', title: 'Check your Wi-Fi’s security', ask: 'Is it WPA2 or WPA3?', why: 'It keeps people nearby from listening in or joining. Older kinds (WEP and the first WPA) have known holes.' },
  { key: 'guest', answer: 'guest', title: 'Turn on a guest network', ask: 'Do you have one?', why: 'Visitors and smart devices stay away from your computers and phones.' },
  { key: 'upnp', answer: 'upnp', title: 'Turn off UPnP', ask: 'Is it off?', why: 'It lets any device on your network open a way in from the internet, without asking you. Some games and video calls use it. If something stops working, you can turn it on again and answer “Not yet”.' },
  { key: 'wps', answer: 'wps', title: 'Turn off WPS, or at least its PIN', ask: 'Is it off, or at least its PIN?', why: 'WPS connects a device with a button or an 8-digit PIN instead of the password. Someone nearby can guess the PIN. The button is much less of a problem.' },
  { key: 'sharing', answer: 'file_sharing', title: 'Turn off file sharing you don’t use', ask: 'Is it off?', why: 'Many routers can share a USB drive with everyone on the network, and some with the internet too. Nothing plugged into the router’s USB port, or no USB port? Then nothing is shared, and the answer is yes. Using it on purpose? Make sure it asks for a password, isn’t open to the internet, and answer yes.' },
  { key: 'list', answer: null, title: 'See its own list of devices', ask: '', why: 'It also knows devices that were asleep during our scan. Compare the two.' },
] as const

const SAYS: Record<YesNo, string> = { yes: 'Done', no: 'Not yet', unknown: 'Not sure' }
const CHOICES: [YesNo, string][] = [['yes', 'Yes'], ['no', 'Not yet'], ['unknown', 'I don’t know']]

/** One thing to do in the router, and whether it's done. */
function Task({ task, steps, brand, said, busy, onSay }: {
  task: (typeof TASKS)[number]
  steps: string[]
  brand: string | undefined
  said: YesNo | null | undefined
  busy: boolean
  onSay: (value: YesNo) => void
}) {
  return (
    <details id={`router-${task.answer ?? task.key}`} className="group p-3">
      <summary className="cursor-pointer text-sm font-medium text-white">
        {task.title}
        {said && <span className={`ml-2 text-xs font-normal ${said === 'yes' ? 'text-emerald-300' : 'text-slate-400'}`}>{SAYS[said]}</span>}
      </summary>
      <p className="mt-2 text-sm leading-6 text-slate-300">{task.why}</p>
      <StepList steps={steps} />
      <RouterHelp brand={brand} />
      {task.answer && (
        <div role="group" aria-label={`${task.title}: ${task.ask}`} className="mt-3 flex flex-wrap items-center gap-2">
          <p className="mr-1 text-sm text-slate-200">{task.ask}</p>
          {CHOICES.map(([value, label]) => (
            <button
              key={value}
              type="button"
              aria-pressed={said === value}
              disabled={busy}
              onClick={() => onSay(value)}
              className={said === value ? `${secondaryButton} border-cyan-400 bg-cyan-500/10` : secondaryButton}
            >
              {label}
            </button>
          ))}
        </div>
      )}
    </details>
  )
}

function BrandQuestion({ guess, onSave, busy }: { guess: string | null; onSave: (brand: string) => void; busy: boolean }) {
  const [choosing, setChoosing] = useState(guess === null)
  const [brand, setBrand] = useState('')
  const id = useId()
  return (
    <div className="mt-3">
      {guess && !choosing ? (
        <>
          <p className="text-sm text-slate-200">Looks like your router is a {ROUTERS[guess].name}. Is that right?</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" disabled={busy} onClick={() => onSave(guess)} className={primaryButton}>Yes</button>
            <button type="button" disabled={busy} onClick={() => setChoosing(true)} className={secondaryButton}>No, it’s something else</button>
            <button type="button" disabled={busy} onClick={() => onSave('unknown')} className={secondaryButton}>I don’t know</button>
          </div>
        </>
      ) : (
        <>
          <label htmlFor={id} className="block text-sm text-slate-200">
            What brand is your router? It’s usually on the front or on the sticker underneath.
          </label>
          <div className="mt-2 flex flex-wrap gap-2">
            <select id={id} value={brand} onChange={(event) => setBrand(event.target.value)} className={selectClass}>
              <option value="">Choose a brand</option>
              {Object.entries(ROUTERS).map(([key, item]) => <option key={key} value={key}>{item.name}</option>)}
            </select>
            <button type="button" disabled={busy || !brand} onClick={() => onSave(brand)} className={primaryButton}>Save</button>
          </div>
        </>
      )}
    </div>
  )
}

/** "Your router" comes first: it protects everything behind it. */
export default function RouterCard({ router, answers, asking, onBrand, onSay, busy }: {
  router: NetworkDevice
  answers: NetworkAnswers
  /** The questions above are open, and the first one is about the brand: not asked here as well. */
  asking: boolean
  onBrand: (brand: string) => void
  /** Something about the router is done, or not. */
  onSay: (answers: NetworkAnswers) => void
  busy: boolean
}) {
  const [changing, setChanging] = useState(false)
  const brand = answers.router ?? undefined
  const guess = guessRouter([router.maker, router.model, ...router.announced_names])
  // Someone who said "I don't know" is only asked again if we have a guess.
  const ask = !asking && (changing || (!brand && (guess !== null || !answers.asked)))
  const steps = routerSteps(brand)
  const asked = TASKS.filter((task) => task.answer)
  const done = asked.filter((task) => task.answer && answers[task.answer] === 'yes').length
  const known = brand && ROUTERS[brand]?.looksLike ? ROUTERS[brand].name : null
  return (
    <section aria-labelledby="network-router" className={card}>
      <div className="flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-cyan-500/10 text-cyan-300">
          <RouterIcon size={20} aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <h2 id="network-router" tabIndex={-1} className={heading}>Your router{known && `: ${known}`}</h2>
          <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-300">
            Everything here connects to the internet through it, so it’s the best place to start.
          </p>
          {ask && (
            <BrandQuestion
              guess={changing ? null : guess}
              busy={busy}
              onSave={(chosen) => {
                setChanging(false)
                onBrand(chosen)
              }}
            />
          )}
          {/* Said again after each answer, as something changed. */}
          <p role="status" className="mt-3 text-sm font-medium text-slate-200">{done} of {asked.length} done</p>
          <div className="mt-2 divide-y divide-slate-800 rounded-lg border border-slate-800">
            {TASKS.map((task) => (
              <Task
                key={task.key}
                task={task}
                steps={steps[task.key]}
                brand={brand}
                said={task.answer && answers[task.answer]}
                busy={busy}
                onSay={(value) => task.answer && onSay({ [task.answer]: value })}
              />
            ))}
          </div>
          {!ask && !asking && (
            <button type="button" onClick={() => setChanging(true)} className={`mt-3 ${linkButton}`}>{brand ? 'Another router?' : 'I know the brand now'}</button>
          )}
        </div>
      </div>
    </section>
  )
}
