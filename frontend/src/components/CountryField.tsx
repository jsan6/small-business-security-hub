import { useId } from 'react'

import { COUNTRIES } from '../utils/country'

/** "Which country are you in?" Nobody has to say. */
export default function CountryField({ value, onChange, disabled = false }: { value: string | null; onChange: (country: string | null) => void; disabled?: boolean }) {
  const id = useId()
  return (
    <div className="max-w-md">
      <label htmlFor={id} className="mb-2 block text-sm font-medium text-ink">Which country are you in? <span className="font-normal text-quiet">(optional)</span></label>
      <select id={id} value={value ?? ''} disabled={disabled} aria-describedby={`${id}-why`} onChange={(event) => onChange(event.target.value || null)} className="w-full field px-3 py-2.5 text-sm text-ink">
        <option value="">I’d rather not say</option>
        {COUNTRIES.map(({ code, name }) => <option key={code} value={code}>{name}</option>)}
      </select>
      <p id={`${id}-why`} className="mt-2 text-sm text-quiet">Some guides only work in the US. Elsewhere, we hide them. That’s all it’s for.</p>
    </div>
  )
}
