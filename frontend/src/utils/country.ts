// Which country a workspace is in: two letters, or null when nobody said. It's only
// used to hide advice that works in one country. Everything else works anywhere.

// Every country and territory where people live.
const CODES = 'AD AE AF AG AI AL AM AO AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GT GU GW GY HK HN HR HT HU ID IE IL IM IN IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG US UY UZ VA VC VE VG VI VN VU WF WS XK YE YT ZA ZM ZW'.split(' ')

const names = new Intl.DisplayNames(['en'], { type: 'region' })
export const countryName = (code: string) => names.of(code) ?? code

export const COUNTRIES = CODES.map((code) => ({ code, name: countryName(code) })).sort((a, b) => a.name.localeCompare(b.name, 'en'))

// Credit freezes, the Do Not Call list and the big US phone companies work here too.
const LIKE_THE_US = ['US', 'PR', 'GU', 'VI', 'AS', 'MP']
/** Show advice made for the US? Also when nobody said: it's labeled, and hiding it could cost someone. */
export const usAdvice = (country: string | null | undefined) => !country || LIKE_THE_US.includes(country)

/** A first guess from the browser's language, such as "en-GB". It can be changed. */
export function guessCountry(languages: readonly string[]): string | null {
  for (const language of languages) {
    const region = /-([A-Z]{2})$/.exec(language)?.[1]
    if (region && CODES.includes(region)) return region
  }
  return null
}
