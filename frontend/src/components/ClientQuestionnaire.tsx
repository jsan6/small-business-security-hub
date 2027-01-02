import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { ArrowLeft, Download, Printer } from 'lucide-react'

import { getQuestionnaire } from '../services/questionnaire'
import { BASIS, FOOTER, asCsv, asText, type Questionnaire } from '../utils/questionnaire'
import { formatDate } from '../utils/report'
import { useLoading } from '../utils/useLoading'
import CopyButton from './CopyButton'
import LoadError from './LoadError'

const quiet = 'btn btn-quiet'

/** Ready answers for a client who asks about security. For owners of a business. */
export default function ClientQuestionnaire({ onBack }: { onBack: () => void }) {
  const [page, setPage] = useState<Questionnaire | null>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const loading = useLoading('We couldn’t load the answers.')
  const { attempt, loaded, failed } = loading
  useLayoutEffect(() => heading.current?.focus(), [])

  useEffect(() => {
    let current = true
    getQuestionnaire().then((answer) => {
      if (!current) return
      setPage(answer)
      loaded()
    }, (problem) => current && failed(problem))
    return () => {
      current = false
    }
  }, [attempt, loaded, failed])

  function download() {
    const url = URL.createObjectURL(new Blob([asCsv(page!)], { type: 'text/csv;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = url
    link.download = `security-answers-${page!.made_on}.csv`
    link.click()
    URL.revokeObjectURL(url)
  }
  const gaps = page?.answers.filter((one) => one.gap).length ?? 0

  return (
    <div className="mx-auto max-w-3xl space-y-6 print:max-w-none">
      <div className="space-y-4 text-sm leading-6 text-body print:hidden">
        <h1 ref={heading} tabIndex={-1} className="text-3xl font-semibold tracking-tight text-ink outline-none">Answers for a client</h1>
        <p>Clients often send the same security questions. These answers come from what Security Hub knows today, and say what they’re based on. Read each one before you send it: you know your business better than we do.</p>
        <p>No person, device or domain is named. Nothing is sent from here.</p>
        <LoadError loading={loading} />
        {page && (
          <p role="status" className="font-medium text-ink">
            {gaps === 0 ? 'Every answer is complete.' : `${gaps} of ${page.answers.length} answers show something missing, old or not known yet. They’re marked below, only for you.`}
          </p>
        )}
        <div className="flex flex-wrap gap-3">
          <button type="button" onClick={onBack} className={quiet}><ArrowLeft size={16} aria-hidden="true" /> Back to Guides</button>
          {page && (
            <>
              <CopyButton text={asText(page)} label="Copy all answers" />
              <button type="button" onClick={download} className={quiet}><Download size={16} aria-hidden="true" /> Download for a spreadsheet</button>
              <button type="button" onClick={() => window.print()} className={quiet}><Printer size={16} aria-hidden="true" /> Print</button>
            </>
          )}
        </div>
      </div>

      {page && (
        <article aria-label="The answers" className="space-y-5 rounded-xl bg-paper p-6 text-sm leading-6 text-paper-ink sm:p-8 print:rounded-none print:p-0">
          <header>
            <h2 className="text-2xl font-semibold text-paper-ink">Security questions and answers</h2>
            <p>{formatDate(page.made_on)}</p>
          </header>
          <dl className="space-y-4">
            {page.answers.map((one) => (
              <div key={one.key} className="break-inside-avoid border-t border-paper-line pt-3">
                <dt className="font-semibold text-paper-ink">{one.question}</dt>
                <dd>{one.answer}</dd>
                <dd className="text-paper-quiet">{BASIS[one.basis]}{one.gap && <span className="font-medium text-paper-warn print:hidden"> · Look at this before you send it</span>}</dd>
              </div>
            ))}
          </dl>
          <p>{FOOTER}</p>
        </article>
      )}
    </div>
  )
}
