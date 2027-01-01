import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { apiErrorMessage } from '../services/api'
import {
  agreeToScan, answerDevices, changeDevice, finished, saveNetwork, scanNow, turnOffScanning,
  type Answer, type NetworkDevice, type NetworkFix, type NetworkPage,
} from '../services/network'
import { kindOf } from '../data/deviceKinds'
import { NETWORK_WORDS } from '../data/networkWords'
import { matching } from '../utils/findDevices'
import { saveHunt, savedHunt, startHunt, stillGoing, type Hunt } from '../utils/whichDevice'
import { useWorkspace } from '../workspace'
import { FormError } from './auth/fields'
import LoadError from './LoadError'
import { Cameras, Group, ToLookAt } from './network/DeviceGroups'
import Changes from './network/Changes'
import Expected from './network/Expected'
import Find from './network/Find'
import NetworkMap from './network/NetworkMap'
import NotMine from './network/NotMine'
import Passport from './network/Passport'
import Questions from './network/Questions'
import RouterCard from './network/RouterCard'
import ScanStatus from './network/ScanStatus'
import ScoreCard from './network/ScoreCard'
import Start from './network/Start'
import WhichDevice from './network/WhichDevice'
import Yours from './network/Yours'
import SetupGuide from './SetupGuide'
import { guideForKind } from '../data/setupGuides'
import { useNetwork } from './network/useNetwork'
import { card, focusSoon, isCamera, linkButton, secondaryButton, type Actions, type AddAsset } from './network/ui'

