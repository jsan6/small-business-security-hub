// Pages keep one name in the code and the API. This is what people read, in the menu and everywhere else (docs/voice.md).
export const PAGE_NAMES: Record<string, string> = {
  'Asset Inventory': 'Things you own',
  Devices: 'Device checks',
  'Security Assessments': 'Checklist',
  'Risk Register': 'Risks',
  Remediation: 'To do',
  'Audit Log': 'Audit log',
}

export const pageName = (page: string) => PAGE_NAMES[page] ?? page
