// "Paste it here": looks at a message or a link, and says what looks wrong.
//
// The rules here, all checked by tests/messageCheck.test.ts:
// - It all happens in this browser. Nothing is sent or saved, and no link is opened or looked up.
// - It never says that something is safe or real. No signs only means that we found none.
// - It says "looks like" and why, never "is".

export interface Link {
  /** As written in the message. */
  written: string
  /** The website it would open. */
  host: string
  /** The part that says whose website it is: "example.com" of "bank.example.com". */
  owner: string
  /** The company that address belongs to, if it's one we know. */
  known: string | null
  why: string[]
}
export interface Result {
  level: 'scam' | 'careful' | 'unknown'
  title: string
  why: string[]
  links: Link[]
  /** About a sign-in code in the message: real ones are sent too. */
  code: boolean
}

/** Longer than any text message. A long email still fits. */
export const LONGEST = 20_000

interface Brand { name: string; words: string[]; sites: string[] }
// The sites each one uses for its customers. Not every one they own, so the words say "that we know".
const BRANDS: Brand[] = [
  { name: 'USPS', words: ['usps'], sites: ['usps.com'] },
  { name: 'UPS', words: ['ups'], sites: ['ups.com'] },
  { name: 'FedEx', words: ['fedex'], sites: ['fedex.com'] },
  { name: 'DHL', words: ['dhl'], sites: ['dhl.com', 'dhl.de'] },
  { name: 'E-ZPass', words: ['ezpass', 'e-zpass'], sites: ['e-zpassny.com', 'ezpassnj.com', 'ezpassva.com', 'e-zpassiag.com', 'ezpassmd.com', 'ezpassma.com'] },
  { name: 'Apple', words: ['apple', 'icloud'], sites: ['apple.com', 'icloud.com'] },
  { name: 'Google', words: ['google', 'gmail'], sites: ['google.com', 'gmail.com', 'youtube.com', 'goo.gl', 'g.co'] },
  { name: 'Microsoft', words: ['microsoft', 'outlook'], sites: ['microsoft.com', 'live.com', 'outlook.com', 'office.com', 'microsoftonline.com', 'aka.ms'] },
  { name: 'Amazon', words: ['amazon'], sites: ['amazon.com', 'amazon.ca', 'amazon.co.uk', 'amazon.de', 'amazon.com.au', 'a.co', 'amazonaws.com'] },
  { name: 'PayPal', words: ['paypal'], sites: ['paypal.com', 'paypal.me'] },
  { name: 'Venmo', words: ['venmo'], sites: ['venmo.com'] },
  { name: 'Zelle', words: ['zelle'], sites: ['zellepay.com', 'zelle.com'] },
  { name: 'Netflix', words: ['netflix'], sites: ['netflix.com'] },
  { name: 'Facebook', words: ['facebook'], sites: ['facebook.com', 'fb.com', 'fb.me', 'facebookmail.com'] },
  { name: 'Instagram', words: ['instagram'], sites: ['instagram.com'] },
  { name: 'WhatsApp', words: ['whatsapp'], sites: ['whatsapp.com', 'wa.me'] },
  { name: 'Chase', words: ['chase'], sites: ['chase.com'] },
  { name: 'Bank of America', words: ['bankofamerica'], sites: ['bankofamerica.com'] },
  { name: 'Wells Fargo', words: ['wellsfargo'], sites: ['wellsfargo.com'] },
  { name: 'Citi', words: ['citibank'], sites: ['citi.com', 'citibank.com'] },
  { name: 'Capital One', words: ['capitalone'], sites: ['capitalone.com'] },
  { name: 'the IRS', words: ['irs'], sites: ['irs.gov'] },
  { name: 'Social Security', words: ['ssa', 'socialsecurity'], sites: ['ssa.gov', 'socialsecurity.gov'] },
  { name: 'Coinbase', words: ['coinbase'], sites: ['coinbase.com'] },
  { name: 'Verizon', words: ['verizon'], sites: ['verizon.com', 'verizonwireless.com', 'vzw.com'] },
  { name: 'T-Mobile', words: ['tmobile', 't-mobile'], sites: ['t-mobile.com', 't-mo.co'] },
  { name: 'Norton', words: ['norton'], sites: ['norton.com'] },
]
const SHORTENERS = ['bit.ly', 'tinyurl.com', 't.co', 'is.gd', 'ow.ly', 'cutt.ly', 'rb.gy', 'rebrand.ly', 'shorturl.at', 'tiny.cc', 'buff.ly', 's.id', 't.ly', 'v.gd', 'qrco.de', 'lnkd.in']
const ODD_ENDINGS = ['top', 'xyz', 'icu', 'vip', 'cc', 'cyou', 'sbs', 'cfd', 'buzz', 'click', 'live', 'shop', 'online', 'site', 'win', 'loan', 'rest', 'bond', 'help', 'support', 'zip', 'mov', 'ru', 'cn']
const TWO_PART_ENDINGS = /\.(?:co|com|org|net|gov|ac|edu)\.[a-z]{2}$/
const FREE_MAIL = ['gmail.com', 'outlook.com', 'hotmail.com', 'yahoo.com', 'icloud.com', 'aol.com', 'proton.me', 'mail.com', 'gmx.com']

