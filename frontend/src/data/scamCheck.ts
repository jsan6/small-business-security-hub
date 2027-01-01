// "Is this a scam?": five questions about a message, then what to do.
//
// The rules here, all checked by tests/scamCheck.test.ts:
// - It never says that a message is safe or real: five questions can't know that.
// - The advice is the same whatever was answered: check another way first.
// - Nothing is saved or sent. Pasting the message is a screen of its own (messageCheck.ts).

export const QUESTIONS = {
  money: 'Does it ask for money, gift cards, crypto or a bank transfer?',
  secret: 'Does it ask for a password, a code, or a card or account number?',
  pressure: 'Does it rush you, scare you, or ask you to keep it secret?',
  action: 'Does it want you to open a link or file, call a number, or install something?',
  surprise: 'Did it come out of the blue?',
} as const
export type Question = keyof typeof QUESTIONS

export type Reply = 'yes' | 'no' | 'unsure'
export const REPLIES: Record<Reply, string> = { yes: 'Yes', no: 'No', unsure: 'Not sure' }
export type Replies = Partial<Record<Question, Reply>>

/** Why each one is a warning sign. */
const SIGNS: Record<Question, string> = {
  money: 'It asks for money. Gift cards, crypto and transfers are what scammers want, because they’re hard to get back.',
  secret: 'It asks for something secret. Nobody honest needs your password, or a code that was sent to you.',
  pressure: 'It pushes you. Scammers rush, scare and ask for secrecy so that you don’t stop and check.',
  action: 'It wants you to use its own link, file or phone number, which can lead anywhere.',
  surprise: 'You weren’t expecting it.',
}
/** One of these is enough to treat it as a scam. */
const STRONG: Question[] = ['money', 'secret', 'pressure']

export interface Verdict {
  title: string
  text: string
  signs: string[]
}

export function verdict(replies: Replies): Verdict {
  const asked = Object.keys(QUESTIONS) as Question[]
  const signs = asked.filter((one) => replies[one] === 'yes').map((one) => SIGNS[one])
  if (STRONG.some((one) => replies[one] === 'yes')) {
    return { title: 'Treat it as a scam', text: 'Don’t do what it asks. If it turns out to be real, waiting costs you little.', signs }
  }
  return {
    title: 'We can’t tell, so check first',
    text: signs.length || asked.some((one) => replies[one] === 'unsure')
      ? 'It could be a scam. Don’t do what it asks until you’ve checked another way.'
      : 'None of the usual signs, but some scams have none. Check another way before you do anything important.',
    signs,
  }
}

export const WHAT_TO_DO = [
  'Don’t reply, and don’t use any link, file or phone number in the message.',
  'Contact the person or company another way: a number you already had, the one on the back of your card, or an address you type yourself.',
  'If it seems to be from someone you know, call them. Voices, names and phone numbers can be faked, so hang up and call back on the number you have.',
  'Never read out a code that was sent to you, not even to someone who says they’re from your bank, Apple or Security Hub.',
  'Then report it as junk or spam in the app it came in, and delete it.',
]
