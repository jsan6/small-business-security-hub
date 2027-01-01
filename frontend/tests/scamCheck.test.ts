// "Is this a scam?" never calls a message safe, whatever was answered.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { QUESTIONS, REPLIES, WHAT_TO_DO, verdict, type Question, type Replies, type Reply } from '../src/data/scamCheck.ts'

const questions = Object.keys(QUESTIONS) as Question[]
const replies = Object.keys(REPLIES) as Reply[]
/** Every way to answer all five. */
const every = Array.from({ length: replies.length ** questions.length }, (_, n) =>
  Object.fromEntries(questions.map((one, i) => [one, replies[Math.floor(n / replies.length ** i) % replies.length]])) as Replies)

test('no mix of answers says that a message is safe, real or fine', () => {
  assert.equal(every.length, 243)
  for (const mix of every) {
    const { title, text, signs } = verdict(mix)
    const all = [title, text, ...signs].join(' ')
    assert.doesNotMatch(all, /\b(is|looks|seems|probably) (safe|real|fine|ok|genuine|legitimate)\b|\bsafe\b|no need to worry/i, JSON.stringify(mix))
    assert.match(all, /check|don’t do/i, JSON.stringify(mix))
  }
})

test('asking for money, for something secret, or pushing is enough on its own', () => {
  for (const mix of every) {
    const strong = mix.money === 'yes' || mix.secret === 'yes' || mix.pressure === 'yes'
    assert.equal(verdict(mix).title === 'Treat it as a scam', strong, JSON.stringify(mix))
  }
})

test('every yes is explained, and nothing else is', () => {
  for (const mix of every) assert.equal(verdict(mix).signs.length, questions.filter((one) => mix[one] === 'yes').length)
})

test('“not sure” isn’t taken for “no”', () => {
  const none = Object.fromEntries(questions.map((one) => [one, 'no'])) as Replies
  assert.match(verdict(none).text, /some scams have none/)
  for (const one of questions) assert.match(verdict({ ...none, [one]: 'unsure' }).text, /could be a scam/)
})

test('the advice has no phone number or link to follow, and says to check another way', () => {
  const text = WHAT_TO_DO.join(' ')
  assert.doesNotMatch(text, /https?:|\d{3}/)
  assert.match(text, /another way/)
  assert.match(text, /Never read out a code/)
})