const at = (host: string, site: string) => host === site || host.endsWith(`.${site}`)
const owns = (brand: Brand, host: string) => brand.sites.some((site) => at(host, site))

/** "paypa1" and "arnazon" read like the real names. */
const asRead = (word: string) => word.replaceAll('0', 'o').replaceAll('1', 'l').replaceAll('5', 's').replaceAll('3', 'e').replaceAll('rn', 'm').replaceAll('vv', 'w')

/** One letter added, missing, different, or two swapped. */
function nearly(a: string, b: string): boolean {
  if (a === b || Math.abs(a.length - b.length) > 1) return false
  let start = 0
  while (start < a.length && a[start] === b[start]) start += 1
  const [restA, restB] = [a.slice(start), b.slice(start)]
  return restA.slice(1) === restB || restA === restB.slice(1) || restA.slice(1) === restB.slice(1)
    || (restA[0] === restB[1] && restA[1] === restB[0] && restA.slice(2) === restB.slice(2))
}

function pretends(host: string): { brand: Brand; how: 'named' | 'nearly' } | null {
  const pieces = host.split(/[.-]/).slice(0, -1)
  for (const brand of BRANDS) {
    if (owns(brand, host)) continue
    for (const word of brand.words) {
      // Short names are also parts of ordinary words ("purchase", "groups"), so those have to stand alone.
      if (pieces.includes(word) || (word.includes('-') && host.includes(word)) || (word.length >= 6 && host.includes(word))) return { brand, how: 'named' }
      if (pieces.some((piece) => (piece !== word && asRead(piece) === asRead(word)) || (word.length >= 6 && nearly(piece, word)))) return { brand, how: 'nearly' }
    }
  }
  return null
}

function ownerOf(host: string): string {
  return host.split('.').slice(TWO_PART_ENDINGS.test(host) ? -3 : -2).join('.')
}

