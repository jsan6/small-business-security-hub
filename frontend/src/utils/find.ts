/** Whether every word that was typed is somewhere in these texts: “pat phone” finds Pat’s phone. */
export function hasWords(typed: string, ...texts: (string | null | undefined)[]) {
  const plain = (text: string) => text.toLowerCase().replaceAll('’', "'")
  const all = plain(texts.filter(Boolean).join(' '))
  return plain(typed).split(/\s+/).every((word) => all.includes(word))
}
