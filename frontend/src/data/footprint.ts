// "Remove yourself from people-search sites", for the US.
//
// Read on December 31, 2026: the FTC's article about these sites, Google's help for "Results about you",
// and California's DROP page. The people-search sites themselves refuse automated reading, so there are no
// links to their opt-out pages: only their name and where such a link usually is. Don't add one from memory.
// The same steps are in backend/app/guides.py; tests/guides.test.ts compares them.

export interface FootprintStep { key: string; name: string; what: string; url?: string; link?: string }

export const FIRST: FootprintStep[] = [
  { key: 'google', name: 'Hide it from Google', url: 'https://support.google.com/websearch/answer/12719076', link: 'Google’s page about it',
    what: 'Google can look for your phone number, address and email in its results, and you can ask to take them out. You need a Google Account. The website itself still has them.' },
  { key: 'california', name: 'Live in California? One request for all', url: 'https://privacy.ca.gov/drop/', link: 'California’s DROP page',
    what: 'The state passes one free request on to more than 600 data companies. It can take up to 90 days to see the result.' },
  { key: 'donotcall', name: 'Fewer sales calls', url: 'https://www.donotcall.gov', link: 'The Do Not Call Registry',
    what: 'Put your number on the government’s list. Honest companies follow it. Scammers don’t, so a sales call after that is a warning sign.' },
]

const site = (key: string, name: string): FootprintStep => ({ key, name, what: '' })
export const SITES: FootprintStep[] = [
  site('spokeo', 'Spokeo'), site('whitepages', 'Whitepages'), site('beenverified', 'BeenVerified'), site('intelius', 'Intelius'),
  site('truepeoplesearch', 'TruePeopleSearch'), site('fastpeoplesearch', 'FastPeopleSearch'), site('radaris', 'Radaris'), site('mylife', 'MyLife'), site('nuwber', 'Nuwber'),
]

export const HOW = [
  'Type the site’s own address in your browser. Ads at the top of a search can lead to fakes.',
  'Look at the bottom of the page for words like “Do not sell my info”, “Opt out” or “Remove my info”.',
  'Give as little as you can. They may need to know which record is yours. Opting out is free: never pay, and never send a photo of an ID or your Social Security number for it.',
  'Use a second email address if you have one: some send you mail afterwards.',
]

export const HONEST = 'This doesn’t delete public records, like who owns a house, and a site can list you again. Looking again every six months helps.'
export const ABOUT = { name: 'The FTC about people-search sites', url: 'https://consumer.ftc.gov/articles/what-know-about-people-search-sites-sell-your-information' }