function lookAt(written: string): Link | null {
  let url: URL
  try {
    url = new URL(/^https?:\/\//i.test(written) ? written : `https://${written}`)
  } catch {
    return null
  }
  const host = url.hostname.replace(/\.$/, '').replace(/^www\./, '')
  const numbers = /^[\d.]+$/.test(host) || host.startsWith('[')
  if (!numbers && !/\.[a-z][a-z0-9-]+$/.test(host)) return null
  const owner = numbers ? host : ownerOf(host)
  const why: string[] = []
  const known = BRANDS.find((brand) => owns(brand, host))?.name ?? null

  if (url.username) why.push(`What comes before the @ is only there to fool you. It really opens ${host}.`)
  if (numbers) why.push('It opens a bare number instead of a name. Companies don’t send links like that.')
  if (host.split('.').some((part) => part.startsWith('xn--'))) why.push('It has letters that aren’t plain English letters. Some look exactly like them, to copy a real name.')
  if (SHORTENERS.some((site) => at(host, site))) why.push('It’s a shortened link, so you can’t see where it really goes.')
  const fake = pretends(host)
  if (fake) {
    why.push(fake.how === 'named'
      ? `It has the name of ${fake.brand.name} in it, but ${owner} isn’t an address of theirs that we know. Theirs is ${fake.brand.sites[0]}.`
      : `It’s spelled almost like ${fake.brand.name}, but it isn’t. Theirs is ${fake.brand.sites[0]}.`)
  }
  if (!numbers && ODD_ENDINGS.includes(host.split('.').at(-1)!)) why.push(`It ends in .${host.split('.').at(-1)}. Real websites do too, but scammers use that ending a lot.`)
  if (/\.(?:apk|exe|msi|scr|bat|dmg|pkg|iso)$/i.test(url.pathname)) why.push('It downloads a program. Only install apps from the app store, or from a website you typed yourself.')
  return { written, host, owner, known, why }
}

const WITH_SCHEME = /https?:\/\/[^\s<>"“”]+/gi
const BARE = /(?<![@\w.-])(?:[a-z0-9\u00a1-\uffff-]{1,63}\.){1,6}[a-z]{2,18}(?:[/?#][^\s<>"“”]*)?(?![@\w])/gi
const NOT_A_SITE = /\.(?:jpe?g|png|gif|pdf|docx?|xlsx?|txt|heic|mp4)$/i

/** The links in a text, each once. */
function linksIn(text: string): Link[] {
  const whole = text.match(WITH_SCHEME) ?? []
  const rest = text.replace(WITH_SCHEME, ' ')
  const bare = (rest.match(BARE) ?? []).filter((one) => !(NOT_A_SITE.test(one) && !one.includes('/')))
  const found = new Map<string, Link>()
  for (const written of [...whole, ...bare].map((one) => one.replace(/[.,;:!?)\]}'’]+$/, ''))) {
    const link = lookAt(written)
    if (link && !found.has(written)) found.set(written, link)
  }
  return [...found.values()].slice(0, 20)
}

const has = (text: string, ...all: RegExp[]) => all.every((one) => one.test(text))

/** What kind of scam it sounds like. Each needs two things together, as one alone is in plenty of real messages. */
const KINDS: { is: string; why: string; sounds: (text: string) => boolean }[] = [
  { is: 'a fake family emergency', why: 'A “new number” or a sudden emergency from family is a common trick. Call them on the number you already have.',
    sounds: (t) => has(t, /\b(?:mom|mum|dad|grandma|grandpa|it'?s me)\b/, /\b(?:new number|(?:lost|broke|dropped|broken) (?:my )?phone|phone (?:is )?(?:broke|broken)|bail|accident|hospital)\b/) },
  { is: 'a gift card scam', why: 'No boss, company or government office is paid in gift cards.',
    sounds: (t) => has(t, /\bgift ?cards?\b/, /\b(?:buy|purchase|pick up|get (?:me|some)|scratch|send|photo|codes?)\b/) },
  { is: 'blackmail that’s almost always made up', why: 'Messages like this go to thousands of people at once. Don’t pay, and don’t answer.',
    sounds: (t) => has(t, /\b(?:recorded|webcam|video of you|hacked your (?:device|phone|computer))\b/, /\b(?:bitcoin|btc|crypto|wallet|pay)\b/) },
  { is: 'a fake toll text', why: 'Real toll bills rarely come as a text with a link. Look the toll up on the website you type yourself.',
    sounds: (t) => has(t, /\b(?:tolls?|e-?zpass|fastrak|sunpass|txtag|toll ?road)\b/, /\b(?:unpaid|outstanding|owed?|overdue|balance|late fees?|penalt\w+|pay|settle)\b/) },
  { is: 'a fake delivery text', why: 'Delivery companies rarely ask for a fee or your address with a link in a text. Look the package up where you ordered it.',
    sounds: (t) => has(t, /\b(?:packages?|parcels?|deliver(?:y|ed|ies)|shipments?|courier|usps|fedex|dhl)\b/, /\b(?:fees?|(?:incomplete|incorrect|invalid|wrong|confirm|update|verify)\b.{0,40}\baddress|address\b.{0,40}\b(?:incomplete|incorrect|invalid|wrong)|customs|on hold|held|suspended|unable to deliver|could ?n[o']t be delivered|cannot be delivered|failed delivery|delivery failed|redeliver\w*)\b/) },
  { is: 'a fake government message', why: 'Government offices write letters. They don’t threaten, or promise a refund, by text or email.',
    sounds: (t) => has(t, /\b(?:irs|tax(?:es)?|social security|medicare|dmv|court|customs|immigration|stimulus)\b/, /\b(?:refund|arrest|warrant|suspended|legal action|lawsuit|final notice|penalt\w+|eligible|claim)\b/) },
  { is: 'a fake invoice or renewal', why: 'You’re meant to call the number to cancel something you never bought. Check your card or bank yourself instead.',
    sounds: (t) => has(t, /\b(?:invoice|renew(?:al|ed|s)?|subscription|geek squad|norton|mcafee|order)\b/, /\b(?:call|contact|dial)\b.{0,80}\d{3}\D{0,3}\d{4}/, /\b(?:charged|debited|cancel|refund|\$ ?\d+)/) },
  { is: 'a fake virus warning', why: 'Apple and Microsoft don’t call, or show a phone number, about a virus.',
    sounds: (t) => has(t, /\b(?:virus(?:es)?|infected|malware|trojan|spyware)\b/, /\b(?:call|support|technician|scan now|remove|download)\b/) },
  { is: 'a fake job offer', why: 'Real employers don’t hire by text, or pay a lot for easy work from home.',
    sounds: (t) => has(t, /\b(?:job|hiring|recruit\w*|part[- ]time|remote work|work from home|position)\b/, /(?:\$ ?\d[\d,]*.{0,20}\b(?:day|daily|hour|week)|\b(?:daily|per day|a day)\b.{0,20}\$ ?\d|\bwhatsapp\b|\btelegram\b)/) },
  { is: 'an investment scam', why: 'Nobody can promise a profit. The profits these sites show are made up, and the money doesn’t come back.',
    sounds: (t) => has(t, /\b(?:invest\w*|crypto|bitcoin|trading|forex)\b/, /\b(?:guaranteed?|profits?|returns?|double|risk[- ]free|mentor|signals?)\b/) },
  { is: 'a fake prize', why: 'You can’t win something you never entered, and a real prize has no fee.',
    sounds: (t) => has(t, /\b(?:winner|you(?:'ve| have)? won|prize|lottery|sweepstakes|reward|selected)\b/, /\b(?:claim|collect|click|fee|free|congratulations)\b/) },
  { is: 'a fake account warning', why: 'These copy real warnings. Open the app, or type the address yourself: a real problem shows there too.',
    sounds: (t) => has(t, /\b(?:account|card|payment|password|apple id|sign[- ]?in|login)\b/, /\b(?:locked|suspended|limited|restricted|on hold|disabled|deactivated|unusual|suspicious|unauthorized|declined|will be closed|verify your)\b/) },
]

/** Signs in the words. Strong: one is enough to stop. */
const SIGNS: { strong: boolean; why: string; seen: (text: string) => boolean }[] = [
  { strong: true, why: 'It asks for a code, a password or a card number. Nobody honest asks for those in a message.',
    seen: (t) => /(?<!n[o']t )(?<!never )\b(?:send|give|tell|share|reply with|text|read|provide|confirm|enter|forward)\b.{0,25}\b(?:codes?|passwords?|pin|ssn|social security number|card number|cvv|bank details)\b/.test(t) },
  { strong: true, why: 'It asks for a kind of payment that’s almost impossible to get back.',
    seen: (t) => /\b(?:gift ?cards?|bitcoin|btc|crypto(?:currency)?|wire transfer|western union|moneygram)\b/.test(t) && /\b(?:send|pay|buy|purchase|transfer|deposit)\b/.test(t) },
  { strong: true, why: 'It tells you to answer first, or to copy the link into your browser. That switches off your phone’s own protection.',
    seen: (t) => /\breply\b.{0,15}\b[y1]\b.{0,80}\b(?:link|exit|re-?open|safari|activate)\b/.test(t) || /\bcopy\b.{0,40}\blink\b.{0,40}\b(?:browser|safari|chrome)\b/.test(t) },
  { strong: true, why: 'It asks you to keep it secret.', seen: (t) => /\b(?:don'?t|do not) tell\b|\bkeep (?:this|it) (?:a secret|secret|between us|confidential|quiet)\b/.test(t) },
  { strong: true, why: 'It wants you to install something that lets someone else control your device.', seen: (t) => /\b(?:anydesk|teamviewer|ultraviewer|screenconnect|remote access)\b/.test(t) },
  { strong: false, why: 'It rushes you. Scammers do that so you don’t stop and check.',
    seen: (t) => /\b(?:immediately|urgent(?:ly)?|right away|act now|asap|final (?:notice|reminder|warning)|last (?:chance|warning)|expires? (?:today|soon)|within \d+ (?:hours?|hrs?|minutes?)|in the next \d+ (?:hours?|minutes?)|by (?:today|tonight))\b/.test(t) },
  { strong: false, why: 'It threatens you with something.', seen: (t) => /\b(?:legal action|arrest(?:ed)?|lawsuit|prosecut\w+|penalt(?:y|ies)|late fees?|will be (?:closed|terminated|suspended|deleted)|credit score)\b/.test(t) },
  { strong: false, why: 'It wants to move you to another app, where there’s nobody to report it to.', seen: (t) => /\b(?:add|message|contact|text|chat|write)\b.{0,30}\b(?:whatsapp|telegram|signal)\b/.test(t) },
  { strong: false, why: 'It doesn’t know your name.', seen: (t) => /\b(?:dear|hello|hi) (?:valued )?(?:customer|user|member|sir|madam|client|account holder)\b/.test(t) },
]

/** "From: PayPal <help@example.top>": a company's name on someone else's address. */
function senderSigns(text: string): string[] {
  const line = /^\s*(?:from|sender)\s*:\s*(.{1,200})$/im.exec(text)?.[1]
  const address = line && /[\w.+-]{1,64}@([\w-]{1,63}(?:\.[\w-]{1,63}){1,6})/.exec(line)
  if (!line || !address) return []
  const host = address[1].toLowerCase()
  const name = line.slice(0, address.index).toLowerCase()
  const spoken = name.replace(/[^a-z0-9]+/g, ' ')
  const brand = BRANDS.find((one) => one.words.some((word) => ` ${spoken} `.includes(` ${word.replace('-', ' ')} `) || spoken.replaceAll(' ', '').includes(word) && word.length >= 6))
  if (brand && !owns(brand, host)) return [`It says it’s from ${brand.name}, but the address ends in ${host}.`]
  if (brand && FREE_MAIL.includes(host)) return [`It says it’s from ${brand.name}, but ${host} is where anyone can get a free address.`]
  const fake = pretends(host)
  return fake ? [`The sender’s address, ${host}, looks like ${fake.brand.name} but isn’t theirs that we know.`] : []
}

export function checkMessage(pasted: string): Result {
  const text = pasted.slice(0, LONGEST).normalize('NFKC')
  const words = text.toLowerCase().replaceAll('’', '\'').replace(/\s+/g, ' ')
  const links = linksIn(text)
  const sender = senderSigns(text)
  const seen = SIGNS.filter((sign) => sign.seen(words))
  const kind = KINDS.find((one) => one.sounds(words))
  const badLink = links.some((link) => link.why.length > 0)
  const why = [...(kind ? [kind.why] : []), ...sender, ...seen.map((sign) => sign.why)]
  const code = /\b(?:code|otp|passcode)\b/.test(words) && /\b\d{4,8}\b/.test(words)

  const strong = seen.some((sign) => sign.strong) || sender.length > 0
  const pretending = links.some((link) => link.why.length > 0 && (pretends(link.host) !== null || link.why[0].includes('@')))
  if (kind && (strong || badLink || seen.length > 0)) return { level: 'scam', title: `This looks like ${kind.is}`, why, links, code }
  if (strong || pretending) return { level: 'scam', title: 'This looks like a scam', why, links, code }
  if (kind) return { level: 'careful', title: `This could be ${kind.is}`, why, links, code }
  if (why.length || badLink) return { level: 'careful', title: 'Be careful with this one', why, links, code }
  return { level: 'unknown', title: 'We can’t tell, so check first', why, links, code }
}
