// The credit freeze guide, for the US. Read on the official pages on December 31, 2026:
// - FTC: consumer.ftc.gov/articles/credit-freezes-and-fraud-alerts (free, all three, no effect on the score, lasts until you lift it, under 16)
// - USAGov: usa.gov/credit-freeze (within one business day; lifted within an hour; by mail three business days)
// - Equifax and Experian: their own freeze pages (addresses and phone numbers).
// - TransUnion refuses automated reading. Its address is where the FTC and USAGov send people.
// The same steps are in backend/app/guides.py; tests/guides.test.ts compares them.

export interface Bureau { key: string; name: string; url: string; phone?: string }

export const BUREAUS: Bureau[] = [
  { key: 'equifax', name: 'Equifax', url: 'https://www.equifax.com/personal/credit-report-services/credit-freeze/', phone: '888-298-0045' },
  { key: 'experian', name: 'Experian', url: 'https://www.experian.com/help/credit-freeze/', phone: '888-397-3742' },
  { key: 'transunion', name: 'TransUnion', url: 'https://www.transunion.com/credit-freeze' },
]

export const GOOD_TO_KNOW: [string, string][] = [
  ['What it does', 'Lenders can’t see your credit report, so it’s much harder for a thief to open a loan or card in your name.'],
  ['What it costs', 'Nothing, and it doesn’t change your credit score. They may offer a paid “lock” or membership. You don’t need it.'],
  ['How long it lasts', 'Until you lift it. You can lift it for a few days, for free, when you apply for a loan, a card or an apartment.'],
  ['What it doesn’t stop', 'Someone using a card or account you already have. Keep an eye on those yourself.'],
  ['Children', 'A parent or guardian can freeze the credit of a child under 16. Each company asks for papers.'],
]

export const LIFTING = 'Online or by phone, a freeze is lifted within an hour. Ask the lender which of the three they use: you may only need to lift that one. Give it an end date, and you’re protected again afterwards.'

export const MORE = [
  { name: 'The FTC about credit freezes', url: 'https://consumer.ftc.gov/articles/credit-freezes-and-fraud-alerts' },
  { name: 'USAGov about credit freezes', url: 'https://www.usa.gov/credit-freeze' },
]
