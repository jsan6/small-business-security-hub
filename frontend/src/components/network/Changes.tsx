import type { NetworkChanges, NetworkDevice } from '../../services/network'
import { ago } from '../../utils/dates'
import { card, heading, linkButton, plural } from './ui'

const SHOWN = 6

function List({ title, note, devices, onShow }: {
  title: string
  note: string
  devices: NetworkDevice[]
  onShow: (device: NetworkDevice) => void
}) {
  if (!devices.length) return null
  const more = devices.length - SHOWN
  return (
    <div className="min-w-0">
      <h3 className="font-medium text-slate-100">{title} ({devices.length})</h3>
      <p className="text-sm text-slate-400">{note}</p>
      <ul className="mt-2 space-y-1">
        {devices.slice(0, SHOWN).map((device) => (
          <li key={device.id}>
            <button type="button" aria-label={`Show ${device.called}`} onClick={() => onShow(device)} className={`max-w-full break-words text-left ${linkButton}`}>{device.called}</button>
          </li>
        ))}
        {more > 0 && <li className="text-sm text-slate-400">and {more} more</li>}
      </ul>
    </div>
  )
}

/** What's different between the last two scans. Older ones aren't compared: that would be a diary of who was home. */
export default function Changes({ changes, devices, onShow }: {
  changes: NetworkChanges
  devices: NetworkDevice[]
  onShow: (device: NetworkDevice) => void
}) {
  const of = (ids: number[]) => devices.filter((device) => ids.includes(device.id))
  const found = of(changes.new)
  const quiet = of(changes.quiet)
  const recognized = of(changes.recognized)
  const carried = changes.quiet_carried
  return (
    <section aria-labelledby="network-changes" className={card}>
      <h2 id="network-changes" className={heading}>What changed since the last scan</h2>
      <p className="mt-1 text-sm text-slate-400">The last scan, compared with the one before it, {ago(changes.before)}.</p>
      {found.length + quiet.length + recognized.length === 0 && (
        <p className="mt-3 text-sm text-slate-200">{carried ? 'Nothing new, and everything that stays at home answered.' : 'Nothing. The same devices answered.'}</p>
      )}
      <div className="mt-4 grid gap-5 empty:hidden sm:grid-cols-2 lg:grid-cols-3">
        <List title="New" note="Not seen here before." devices={found} onShow={onShow} />
        <List title="Gone quiet" note="Didn’t answer this time. Often just asleep or switched off." devices={quiet} onShow={onShow} />
        <List title="Newly recognized" note="You said these are yours." devices={recognized} onShow={onShow} />
      </div>
      {carried > 0 && (
        <p className="mt-4 max-w-2xl text-sm text-slate-400">
          {plural(carried, 'other device')} didn’t answer either. Phones, computers and ones we can’t name come and go with
          people, so we don’t say which.
        </p>
      )}
    </section>
  )
}
