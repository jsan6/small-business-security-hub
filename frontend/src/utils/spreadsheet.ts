// Reading a list of devices from a CSV file. All of it happens in the browser:
// the file itself is never sent, only the rows the person has seen and accepted.

/** The same as AssetPayload in services/api.ts, which only the app can import. */
interface NewAsset {
  name: string
  asset_type: string
  manufacturer?: string
  model?: string
  operating_system?: string
  os_version?: string
  owner?: string
  criticality: 'low' | 'medium' | 'high'
  status: 'active' | 'inactive' | 'maintenance' | 'retired' | 'lost'
  notes?: string
}

export const MOST_ROWS = 200
const BIGGEST_FILE = 1_000_000

/** What each column may be called, and the longest text the server takes. */
const COLUMNS: [field: keyof NewAsset, longest: number, names: string[]][] = [
  ['name', 160, ['name', 'device', 'device name', 'asset', 'asset name', 'item', 'computer', 'computer name']],
  ['asset_type', 80, ['type', 'device type', 'asset type', 'kind', 'category']],
  ['manufacturer', 120, ['maker', 'manufacturer', 'brand', 'make', 'vendor']],
  ['model', 120, ['model']],
  ['operating_system', 120, ['system', 'os', 'operating system']],
  ['os_version', 80, ['version', 'os version', 'system version']],
  ['owner', 160, ['owner', 'user', 'assigned to', 'who uses it', 'person']],
  ['criticality', 6, ['importance', 'criticality', 'priority']],
  ['status', 11, ['status']],
  ['notes', 5000, ['notes', 'note', 'comments', 'comment', 'description']],
]
const STATUSES: NewAsset['status'][] = ['active', 'inactive', 'maintenance', 'retired', 'lost']
const IMPORTANCE: NewAsset['criticality'][] = ['low', 'medium', 'high']

export interface Row {
  /** The line in the spreadsheet, counting the headings as line 1. */
  line: number
  asset: NewAsset
  /** Why it can't be added. */
  problem?: string
  /** Something with this name is on the list, or higher up in the file. */
  repeated?: boolean
}

export interface Sheet {
  rows: Row[]
  /** Headings we don't know. They're never sent. */
  ignored: string[]
}

/** Comma, semicolon (Excel in much of Europe) or tab: whichever the headings use most. */
function separatorOf(text: string) {
  const headings = text.split(/\r?\n/, 1)[0]
  return [',', ';', '\t'].reduce((best, one) => (headings.split(one).length > headings.split(best).length ? one : best))
}

/** Split CSV text into cells. Quoted cells may hold separators, line breaks and "" for a quote. */
export function cellsOf(text: string): string[][] {
  const separator = separatorOf(text)
  const rows: string[][] = [[]]
  let cell = '', quoted = false
  for (let i = 0; i < text.length; i++) {
    const letter = text[i]
    if (quoted) {
      if (letter !== '"') cell += letter
      else if (text[i + 1] === '"') { cell += '"'; i++ }
      else quoted = false
    } else if (letter === '"' && !cell.trim()) {
      quoted = true
      cell = ''
    } else if (letter === separator || letter === '\n') {
      rows[rows.length - 1].push(cell.trim())
      cell = ''
      if (letter === '\n') rows.push([])
    } else if (letter !== '\r') cell += letter
  }
  if (quoted) throw new Error('A quotation mark in the file is never closed, so it can’t be read reliably. Save it as CSV again and retry.')
  rows[rows.length - 1].push(cell.trim())
  return rows
}

/** Read the file, or throw an error that says what to do. */
export function readSheet(bytes: ArrayBuffer, listed: string[]): Sheet {
  const start = new Uint8Array(bytes, 0, Math.min(4, bytes.byteLength))
  // An .xlsx or .numbers file is a zip ("PK"), and an old .xls starts with D0 CF.
  if ((start[0] === 0x50 && start[1] === 0x4b) || (start[0] === 0xd0 && start[1] === 0xcf))
    throw new Error('This is a spreadsheet file, not CSV. Open it, choose Save As or Export, pick CSV, and choose that file here.')
  if (bytes.byteLength > BIGGEST_FILE) throw new Error('This file is over 1 MB, which is too big for a list of devices.')

  let text: string
  try {
    text = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
  } catch {
    text = new TextDecoder('windows-1252').decode(bytes) // Excel's older kind of CSV
  }
  if (text.includes('\0')) throw new Error('This doesn’t look like a CSV file.')

  const [headings, ...lines] = cellsOf(text)
  const found = headings.map((heading) => COLUMNS.find(([, , names]) => names.includes(heading.toLowerCase().replace(/[\s_]+/g, ' '))))
  if (!found.some((column) => column?.[0] === 'name'))
    throw new Error('The first line needs a column called Name. The other columns can be in any order.')
  const twice = found.find((column, index) => column && found.indexOf(column) !== index)
  if (twice) throw new Error(`Two columns mean the same thing (“${headings.filter((_, i) => found[i] === twice).join('” and “')}”). Remove one of them.`)

  const names = new Set(listed.map((name) => name.trim().toLowerCase()))
  const rows: Row[] = []
  lines.forEach((cells, index) => {
    if (!cells.some(Boolean)) return
    const asset: NewAsset = { name: '', asset_type: 'Other', criticality: 'medium', status: 'active' }
    let problem = ''
    found.forEach((column, at) => {
      const value = cells[at] ?? ''
      if (!column || !value) return
      const [field, longest] = column
      if (field === 'criticality' || field === 'status') {
        const known: string[] = field === 'status' ? STATUSES : IMPORTANCE
        if (known.includes(value.toLowerCase())) Object.assign(asset, { [field]: value.toLowerCase() })
        else problem ||= `“${value.slice(0, 40)}” isn’t one of: ${known.join(', ')}`
      } else if (value.length > longest) problem ||= `${headings[at]} is too long (at most ${longest} letters)`
      else Object.assign(asset, { [field]: value })
    })
    if (!asset.name) problem ||= 'It has no name'
    const name = asset.name.toLowerCase()
    rows.push({ line: index + 2, asset, ...(problem ? { problem } : names.has(name) && { repeated: true }) })
    if (!problem) names.add(name)
  })
  if (!rows.length) throw new Error('There’s nothing under the headings.')
  if (rows.length > MOST_ROWS) throw new Error(`This file has ${rows.length} rows. Up to ${MOST_ROWS} can be added at a time, so split it up.`)
  return { rows, ignored: headings.filter((heading, at) => heading && !found[at]) }
}
