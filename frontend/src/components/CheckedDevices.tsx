import { useEffect, useState } from 'react'
import { ArrowRight, Laptop, Smartphone } from 'lucide-react'

import { getDevices, getMobileDevices } from '../services/api'
import { useLoading } from '../utils/useLoading'
import LoadError from './LoadError'

interface Checked {
  key: string
  name: string
  kind: string
  phone: boolean
  checked: string | null
}

const PHONES = { iphone: 'iPhone', ipad: 'iPad', android: 'Android' }

function when(value: string | null) {
  return value ? `Checked ${new Date(value).toLocaleDateString(undefined, { dateStyle: 'medium' })}` : 'Not checked yet'
}

/**
 * For households: the computers and phones that Security Hub checks, under the
 * list of things they own, so everything is in one place. It only shows them:
 * the two lists stay separate records. One that's on the list above by the
 * same name isn't repeated.
 */
export default function CheckedDevices({ listed, onOpen }: { listed: string[]; onOpen: () => void }) {
  const [devices, setDevices] = useState<Checked[]>([])
  const loading = useLoading('Unable to load your checked devices.')
  const { attempt, loaded, failed } = loading

  useEffect(() => {
    let ignore = false
    Promise.all([getDevices(), getMobileDevices()])
      .then(([computers, phones]) => {
        if (ignore) return
        setDevices([
          ...computers.map((one) => ({
            key: `computer-${one.id}`, name: one.name, kind: one.model || one.os_name, phone: false, checked: one.last_report_at,
          })),
          ...phones.map((one) => ({
            key: `phone-${one.id}`, name: one.name, kind: PHONES[one.kind], phone: true, checked: one.latest_check?.checked_at ?? null,
          })),
        ])
        loaded()
      })
      .catch((err) => {
        if (!ignore) failed(err)
      })
    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed])

  const already = new Set(listed.map((name) => name.trim().toLowerCase()))
  const shown = devices.filter((device) => !already.has(device.name.trim().toLowerCase()))
  if (loading.ready && shown.length === 0) return null

  return (
    <section aria-labelledby="checked-heading" className="rounded-xl border border-slate-800 bg-[#0d1524] p-5">
      <h3 id="checked-heading" className="font-semibold text-white">Also checked by Security Hub</h3>
      <p className="mt-1 text-xs text-slate-400">Computers and phones from Device checks that aren’t on the list above by the same name.</p>
      <LoadError loading={loading} />
      <ul className="mt-4 divide-y divide-slate-800">
        {shown.map((device) => {
          const Icon = device.phone ? Smartphone : Laptop
          return (
            <li key={device.key} className="flex items-center gap-3 py-3">
              <Icon size={17} className="shrink-0 text-slate-400" aria-hidden="true" />
              <div className="min-w-0">
                <p className="break-words text-sm font-medium text-slate-200">{device.name}</p>
                <p className="text-xs text-slate-400">{device.kind} · {when(device.checked)}</p>
              </div>
            </li>
          )
        })}
      </ul>
      <button type="button" onClick={onOpen} className="mt-3 inline-flex items-center gap-1 text-sm text-cyan-300 hover:underline">
        Open Device checks <ArrowRight size={14} aria-hidden="true" />
      </button>
    </section>
  )
}
