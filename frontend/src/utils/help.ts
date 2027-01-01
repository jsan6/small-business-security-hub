// The help pages are written in docs/help/*.md, so GitHub shows the same words.
// Only what those pages use is read here: two sizes of headings, paragraphs, two
// kinds of lists, and **bold**. tests/help.test.ts checks that they use nothing else.

export type Block =
  | { kind: 'h1' | 'h2' | 'p'; text: string }
  | { kind: 'ol' | 'ul'; items: string[] }

export function blocks(markdown: string): Block[] {
  const found: Block[] = []
  let open = false // whether the next line can belong to the block above
  for (const line of markdown.split('\n').map((text) => text.trim())) {
    const last = found.at(-1)
    const item = /^(- |\d+\. )(.+)$/.exec(line)
    const heading = /^(##?) (.+)$/.exec(line)
    if (!line) {
      open = false
    } else if (heading) {
      found.push({ kind: heading[1] === '#' ? 'h1' : 'h2', text: heading[2] })
      open = false
    } else if (item) {
      const kind = item[1] === '- ' ? 'ul' : 'ol'
      if (open && last?.kind === kind) last.items.push(item[2])
      else found.push({ kind, items: [item[2]] })
      open = true
    } else {
      if (open && last?.kind === 'p') last.text += ` ${line}`
      else found.push({ kind: 'p', text: line })
      open = true
    }
  }
  return found
}

/** A sentence cut into plain and bold pieces: every second one is bold. */
export const pieces = (text: string) => text.split('**')

export const titleOf = (markdown: string) => /^# (.+)$/m.exec(markdown)?.[1] ?? ''

/** The order they're listed in, by what someone wants to do. */
export const HELP_GROUPS: { title: string; pages: string[] }[] = [
  { title: 'The start', pages: ['start', 'overview', 'hacked'] },
  { title: 'Devices and accounts', pages: ['computers', 'phones', 'network', 'online-accounts', 'things-you-own'] },
  { title: 'Your plan', pages: ['checklist', 'risks-and-tasks', 'guides', 'domain-check'] },
  { title: 'Staying up to date', pages: ['reminders', 'reports', 'audit-log'] },
  { title: 'Your Security Hub', pages: ['people', 'signing-in', 'backups'] },
]

/** Which help page belongs to which page in the menu. The rest start at the beginning. */
export const HELP_FOR: Record<string, string> = {
  Overview: 'overview',
  'Asset Inventory': 'things-you-own',
  Devices: 'computers',
  Network: 'network',
  'Online accounts': 'online-accounts',
  'Security Assessments': 'checklist',
  'Risk Register': 'risks-and-tasks',
  Remediation: 'risks-and-tasks',
  Guides: 'guides',
  'Domain check': 'domain-check',
  Reports: 'reports',
  'Audit Log': 'audit-log',
  Account: 'signing-in',
  'I think I got hacked': 'hacked',
}