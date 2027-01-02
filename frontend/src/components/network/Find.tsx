import { useId } from 'react'

/** Fewer than this are quicker to look through than to search. */
const FROM = 15

/** "Find a device", once there are enough to need it. */
export default function Find({
  typed, onType, found, of, one = 'device', several = 'devices', by = 'By name, type, maker, person or address', none = 'No device matches. Try fewer letters, or its type.',
}: { typed: string; onType: (typed: string) => void; found: number; of: number; one?: string; several?: string; by?: string; none?: string }) {
  const id = useId()
  if (of < FROM && !typed) return null
  return (
    <search className="flex flex-wrap items-end gap-x-4 gap-y-2">
      <div className="w-full max-w-sm">
        <label htmlFor={id} className="mb-1 block text-sm font-medium text-ink">Find a {one}</label>
        <input
          id={id}
          type="search"
          value={typed}
          autoComplete="off"
          spellCheck={false}
          onChange={(event) => onType(event.target.value)}
          aria-describedby={`${id}-by`}
          className="w-full field px-3 py-2 text-sm text-ink"
        />
        <p id={`${id}-by`} className="mt-1 text-xs text-quiet">{by}</p>
      </div>
      <p role="status" className="text-sm text-body sm:pb-6">
        {typed.trim() && (found ? `${found} of ${of} ${several}` : none)}
      </p>
      {typed && (
        <button type="button" onClick={() => { onType(''); document.getElementById(id)?.focus() }} className="text-sm font-medium text-link hover:underline sm:pb-6">
          Show all
        </button>
      )}
    </search>
  )
}
