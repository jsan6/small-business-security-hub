// Everything in the pages' code that a person could read, with its place: the
// words in the markup, and every piece of text in the code that isn't a name,
// a class or an address. Comments and imports aren't read by anyone.
import { readFileSync, readdirSync } from 'node:fs'
import ts from 'typescript'

export interface Said {
  place: string
  words: string
}

const QUIET = new Set(['className', 'key', 'id', 'd', 'href', 'type', 'name', 'htmlFor', 'style', 'viewBox', 'autoComplete'])

/** Text with a space in it or a capital at the start: "blocked" alone is the code talking to itself. */
const readable = (words: string) => /[a-z]{2}/i.test(words) && (/\S\s+\S/.test(words) || /^[A-Z][a-z]/.test(words)) && !/^(\/|https?:|#|\.\/)\S*$/.test(words)
const classes = (words: string) => words.trim().split(/\s+/).every((word) => /^[a-z0-9@&*>!-]+([-:[\]()/.,%_#=a-z0-9&>*+~"'-]*)$/.test(word)) && /(^|\s)[a-z@-]+[-:[][\w[]/.test(words)

export function saidIn(file: string, text = readFileSync(file, 'utf8')): Said[] {
  const source = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, file.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS)
  const found: Said[] = []
  const add = (node: ts.Node, words: string) => {
    const flat = words.replace(/\s+/g, ' ').trim()
    if (flat) found.push({ place: `${file}:${source.getLineAndCharacterOfPosition(node.getStart()).line + 1}`, words: flat })
  }
  const visit = (node: ts.Node): void => {
    if (ts.isImportDeclaration(node) || ts.isTypeNode(node) || ts.isInterfaceDeclaration(node) || ts.isTypeAliasDeclaration(node)) return
    if (ts.isJsxAttribute(node) && QUIET.has(node.name.getText())) return
    if (ts.isJsxText(node)) return add(node, node.text)
    if (ts.isTemplateExpression(node)) {
      const whole = [node.head.text, ...node.templateSpans.map((span) => span.literal.text)].join('…')
      if (readable(whole) && !classes(whole.replaceAll('…', ' '))) add(node, whole)
      node.templateSpans.forEach((span) => visit(span.expression))
      return
    }
    if (ts.isStringLiteralLike(node)) {
      if (readable(node.text) && !classes(node.text)) add(node, node.text)
      return
    }
    ts.forEachChild(node, visit)
  }
  visit(source)
  return found
}

export const files = (folder: string, ending: RegExp): string[] =>
  readdirSync(folder, { recursive: true, encoding: 'utf8' }).filter((name) => ending.test(name)).map((name) => `${folder}/${name}`).sort()