/** The first scan, as it happens. */
function LiveList({ devices }: { devices: NetworkDevice[] }) {
  return (
    <section aria-label="Found so far">
      <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {devices.map((device) => {
          const { Icon } = kindOf(device.kind)
          return (
            <li key={device.id} className="flex items-center gap-3 rounded-xl border border-slate-800 bg-[#0d1524] p-4">
              <Icon size={20} className="shrink-0 text-cyan-300" aria-hidden="true" />
              <span className={`min-w-0 break-words text-sm ${device.kind === 'unknown' && !device.name ? 'text-slate-400' : 'text-slate-200'}`}>
                {device.kind === 'unknown' && !device.name ? 'Asking what it is…' : device.called}
              </span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function Missing({ onEdit }: { onEdit: () => void }) {
  return (
    <details className={`${card} text-sm text-slate-300`}>
      <summary className="cursor-pointer font-medium text-cyan-300 hover:underline">Something missing, or listed twice?</summary>
      <ul className="mt-3 max-w-2xl list-disc space-y-2 pl-5 leading-6">
        <li><strong className="text-white">Asleep or off.</strong> A device that’s asleep often doesn’t answer. Wake it up and scan again.</li>
        <li><strong className="text-white">On another Wi-Fi.</strong> A guest network is separate, so its devices aren’t here.</li>
        <li><strong className="text-white">Listed twice.</strong> Phones change their address now and then, and look new. Open Details and choose “Same device as…”.</li>
        <li><strong className="text-white">No connection of its own.</strong> Bluetooth headphones and many sensors talk to a hub, not to your Wi-Fi.</li>
      </ul>
      <p className="mt-3 max-w-2xl leading-6">Your router’s own list is the best second opinion. A scan can’t promise to find everything.</p>
      <button type="button" onClick={onEdit} className={`mt-3 ${linkButton}`}>Change what you told us about your network</button>
    </details>
  )
}

function TurnOff({ onOff }: { onOff: () => Promise<void> }) {
  const { named } = useWorkspace()
  const [sure, setSure] = useState(false)
  const [busy, setBusy] = useState(false)
  return (
    <section aria-label="Turn off scanning" className="border-t border-slate-800 pt-5 text-sm text-slate-400">
      {sure ? (
        <>
          <p className="max-w-2xl text-slate-200">
            {named('This deletes everything the scans found and all your answers here, and tells your Mac to stop. What you added to Asset Inventory stays.')}
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setBusy(true)
                void onOff().finally(() => setBusy(false))
              }}
              className={secondaryButton}
            >
              {busy ? 'Turning off…' : 'Turn off and delete'}
            </button>
            <button type="button" onClick={() => setSure(false)} className={linkButton}>Keep it on</button>
          </div>
        </>
      ) : (
        <button type="button" onClick={() => setSure(true)} className="hover:text-slate-200 hover:underline">Turn off network scanning</button>
      )}
    </section>
  )
}

interface Notice {
  text: string
  undo?: () => void
  add?: NetworkDevice
}

const SAID: Record<Answer, string> = { mine: 'yours', not_mine: 'not yours', not_sure: 'not sure' }

/** What's on your network, and what to do about it (owners only). */
export default function Network({ onAddAsset }: { onAddAsset: AddAsset }) {
  const { profile, named } = useWorkspace()
  const words = NETWORK_WORDS[profile]
  const { page, receivedAt, loading, load, change: save } = useNetwork()
  const [notice, setNotice] = useState<Notice | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const agreedHere = useRef(false)
  // The device whose steps are open.
  const [protecting, setProtecting] = useState<number | null>(null)
  // The new device whose setup steps are open.
  const [settingUp, setSettingUp] = useState<number | null>(null)
  // The device whose own page is open.
  const [passport, setPassport] = useState<number | null>(null)
  // What was typed to find a device.
  const [typed, setTyped] = useState('')
  // Going through the questions again.
  const [editing, setEditing] = useState(false)
  // "Which device is this?": how far that is.
  const [hunt, setHunt] = useState<Hunt | null>(savedHunt)
  useEffect(() => saveHunt(hunt), [hunt])

  const change = useCallback(async (work: () => Promise<NetworkPage>, failed: string) => {
    setError('')
    try {
      return await save(work)
    } catch (problem) {
      setError(apiErrorMessage(problem, failed))
      return null
    }
  }, [save])

  const actions: Actions = useMemo(() => ({
    change,
    say: (text, more) => setNotice({ text, ...more }),
    protect: setProtecting,
    setUp: (device) => setSettingUp(device.id),
    passport: (id) => {
      setNotice(null)
      setPassport(id)
      window.scrollTo(0, 0)
      focusSoon('passport-heading')
    },
    addAsset: (device) => onAddAsset(device.add_as, async (assetId) => {
      const saved = await change(() => changeDevice(device.id, { asset_id: assetId }), 'It was added, but not linked to this device.')
      if (saved) setNotice({ text: `${device.called} is in Asset Inventory, and linked.` })
    }),
  }), [change, onAddAsset])

  const answer = useCallback(async (devices: NetworkDevice[], given: Answer | null) => {
    const ids = devices.map((device) => device.id)
    // The next question, in the order on the screen: that's where the keyboard goes.
    const asked = [...document.querySelectorAll('[aria-labelledby="network-cameras"] h3, [aria-labelledby="network-questions"] h3')].map((item) => item.id)
    const after = asked.findIndex((id) => id === `device-${ids.at(-1)}`)
    const next = [...asked.slice(after + 1), ...asked.slice(0, after + 1).reverse()].find((id) => !ids.some((done) => id === `device-${done}`))
    const saved = await change(() => answerDevices(ids, given), 'Your answer couldn’t be saved. Try again.')
    if (!saved) return
    const [first] = devices
    if (given === 'not_mine') {
      setNotice(null)
      focusSoon(`not-mine-${first.id}`)
      return
    }
    setNotice({
      text: devices.length > 1 ? `${devices.length} devices marked as yours.`
        : given ? `${first.called}: ${SAID[given]}.` : `${first.called} is back on the list.`,
      undo: given ? async () => {
        // Back to what each one was: not answered, or "not sure".
        const saves = [...new Set(devices.map((device) => device.answer))].map((before) => change(
          () => answerDevices(devices.filter((device) => device.answer === before).map((device) => device.id), before),
          'That couldn’t be undone. Try again.',
        ))
        if ((await Promise.all(saves)).every(Boolean)) setNotice({ text: 'Undone.' })
      } : undefined,
      add: given === 'mine' && devices.length === 1 ? saved.devices.find((device) => device.id === first.id && !device.maybe) : undefined,
    })
    if (given) focusSoon(next, 'network-heading')
    else focusSoon(`device-${first.id}`)
  }, [change])

  async function doing(work: () => Promise<NetworkPage>, failed: string) {
    setBusy(true)
    setNotice(null)
    const saved = await change(work, failed)
    setBusy(false)
    return saved
  }

  function edit() {
    setEditing(true)
    focusSoon('network-question')
  }

  /** Open one of the router's steps, and take the keyboard there. */
  function showTask(key: string) {
    const task = document.getElementById(`router-${key}`)
    if (!(task instanceof HTMLDetailsElement)) return
    task.open = true
    task.querySelector('summary')?.focus()
  }

  /** Go to one device's row, wherever on the page it is. */
  function show(device: NetworkDevice) {
    // What isn't here now is in a closed list: finding it by name opens that.
    setTyped(device.here ? '' : device.called)
    focusSoon(`device-${device.id}`, `not-mine-${device.id}`, 'network-heading')
  }

  function fix({ key, device }: NetworkFix) {
    setTyped('')  // the device may not be among the found ones
    if (key === 'looked') focusSoon('network-cameras', 'network-questions')
    else if (key === 'not_mine') focusSoon(`not-mine-${device?.id}`)
    else if (key === 'checklists' && device) {
      setProtecting(device.id)
      focusSoon(`protect-${device.id}`)
    } else if (key === 'known') focusSoon(`weakness-${device?.id}`, 'network-yours')
    else if (key === 'ports') focusSoon(`doors-note-${device?.id}`, 'network-yours')
    else showTask(key)
  }

  // The first scan just finished: say so where a keyboard or screen reader is.
  const firstDone = Boolean(page?.last_done)
  useEffect(() => {
    // Not someone who's still answering the questions.
    if (firstDone && agreedHere.current && !document.getElementById('network-question')?.closest('section')?.contains(document.activeElement)) {
      document.getElementById('network-heading')?.focus()
    }
    if (firstDone) agreedHere.current = false
  }, [firstDone])

  const devices = page?.devices ?? []
  const router = devices.find((device) => device.is_router)
  const questions = Boolean(page?.agreed_at && (!page.answers.asked || editing))
  const found = matching(devices, typed, page?.people ?? [])
  const toDo = found.filter((device) => device.answer === 'not_mine' && !finished(device))
  const waiting = found.filter((device) => device.ask)
  const rest = found.filter((device) => !device.ask && !toDo.includes(device))
  const cameras = waiting.filter(isCamera)
  const others = waiting.filter((device) => !isCamera(device))
  const mine = rest.filter((device) => device.answer === 'mine')
  const shared = { people: page?.people ?? [], actions, onAnswer: answer }

  const hunting = hunt && page && stillGoing(hunt, page, receivedAt) ? hunt : null
  const guide = () => {
    if (!page) return
    setNotice(null)
    setHunt(startHunt(page, Date.now()))
    focusSoon('which-heading')
  }

  const bought = devices.find((device) => device.id === settingUp)
  const shown = devices.find((device) => device.id === passport)
  if (shown) {
    const back = () => {
      setPassport(null)
      show(shown)
    }
    return <Passport device={shown} devices={devices} people={page?.people ?? []} onBack={back} onShow={back} />
  }

  return (
    <div className="space-y-6 wrap-anywhere">
      <section>
        <h1 id="network-heading" tabIndex={-1} className="text-2xl font-bold text-white focus:outline-none">Network</h1>
        <p className="mt-2 text-sm text-slate-400">{words.intro}</p>
      </section>

      <LoadError loading={loading} />
      <FormError message={error} />
      {!page && !loading.error && <p role="status" className="py-16 text-center text-sm text-slate-400">Loading your network…</p>}

      {page && !page.agreed_at && (
        <Start
          macs={page.macs}
          windows={page.windows_computers}
          busy={busy}
          onAddByHand={() => onAddAsset()}
          onAgree={(deviceId) => {
            agreedHere.current = true
            void doing(() => agreeToScan(deviceId), 'The scan couldn’t be started. Try again.').then(() => focusSoon('network-question', 'network-heading'))
          }}
        />
      )}

      {page?.agreed_at && (
        <>
          <ScanStatus
            page={page}
            receivedAt={receivedAt}
            busy={busy}
            onScan={(home) => void doing(() => scanNow(home), 'The scan couldn’t be started. Try again.')}
            onChooseMac={(deviceId) => void doing(() => saveNetwork({ device_id: deviceId }), 'That Mac couldn’t be chosen. Try again.')}
          />
          {hunting && (
            <WhichDevice
              hunt={hunting}
              page={page}
              receivedAt={receivedAt}
              busy={busy}
              onScan={() => void doing(() => scanNow(), 'The scan couldn’t be started. Try again.').then((saved) => {
                if (saved?.scan) setHunt({ ...hunting, scan: saved.scan.id })
              })}
              onStage={(among) => setHunt({ ...hunting, stage: 'on', among, scan: null })}
              onAgain={guide}
              onName={(device, name) => void doing(async () => {
                const named = await changeDevice(device.id, { name })
                return device.answer === 'mine' ? named : answerDevices([device.id], 'mine')
              }, 'The name couldn’t be saved. Try again.').then((saved) => {
                if (!saved) return
                setHunt(null)
                setNotice({ text: `Saved as ${name}. ${hunting.stage === 'off' ? 'You can turn it on again.' : ''}`.trim() })
                focusSoon('network-questions', 'network-heading')
              })}
              onStop={() => {
                setHunt(null)
                focusSoon('network-questions', 'network-heading')
              }}
            />
          )}
          {questions && (
            <Questions
              answers={page.answers}
              busy={busy}
              onDone={(answers) => void doing(() => saveNetwork({ answers }), 'Your answers couldn’t be saved. Try again.').then((saved) => {
                if (!saved) return
                setEditing(false)
                focusSoon('network-expected', 'network-heading')
              })}
            />
          )}
          {!page.last_done ? devices.length > 0 && <LiveList devices={devices} /> : (
            <>
              {page.changes && <Changes changes={page.changes} devices={devices} onShow={show} />}
              {!questions && page.score && <ScoreCard score={page.score} onFix={fix} onAnswer={showTask} />}
              {!questions && <Expected page={page} onEdit={edit} />}
              {router && (
                <RouterCard
                  router={router}
                  answers={page.answers}
                  asking={questions}
                  busy={busy}
                  onBrand={(chosen) => void doing(() => saveNetwork({ answers: { router: chosen } }), 'That couldn’t be saved. Try again.')
                    .then(() => focusSoon('network-router'))}
                  onSay={(said) => void change(() => saveNetwork({ answers: said }), 'Your answer couldn’t be saved. Try again.')}
                />
              )}
              <Find typed={typed} onType={setTyped} found={found.length} of={devices.length} />
              {toDo.map((device) => (
                <NotMine key={device.id} device={device} answers={page.answers} actions={actions} onUndo={() => void answer([device], null)} />
              ))}
              {cameras.length > 0 && <Cameras waiting={cameras} devices={devices} {...shared} />}
              {others.length > 0 && <ToLookAt waiting={others} devices={devices} {...shared} others={cameras.length > 0} onGuide={hunting ? undefined : guide} />}
              <Yours here={mine.filter((device) => device.here)} away={mine.filter((device) => !device.here)} protecting={protecting} all={devices} searching={Boolean(typed.trim())} {...shared} />
              <Group
                id="network-not-sure"
                title="Not sure yet"
                note="We’ll ask again in a week. To find out sooner: turn something off, scan again, and see what’s gone."
                onGuide={hunting || others.length ? undefined : guide}
                devices={rest.filter((device) => device.answer === 'not_sure')}
                all={devices} {...shared}
              />
              <Group id="network-not-yours" title="Not yours" devices={rest.filter((device) => device.answer === 'not_mine')} all={devices} {...shared} />
              <NetworkMap devices={devices} people={page.people} onShow={show} />
              <Missing onEdit={edit} />
            </>
          )}
          <TurnOff
            onOff={async () => {
              setError('')
              try {
                await turnOffScanning()
                await load()
                setNotice({ text: 'Scanning is off, and what it found is deleted.' })
                focusSoon('network-heading')
              } catch (problem) {
                setError(apiErrorMessage(problem, 'It couldn’t be turned off. Try again.'))
              }
            }}
          />
        </>
      )}

      {bought && (
        <SetupGuide
          key={bought.id}
          guide={guideForKind(bought.kind)}
          name={bought.called}
          done={bought.steps}
          onTick={bought.checklist.length ? (key, done) => {
            if (bought.checklist.includes(key)) void change(() => changeDevice(bought.id, { steps: { [key]: done } }), 'That step couldn’t be saved. Try again.')
          } : undefined}
          onClose={() => {
            setSettingUp(null)
            focusSoon(`device-${bought.id}`)
          }}
        />
      )}

      {/* Always there, so a screen reader hears each new text. */}
      <div className={notice ? 'sticky bottom-3 z-20 mx-auto flex max-w-xl flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border border-slate-600 bg-slate-900 px-4 py-3 shadow-xl' : 'sr-only'}>
        <p role="status" className="min-w-0 flex-1 basis-48 text-sm text-slate-100">{notice && named(notice.text)}</p>
        {notice?.add && (
          <button type="button" onClick={() => actions.addAsset(notice.add!)} className={linkButton}>Add to my devices</button>
        )}
        {notice?.undo && <button type="button" onClick={notice.undo} className={linkButton}>Undo</button>}
        {notice && (
          <button type="button" onClick={() => setNotice(null)} className="text-sm text-slate-400 hover:text-white">Close</button>
        )}
      </div>
    </div>
  )
}
