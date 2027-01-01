// The rules of "Paste it here" (src/data/messageCheck.ts). All messages are made up.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { describe, test } from 'node:test'
import { LONGEST, checkMessage } from '../src/data/messageCheck.ts'

const SCAMS: [string, string][] = [
  ['USPS: Your package is on hold because of an incomplete address. Update it within 24 hours: https://usps-redelivery.top/x', 'a fake delivery text'],
  ['Your parcel could not be delivered. A small customs fee applies. bit.ly/3madeup', 'a fake delivery text'],
  ['E-ZPass: you have an unpaid toll of $6.99. Pay now to avoid late fees https://ezpass.com-pay.xyz', 'a fake toll text'],
  ['Hi Mom, I dropped my phone, this is my new number. Can you send money right away?', 'a fake family emergency'],
  ['Are you at your desk? I need you to buy 5 gift cards for a client and send me the codes. Keep this between us.', 'a gift card scam'],
  ['I recorded you with your webcam. Send $900 in bitcoin to my wallet within 48 hours.', 'blackmail that’s almost always made up'],
  ['IRS final notice: a warrant will be issued for your arrest. Call immediately.', 'a fake government message'],
  ['Dear customer, your Norton subscription renewal of $399.99 was charged. To cancel call 555-010-0199', 'a fake invoice or renewal'],
  ['Your iPhone is infected with 3 viruses! Act now and download the cleaner', 'a fake virus warning'],
  ['We are hiring! Easy remote work, $300 per day. Message our manager on WhatsApp', 'a fake job offer'],
  ['My mentor shows you crypto trading with guaranteed profits. Deposit crypto today', 'an investment scam'],
  ['Congratulations! You have won a prize. Claim it at http://203.0.113.9/win', 'a fake prize'],
  ['Your Netflix account is suspended. Verify your payment: netfliix-billing.com', 'a fake account warning'],
]
const ORDINARY = [
  'Hey, are we still on for dinner tomorrow at 7?',
  'Your package was delivered to the front door.',
  'Reminder: dentist appointment on Tuesday at 10:30. Reply C to confirm.',
  'Happy birthday grandma! See you on Sunday',
  'The groups purchase list is in notes.txt, thanks. I ran 3.5 miles today.',
  'Your order has shipped and arrives Friday.',
  'I updated the document, have a look at https://docs.google.com/document/d/abc',
  'See https://www.example.com/purchase/groups for the schedule.',
]
const link = (text: string) => checkMessage(text).links[0]

describe('The message check', () => {
  for (const [text, kind] of SCAMS) {
    test(`knows ${kind}: ${text.slice(0, 30)}…`, () => {
      const result = checkMessage(text)
      assert.equal(result.title, `This looks like ${kind}`)
      assert.equal(result.level, 'scam')
      assert.ok(result.why.length > 0)
    })
  }

  test('ordinary messages aren’t called a scam, and aren’t called safe', () => {
    for (const text of ORDINARY) assert.deepEqual([checkMessage(text).level, checkMessage(text).title], ['unknown', 'We can’t tell, so check first'], text)
  })

  test('nothing it can say calls anything safe, real or certain', () => {
    const source = readFileSync(new URL('../src/data/messageCheck.ts', import.meta.url), 'utf8').replace(/^\s*\/\/.*$/gm, '')
    for (const word of [/\bis safe\b/i, /looks (?:safe|fine|ok|real)/i, /\bthis is a scam\b/i, /no risk/i]) assert.ok(!word.test(source), String(word))
  })

  test('it has no way to send, save or open anything', () => {
    for (const file of ['data/messageCheck.ts', 'components/badDay/MessageCheck.tsx']) {
      const source = readFileSync(new URL(`../src/${file}`, import.meta.url), 'utf8')
      for (const way of ['fetch(', 'axios', 'services/', 'XMLHttpRequest', 'sendBeacon', 'localStorage', 'sessionStorage', 'window.open', 'location', 'href', '<a ', '<img', 'console.']) assert.ok(!source.includes(way), `${file}: ${way}`)
    }
  })

  test('says where a link really goes', () => {
    assert.match(link('https://paypal.com@login.example.net/x').why[0], /really opens login\.example\.net/)
    assert.equal(link('https://accounts.google.com.sign-in.example.net/a').owner, 'example.net')
    assert.equal(link('http://shop.example.co.uk/a').owner, 'example.co.uk')
    assert.match(link('http://192.0.2.7/login').why[0], /bare number/)
    assert.match(link('see tinyurl.com/abc').why[0], /shortened/)
    assert.match(link('https://раypal.com/').why.join(), /plain English letters/)
    assert.match(link('https://example.com/update.apk').why[0], /program/)
  })

  test('knows look-alikes, and leaves the real ones alone', () => {
    for (const fake of ['paypa1.com', 'arnazon.com', 'micros0ft.com', 'amazom.com', 'paypal.secure-pages.com', 'chase-alerts.com', 'usps.com-track.net', 'secure-wellsfargo.com', 'e-zpass-pay.com', 'fedx-apple.com']) {
      assert.match(link(fake).why.join(), /Theirs is/, fake)
      assert.equal(checkMessage(`look ${fake}`).level, 'scam', fake)
    }
    for (const [real, name] of [['www.paypal.com/x', 'PayPal'], ['https://tools.usps.com/go', 'USPS'], ['smile.amazon.co.uk', 'Amazon'], ['secure.chase.com', 'Chase'], ['https://www.ups.com/track', 'UPS']]) {
      assert.deepEqual([link(real).known, link(real).why], [name, []], real)
    }
    for (const other of ['purchase.example.com', 'startups.example.org', 'pineapple.example.com', 'firstnational.example.com']) assert.deepEqual(link(other).why, [], other)
  })

  test('sees a company’s name on someone else’s address', () => {
    assert.match(checkMessage('From: PayPal Support <help@billing.example.net>\nHello').why.join(), /from PayPal, but the address ends in billing\.example\.net/)
    assert.match(checkMessage('From: "Bank of America" <alerts@gmail.com>\nHello').why.join(), /Bank of America, but the address ends in gmail\.com/)
    assert.deepEqual(checkMessage('From: PayPal <service@paypal.com>\nHello').why, [])
    assert.deepEqual(checkMessage('From: Kim Example <kim@gmail.com>\nHello').why, [])
  })

  test('a real code isn’t a scam by itself, but asking for it is', () => {
    const real = checkMessage('Your verification code is 482913. Don’t share it with anyone.')
    assert.deepEqual([real.level, real.code], ['unknown', true])
    assert.equal(checkMessage('482913 is your code. Never share this code, and don’t give the code to a caller.').level, 'unknown')
    assert.equal(checkMessage('I sent a code to your phone by mistake, can you send me the code 482913?').level, 'scam')
  })

  test('an email address or a file name isn’t a link', () => {
    assert.deepEqual(checkMessage('Write to kim@example.com about photo.jpg and 12.50').links, [])
  })

  test('a very long paste is quick', () => {
    for (const piece of ['a.', 'call ', '$1 ', 'send ', 'reply y ', 'x@', 'From: a', 'address ', 'https://']) {
      const start = performance.now()
      checkMessage(piece.repeat(LONGEST))
      assert.ok(performance.now() - start < 1000, `${piece}: ${Math.round(performance.now() - start)} ms`)
    }
  })
})
