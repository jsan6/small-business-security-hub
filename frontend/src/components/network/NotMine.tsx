import { useState } from 'react'
import { CheckCircle2, ShieldQuestionMark } from 'lucide-react'

import { changeDevice, NOT_MINE_STEPS, type NetworkAnswers, type NetworkDevice } from '../../services/network'
import { NETWORK_WORDS } from '../../data/networkWords'
import { routerSteps } from '../../data/routers'
import { useWorkspace } from '../../workspace'
import { RouterHelp, StepList } from './RouterCard'
import { card, day, focusSoon, heading, linkButton, primaryButton, secondaryButton, type Actions } from './ui'

/** "Not mine": what to do about one device, one step at a time. */
export default function NotMine({ device, answers, actions, onUndo }: {
  device: NetworkDevice
  answers: NetworkAnswers
  actions: Actions
  onUndo: () => void
}) {
  const personal = useWorkspace().profile === 'personal'
  const words = NETWORK_WORDS[personal ? 'personal' : 'business']
  const next = NOT_MINE_STEPS.find((step) => !device.steps.includes(step))
  const [open, setOpen] = useState<string | null>(null)
  const shown = open ?? next
  const brand = answers.router ?? undefined
  const steps = routerSteps(brand)
  const wifi = answers.extenders === 'yes' ? [...steps.wifi, 'Your extender needs the new password too: change it in its own app or settings page.'] : steps.wifi
  const visitors = personal ? 'guests' : 'visitors'
  const id = `not-mine-${device.id}`
  const which = device.name ? `“${device.name}”` : `the ${device.called.replace(/^(Unknown|Smart|Game|Streaming|Something)/, (word) => word.toLowerCase())} at ${device.addresses[0]}`

  const what: Record<string, { title: string; why: string; body: React.ReactNode }> = {
    block: {
      title: 'Block it in your router',
      why: 'That takes it off your network. Security Hub can’t do this for you: only you can sign in to your router.',
      body: (
        <>
          {device.hardware ? (
            <p className="mt-2 text-sm text-slate-200">
              Its hardware address is <code className="whitespace-nowrap rounded bg-slate-950 px-1.5 py-0.5 font-mono text-cyan-100">{device.hardware.toUpperCase()}</code>
            </p>
          ) : (
            <p className="mt-2 text-sm text-slate-200">
              It’s behind a Wi-Fi extender that hides its hardware address, so look for its name or its
              address {device.addresses[0]} in your router’s list.
            </p>
          )}
          <StepList steps={steps.block} />
          <RouterHelp brand={brand} />
        </>
      ),
    },
    wifi_password: {
      title: 'Change your Wi-Fi password',
      why: 'Because blocking alone can be undone by someone who has it: a device can come back with another address.',
      body: <><StepList steps={wifi} /><RouterHelp brand={brand} /></>,
    },
    reconnect: {
      title: 'Reconnect your own devices',
      why: `Everything drops off ${words.wifi} until it has the new password. That’s normal.`,
      body: (
        <StepList steps={[
          'Start with your phone and computers: choose your Wi-Fi’s name and type the new password.',
          'Then the TV, printer, speakers and cameras. Most are changed in their own settings or app.',
          answers.guest === 'yes' ? `Give ${visitors} your guest network. Then they never need this password.`
            : `Give ${visitors} a guest network, if your router has one. Then they never need this password.`,
        ]} />
      ),
    },
  }

  async function mark(step: string, done: boolean) {
    const page = await actions.change(() => changeDevice(device.id, { steps: { [step]: done } }), 'That couldn’t be saved. Try again.')
    if (page) {
      setOpen(null)
      focusSoon(id)
    }
  }

  return (
    <section aria-labelledby={id} className={`${card} border-amber-400/30`}>
      <div className="flex items-start gap-3">
        <ShieldQuestionMark size={22} className="mt-0.5 shrink-0 text-amber-300" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <h2 id={id} tabIndex={-1} className={`${heading} break-words`}>
            {next ? `Get ${which} off your network` : `Done with ${which}`}
          </h2>
          {next ? (
            <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-300">
              Take it one step at a time. Many unknown devices turn out to be a guest’s phone, or something you forgot
              you own. Not sure after all?{' '}
              <button type="button" onClick={onUndo} className={linkButton}>Put it back on the list</button>
            </p>
          ) : (
            <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-300">
              {device.here
                ? 'It was still there in the latest scan. Scan again to see whether it’s gone.'
                : `It’s gone from the latest scan. It was last seen on ${day(device.last_seen_at)}.`}
            </p>
          )}

          <ol className="mt-4 space-y-2">
            {NOT_MINE_STEPS.map((step, index) => {
              const done = device.steps.includes(step)
              return (
                <li key={step} className="rounded-lg border border-slate-800 p-3">
                  <button
                    type="button"
                    aria-expanded={shown === step}
                    onClick={() => setOpen(shown === step ? '' : step)}
                    className="flex w-full items-center gap-3 text-left text-sm font-medium text-white"
                  >
                    {done
                      ? <CheckCircle2 size={20} className="shrink-0 text-emerald-400" aria-label="Done" />
                      : <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-slate-500 text-xs">{index + 1}</span>}
                    {what[step].title}
                  </button>
                  {shown === step && (
                    <div className="mt-2 pl-8">
                      <p className="text-sm leading-6 text-slate-300">{what[step].why}</p>
                      {what[step].body}
                      <button type="button" onClick={() => void mark(step, !done)} className={`mt-3 ${done ? secondaryButton : primaryButton}`}>
                        {done ? 'Not done after all' : 'I’ve done this'}
                      </button>
                    </div>
                  )}
                </li>
              )
            })}
          </ol>
          <p className="mt-3 max-w-2xl text-sm leading-6 text-slate-400">
            Are other things strange too, like passwords that stopped working? Start with your email account: change its
            password and turn on two-step sign-in. It’s the key to the others.
          </p>
        </div>
      </div>
    </section>
  )
}
