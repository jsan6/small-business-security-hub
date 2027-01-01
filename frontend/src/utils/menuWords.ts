// Pages keep one name in the code and the API. This is what a household reads instead.
export const HOME_PAGE_NAMES: Record<string, string> = {
  'Asset Inventory': 'Things you own',
  Devices: 'Device checks',
  'Security Assessments': 'Checklist',
  'Risk Register': 'Risks',
  Remediation: 'To do',
}

/** A sentence written with the office's names, as a household reads it: with the names in its own menu. */
export function inMenuWords(text: string): string {
  return text
    .replaceAll('Asset Inventory', HOME_PAGE_NAMES['Asset Inventory'])
    .replaceAll('Risk Register', HOME_PAGE_NAMES['Risk Register'])
    .replace(/\b(Devices|Remediation) page\b/g, (_, page: string) => `${HOME_PAGE_NAMES[page]} page`)
    .replace(/\bOpen Devices\b/g, `Open ${HOME_PAGE_NAMES.Devices}`)
}
