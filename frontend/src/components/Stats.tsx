/** A few numbers in one quiet strip. Each says what it is, and what it counts when the name alone doesn't. `alert`: red, unless it's zero. */
export default function Stats({ items }: { items: { label: string; value: number | string; detail?: string; alert?: boolean }[] }) {
  return (
    <div className={`card grid grid-cols-2 gap-px overflow-hidden bg-line ${items.length === 3 ? 'max-sm:[&>*:first-child]:col-span-2 sm:grid-cols-3' : 'lg:grid-cols-4'}`}>
      {items.map((item) => (
        <div key={item.label} className="bg-card px-5 py-4">
          <p className="text-sm text-quiet">{item.label}</p>
          <p className={`mt-1 text-2xl font-semibold tabular-nums tracking-tight ${item.alert && item.value ? 'text-bad' : 'text-ink'}`}>{item.value}</p>
          {item.detail && <p className="mt-0.5 text-xs text-quiet">{item.detail}</p>}
        </div>
      ))}
    </div>
  )
}
