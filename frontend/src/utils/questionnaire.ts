// The client questionnaire as text and as a spreadsheet.

export interface Answer {
  key: string
  question: string
  answer: string
  /** Checked by software, our own people's word, or not known. */
  basis: 'checked' | 'told' | 'unknown'
  /** Something is missing, old or not in place. */
  gap: boolean
}
export interface Questionnaire { made_on: string; answers: Answer[] }

export const BASIS: Record<Answer['basis'], string> = {
  checked: 'Checked by software', told: 'Our own assessment', unknown: 'Not known yet',
}
export const FOOTER = 'These answers say what we know on this date. They aren’t a certificate or an outside audit.'

export function asText({ made_on, answers }: Questionnaire) {
  return [`Security questions and answers, ${made_on}`, ...answers.map((one) => `${one.question}\n${one.answer}`), FOOTER].join('\n\n') + '\n'
}

const cell = (text: string) => `"${text.replaceAll('"', '""')}"`
/** With the mark that makes Excel read it as UTF-8. */
export function asCsv({ made_on, answers }: Questionnaire) {
  const rows = [['Question', 'Answer', 'Based on', 'Date'], ...answers.map((one) => [one.question, one.answer, BASIS[one.basis], made_on]), [FOOTER, '', '', made_on]]
  return '\uFEFF' + rows.map((row) => row.map(cell).join(',')).join('\r\n') + '\r\n'
}
