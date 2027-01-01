// The emergency kit: one printed page that says where things are, for you without your phone,
// or for someone who has to help you. What's typed stays in the open page: it's never saved or sent.

export interface Line { key: string; title: string; hint: string; phone?: true }
export const LINES: { title: string; lines: Line[] }[] = [
  {
    title: 'Where things are',
    lines: [
      { key: 'manager', title: 'The password manager', hint: 'Its name, and on which devices: Apple Passwords, on my phone and the laptop' },
      { key: 'opens', title: 'Who can open it if I can’t', hint: 'A person, or “nobody yet”. Never the password itself' },
      { key: 'codes', title: 'Recovery codes', hint: 'The place: in the blue folder in the desk. Never the codes' },
      { key: 'backup', title: 'The backup', hint: 'Which drive or service, and where the drive is' },
      { key: 'papers', title: 'Important papers', hint: 'Passports, insurance, the lease' },
    ],
  },
  {
    title: 'Who to call',
    lines: [
      { key: 'person', title: 'Someone I trust', hint: 'Name and number', phone: true },
      { key: 'bank', title: 'My bank’s fraud number', hint: 'It’s on the back of the card', phone: true },
      { key: 'carrier', title: 'My phone company', hint: 'It’s on a bill', phone: true },
      { key: 'computers', title: 'Who fixes our computers', hint: 'If there is someone', phone: true },
    ],
  },
]
export const LONGEST_LINE = 120

/**
 * Does this look like a password, a PIN or a code, rather than a place or a name? Then it isn't
 * put on the page. It can't know for sure: "correct horse battery" looks like words.
 */
export function looksSecret(text: string, phone = false): boolean {
  const words = text.trim().split(/\s+/)
  if (/\b(?:password|passcode|pin|code)\s*(?:is|:|=)\s*\S/i.test(text)) return true
  if (!phone && /(?<!\d)\d{4,}(?!\d)/.test(text)) return true // a PIN or a one-time code
  if (phone && /^\D*\d{4,6}\D*$/.test(text)) return true // too short for a phone number
  return words.some((word) => {
    const bare = word.replace(/^[("'“]+|[)"'”.,;:]+$/g, '')
    if (/^1password$/i.test(bare)) return false // a password manager's name
    if (/^(?:https?:\/\/|www\.)|@/.test(bare)) return false
    const kinds = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9’'/&.-]/].filter((kind) => kind.test(bare)).length
    return (bare.length >= 8 && kinds >= 3) || (bare.length >= 6 && kinds >= 2 && /[^A-Za-z0-9’'/&.,()+-]/.test(bare))
      || /^[A-Z0-9]{4}(?:-[A-Z0-9]{4}){2,}$/i.test(bare)
  })
}
