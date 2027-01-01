import { useState } from 'react'
import { X } from 'lucide-react'
import { apiErrorMessage, importAssets } from '../services/api'
import { readSheet, type Sheet } from '../utils/spreadsheet'
import { useWorkspace } from '../workspace'
import Modal from './Modal'

const quiet = 'rounded-lg border border-slate-600 px-4 py-2.5 text-sm font-medium text-slate-100 hover:bg-slate-800'

/** Add a list of devices from a CSV file: choose it, look at what was read, then add it. */
export default function FromSpreadsheet({ listed, onClose, onAdded }: { listed: string[]; onClose: () => void; onAdded: (many: number) => void }) {
  const { say } = useWorkspace()
  const [sheet, setSheet] = useState<Sheet | null>(null)
  const [withRepeated, setWithRepeated] = useState(false)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  async function choose(file?: File) {
    setSheet(null)
    setWithRepeated(false)
    setError('')
    if (!file) return
    try {
      setSheet(readSheet(await file.arrayBuffer(), listed))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'This file couldn’t be read.')
    }
  }

  const problems = sheet?.rows.filter((row) => row.problem) ?? []
  const repeated = sheet?.rows.filter((row) => row.repeated) ?? []
  const chosen = sheet?.rows.filter((row) => !row.problem && (withRepeated || !row.repeated)) ?? []

  async function add() {
    setSaving(true)
    setError('')
    try {
      await importAssets(chosen.map((row) => row.asset))
      onAdded(chosen.length)
      onClose()
    } catch (reason) {
      setError(apiErrorMessage(reason, 'Unable to add them. Nothing was added.'))
      setSaving(false)
    }
  }

  return (
    <Modal onClose={onClose} error={error}>
      <div className="flex items-center justify-between border-b border-slate-800 p-5">
        <h2 className="text-lg font-semibold">Add from a spreadsheet</h2>
        <button type="button" onClick={onClose} aria-label="Close" className="rounded-lg p-2 text-slate-400 hover:bg-slate-800 hover:text-white">
          <X size={18} aria-hidden="true" />
        </button>
      </div>
      <div className="space-y-5 p-5 text-sm leading-6 text-slate-300">
        <p>
          In Excel, Numbers or Google Sheets, save your list as <strong className="text-white">CSV</strong>. The first
          line has the names of the columns. Only <strong className="text-white">Name</strong> is needed. These are
          understood too: Type, Maker, Model, System, Version, Owner, {say('Criticality', 'Importance')}, Status and Notes.
        </p>
        <label className="block font-medium text-white">
          Your CSV file
          <input
            type="file"
            accept=".csv,text/csv"
            disabled={saving}
            onChange={(event) => void choose(event.target.files?.[0])}
            className="mt-2 block w-full rounded-lg border border-slate-700 bg-slate-950 p-2 text-slate-200 file:mr-3 file:rounded-md file:border-0 file:bg-slate-700 file:px-3 file:py-2 file:text-white"
          />
        </label>

        {sheet && (
          <div role="status" className="space-y-4">
            <p className="font-medium text-white">
              {chosen.length} to add{problems.length > 0 && `, ${problems.length} can’t be added`}
              {repeated.length > 0 && !withRepeated && `, ${repeated.length} left out`}
            </p>
            {sheet.ignored.length > 0 && (
              <p className="text-amber-200">
                These columns aren’t used, and aren’t sent anywhere: {sheet.ignored.join(', ')}.
              </p>
            )}
            {problems.length > 0 && (
              <ul className="list-disc space-y-1 pl-5 text-red-200">
                {problems.map((row) => <li key={row.line}>Line {row.line}: {row.problem}</li>)}
              </ul>
            )}
            {repeated.length > 0 && (
              <label className="flex items-start gap-2">
                <input type="checkbox" checked={withRepeated} onChange={(event) => setWithRepeated(event.target.checked)} className="mt-1 h-5 w-5" />
                <span>
                  Also add the {repeated.length} with a name that’s already on your list or used twice in the file:{' '}
                  {repeated.map((row) => row.asset.name).join(', ')}
                </span>
              </label>
            )}
            {chosen.length > 0 && (
              <ul aria-label="To add" tabIndex={0} className="max-h-60 divide-y divide-slate-800 overflow-y-auto rounded-lg border border-slate-700">
                {chosen.map(({ line, asset }) => (
                  <li key={line} className="px-3 py-2 break-words">
                    <span className="font-medium text-white">{asset.name}</span>
                    <span className="block text-xs text-slate-400">
                      {[asset.asset_type, asset.manufacturer, asset.model, asset.owner && `Owner: ${asset.owner}`].filter(Boolean).join(' · ')}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
      <div className="flex justify-end gap-3 border-t border-slate-800 p-5">
        <button type="button" onClick={onClose} className={quiet}>Cancel</button>
        <button
          type="button"
          onClick={() => void add()}
          disabled={!chosen.length || saving}
          className="rounded-lg bg-cyan-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-60"
        >
          {saving ? 'Adding…' : chosen.length ? `Add ${chosen.length}` : 'Add'}
        </button>
      </div>
    </Modal>
  )
}
