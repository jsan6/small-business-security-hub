import { useId, useState } from 'react'
import { ChevronDown, Globe, HelpCircle } from 'lucide-react'

import type { NetworkDevice, NetworkPerson } from '../../services/network'
import { KINDS, kindOf } from '../../data/deviceKinds'
import { networkMap, type MapGroup } from '../../utils/networkMap'
import { byName, card, heading } from './ui'

/** What to say about one that isn't simply yours. */
const mark = (device: NetworkDevice) =>
  device.answer === 'not_mine' ? 'not yours' : device.answer === 'mine' ? null : 'not recognized yet'

function Node({ device, onShow, big }: { device: NetworkDevice; onShow: (device: NetworkDevice) => void; big?: boolean }) {
  const { Icon } = kindOf(device.kind)
  const said = mark(device)
  return (
    <button
      type="button"
      onClick={() => onShow(device)}
      className={`inline-flex max-w-full items-center gap-2 rounded-lg border text-left hover:border-cyan-400 ${
        said ? 'border-dashed border-amber-400/70 text-amber-100' : 'border-slate-700 text-slate-100'} ${big ? 'bg-slate-900 px-4 py-2.5 font-semibold' : 'bg-slate-950/50 px-2.5 py-1.5 text-sm'}`}
    >
      <Icon size={big ? 20 : 16} className="shrink-0 text-cyan-300" aria-hidden="true" />
      <span className="min-w-0 break-words">{device.called}</span>
      {said && <><HelpCircle size={14} className="shrink-0" aria-hidden="true" /><span className="sr-only">, {said}</span></>}
    </button>
  )
}

function Groups({ groups, onShow }: { groups: MapGroup<NetworkDevice>[]; onShow: (device: NetworkDevice) => void }) {
  return (
    <ul className="space-y-3">
      {groups.map((group) => (
        <li key={group.id}>
          <p className="mb-1.5 text-xs font-medium text-slate-400">{group.title} ({group.devices.length})</p>
          <ul aria-label={group.title} className="flex flex-wrap gap-2">
            {[...group.devices].sort(byName).map((device) => <li key={device.id} className="max-w-full"><Node device={device} onShow={onShow} /></li>)}
          </ul>
        </li>
      ))}
    </ul>
  )
}

const Line = () => <span className="mx-auto block h-5 w-px bg-slate-600" aria-hidden="true" />

/**
 * How everything hangs together: the internet, your router, extenders, and what's behind each.
 * It's made of nested lists, so a screen reader reads the same map.
 */
export default function NetworkMap({ devices, people, onShow }: {
  devices: NetworkDevice[]
  people: NetworkPerson[]
  onShow: (device: NetworkDevice) => void
}) {
  const [open, setOpen] = useState(false)
  const [by, setBy] = useState<'type' | 'person'>('type')
  const name = useId()
  const here = devices.filter((device) => device.here)
  const { router, branches } = networkMap(devices, people, by, KINDS)
  const extenders = branches.some((branch) => branch.through)
  return (
    <section aria-labelledby="network-map" className={card}>
      <h2 id="network-map" className={heading}>
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="group flex w-full items-center justify-between gap-3 text-left">
          <span className="group-hover:underline">Map of your network</span>
          <span className="flex shrink-0 items-center gap-1.5 text-sm font-medium text-cyan-300" aria-hidden="true">
            {open ? 'Hide' : 'Show'}
            <ChevronDown size={18} className={`transition-transform motion-reduce:transition-none ${open ? 'rotate-180' : ''}`} />
          </span>
        </button>
      </h2>
      <p className="mt-1 text-sm text-slate-400">What the latest scan saw, and what it’s connected through.</p>
      {open && (
        <>
          <fieldset className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-slate-200">
            <legend className="sr-only">Group devices by</legend>
            {(['type', 'person'] as const).map((key) => (
              <label key={key} className="flex cursor-pointer items-center gap-2">
                <input type="radio" name={name} checked={by === key} onChange={() => setBy(key)} className="h-4 w-4 accent-cyan-500" />
                {key === 'type' ? 'By type' : 'By person'}
              </label>
            ))}
          </fieldset>
          <ul className="mt-5" aria-label="Map">
            <li>
              <p className="flex items-center justify-center gap-2 text-sm font-medium text-slate-300"><Globe size={18} aria-hidden="true" /> The internet</p>
              <Line />
              <ul>
                <li>
                  <div className="flex justify-center">
                    {router ? <Node device={router} onShow={onShow} big /> : <p className="text-sm text-slate-300">Your router (the scan didn’t see it)</p>}
                  </div>
                  {branches.length > 0 && <Line />}
                  <ul className={`grid items-start gap-4 border-t border-slate-600 pt-4 ${branches.length > 1 ? 'md:grid-cols-2' : ''}`}>
                    {branches.map((branch) => (
                      <li key={branch.id} className="min-w-0 rounded-xl border border-slate-800 p-3">
                        {branch.through ? (
                          <>
                            {branch.extender
                              ? <Node device={branch.extender} onShow={onShow} big />
                              : <p className="font-semibold text-slate-100">A Wi-Fi extender</p>}
                            <p className="mb-3 mt-2 text-sm text-slate-400">Behind it:</p>
                          </>
                        ) : <p className="mb-3 font-semibold text-slate-100">{extenders ? 'Everything else' : 'Connected to it'}</p>}
                        <Groups groups={branch.groups} onShow={onShow} />
                      </li>
                    ))}
                  </ul>
                </li>
              </ul>
            </li>
          </ul>
          <p className="mt-4 max-w-2xl text-sm leading-6 text-slate-400">
            Choose a device to go to it. A dashed border means you haven’t said it’s yours. Some extenders and mesh systems don’t show
            what’s behind them, so a device can look connected to your router when it isn’t.
            {devices.length > here.length && ` ${devices.length - here.length} that didn’t answer ${devices.length - here.length === 1 ? 'isn’t' : 'aren’t'} on the map.`}
          </p>
        </>
      )}
    </section>
  )
}
