import type { NetworkPage } from '../../services/network'
import { missingKinds } from '../../data/networkQuestions'
import { card, heading, linkButton } from './ui'

/** What was found next to what you said you have. Nothing if you didn't say, or if nothing is missing. */
export default function Expected({ page, onEdit }: { page: NetworkPage; onEdit: () => void }) {
  const { count, types, guest } = page.answers
  const yours = page.devices.filter((device) => device.answer !== 'not_mine')
  const missing = missingKinds(types, yours)
  const unknown = yours.filter((device) => device.kind === 'unknown').length
  const fewer = count ? count - yours.length : 0
  if (fewer <= 0 && !missing.length) return null

  return (
    <section aria-labelledby="network-expected" className={card}>
      <h2 id="network-expected" tabIndex={-1} className={heading}>
        {fewer > 0 ? `Found ${yours.length} of about ${count}` : 'Something you have didn’t show up'}
      </h2>
      {fewer > 0 && (
        <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-300">
          That’s normal for a first look. The rest are probably asleep, switched off{guest === 'yes' ? ', on your guest network' : ''} or out of the house.
          Wake up what you can and scan again.{' '}
          {page.looking_again && 'Your Mac also looks again every 2 hours today, by itself.'}
        </p>
      )}
      {missing.length > 0 && (
        <ul className="mt-3 max-w-2xl space-y-3 text-sm leading-6">
          {missing.map((item) => (
            <li key={item.key}>
              <p className="font-medium text-white">{item.text}</p>
              <p className="text-slate-300">{item.hint}</p>
            </li>
          ))}
        </ul>
      )}
      {missing.length > 0 && unknown > 0 && (
        <p className="mt-3 max-w-2xl text-sm leading-6 text-slate-300">
          It could also be {unknown === 1 ? 'the device' : `one of the ${unknown} devices`} we don’t know the type of. If you recognize {unknown === 1 ? 'it' : 'one'},
          choose its type under Details.
        </p>
      )}
      <button type="button" onClick={onEdit} className={`mt-3 ${linkButton}`}>Change what you told us</button>
    </section>
  )
}
