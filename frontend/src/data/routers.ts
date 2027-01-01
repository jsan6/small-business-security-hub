// Steps for the router, by brand. Only each maker's main help page is linked:
// deeper links change often, and a wrong one is worse than none.
// The brands are checked by the server too (Router in backend/app/network_api.py).

export interface RouterSteps {
  /** See the list of connected devices. */
  list: string[]
  block: string[]
  wifi: string[]
  admin: string[]
  update: string[]
  /** WPA2 or WPA3. */
  security: string[]
  guest: string[]
  upnp: string[]
  wps: string[]
  /** Files on a USB drive in the router. */
  sharing: string[]
}

export interface RouterBrand {
  name: string
  /** Found in the maker's name or the router's own name. */
  looksLike?: RegExp
  help?: { label: string; url: string }
  steps?: RouterSteps
}

const GENERAL: RouterSteps = {
  list: [
    'Open the app that came with your router or from your internet company. No app? The sticker on the router usually has an address to open in a browser.',
    'Sign in, and look for “Devices”, “Connected devices” or “Clients”.',
  ],
  block: [
    'Open your router’s app or settings page and find the list of connected devices.',
    'Find this device. Compare the hardware address (your router may call it “MAC address”), because names can be the same.',
    'Choose “Block”, “Pause” or “Deny”.',
  ],
  wifi: [
    'Open your router’s app or settings page and find “Wi-Fi” or “Wireless”.',
    'Choose a new password: four or more unrelated words are strong and easy to type on a TV.',
    'If there’s more than one Wi-Fi name, change the password of each.',
  ],
  admin: [
    'Open your router’s settings page and look for “Administration”, “System” or “Account”.',
    'Change the password for the settings page. It’s not the Wi-Fi password, and it’s often still the one from the factory.',
    'Save it in your password manager.',
  ],
  update: [
    'Open your router’s app or settings page and look for “Firmware”, “Software update” or “Router update”.',
    'Install the update if there is one, and turn on automatic updates if it offers them.',
    'The Wi-Fi goes off for a few minutes while it updates.',
  ],
  security: [
    'Open your router’s app or settings page and find “Wi-Fi” or “Wireless”, then “Security”.',
    'Choose WPA3, or “WPA2/WPA3” if you have older devices. WPA2 alone (often “WPA2-PSK [AES]”) is fine too.',
    'Does it say WEP, WPA or “Open”? Change it. Something very old may not connect any more after that.',
  ],
  guest: [
    'Open your router’s app or settings page and look for “Guest network” or “Guest Wi-Fi”.',
    'Turn it on, and give it a name and password of its own.',
    'Leave off anything that lets guests see your other devices. It’s often called “access to local network”.',
  ],
  upnp: [
    'Open your router’s app or settings page and look for “UPnP”, often under “Advanced”, “NAT” or “Network”.',
    'Turn it off and save.',
    'No such setting? Some routers from internet companies don’t show it. Answer “I don’t know”.',
  ],
  wps: [
    'Open your router’s app or settings page and look for “WPS” or “Wi-Fi Protected Setup”, often under “Wi-Fi” or “Wireless”.',
    'Turn it off. Is there only a choice for the PIN? Turn that off: it’s the part that matters.',
    'No such setting at all? Many newer routers don’t have WPS any more. Then the answer is yes.',
  ],
  sharing: [
    'Look at the back of your router. Is anything plugged into a USB port? If not, you’re done.',
    'Otherwise open its settings page and look for “USB”, “Storage” or “File sharing”.',
    'Turn off what you don’t use, and anything that says “via internet” or “remote access”.',
  ],
}

const NETGEAR: RouterSteps = {
  list: [
    'In the Nighthawk app: tap Device Manager.',
    'Or in a browser: open routerlogin.net, sign in, and choose Attached Devices.',
  ],
  block: [
    'In the Nighthawk app: tap Device Manager, tap the device, then turn on Pause or Block.',
    'Or in a browser: open routerlogin.net and sign in. Choose Advanced, Security, then Access Control. Turn on Access Control, tick the device, choose Block, then Apply.',
    'Compare the hardware address (Netgear calls it “MAC address”), because names can be the same.',
  ],
  wifi: [
    'In the Nighthawk app: tap WiFi Settings, and change the password there.',
    'Or in a browser: open routerlogin.net, sign in, and choose Wireless. The password is called “Password (Network Key)”.',
    'If there’s more than one Wi-Fi name (2.4 GHz, 5 GHz, a guest network), change the password of each. An extender has its own page: change it there too.',
  ],
  admin: [
    'Open routerlogin.net in a browser and sign in.',
    'Choose Advanced, Administration, then Set Password.',
    'Save the new password in your password manager. It’s not the Wi-Fi password.',
  ],
  update: [
    'In the Nighthawk app: open the menu and look for Router Settings, then Check for Updates.',
    'Or in a browser: open routerlogin.net, choose Advanced, Administration, then Router Update or Firmware Update, and Check.',
    'A modem and router in one box may get its updates from your internet company instead.',
  ],
  security: [
    'Open routerlogin.net in a browser, sign in, and choose Wireless.',
    'Under Security Options choose WPA3, or WPA2-PSK [AES]. Do this for each Wi-Fi name, then Apply.',
    'Does it say WEP, WPA or “None”? Change it. Something very old may not connect any more after that.',
  ],
  guest: [
    'In the Nighthawk app: tap Guest WiFi, and turn it on. Or open routerlogin.net and choose Guest Network.',
    'Give it a name and password of its own.',
    'Leave “Allow guests to see each other and access my local network” off.',
  ],
  upnp: [
    'Open routerlogin.net in a browser and sign in.',
    'Choose Advanced, Advanced Setup, then UPnP. On some newer ones it’s Settings, Advanced Settings, then UPnP.',
    'Untick “Turn UPnP On”, then Apply.',
  ],
  wps: [
    'Open routerlogin.net in a browser and sign in.',
    'Choose Advanced, Advanced Setup, then Wireless Settings, and look for “WPS Settings”.',
    'Tick “Disable Router’s PIN”, then Apply. On some models it’s the other way around: untick “Enable Router’s PIN”.',
    'Is it greyed out? It can be while Smart Connect is on. The WPS button keeps working, and that’s fine.',
  ],
  sharing: [
    'Netgear calls it ReadySHARE. Nothing plugged into the router’s USB port? Then you’re done.',
    'Open routerlogin.net in a browser and sign in. Choose Advanced, then USB Storage, then Advanced Settings. On some models it’s under USB Functions, ReadySHARE Storage.',
    'Untick “HTTP (via Internet)” and “FTP (via Internet)”, then Apply.',
    'Don’t use the drive? Choose “Safely Remove USB Device”, then unplug it.',
  ],
}

export const ROUTERS: Record<string, RouterBrand> = {
  netgear: {
    name: 'Netgear', looksLike: /netgear|nighthawk|orbi/i, steps: NETGEAR,
    help: { label: 'Netgear support', url: 'https://www.netgear.com/support/' },
  },
  tplink: { name: 'TP-Link', looksLike: /tp-?link|archer|\bdeco\b/i, help: { label: 'TP-Link support', url: 'https://www.tp-link.com/us/support/' } },
  asus: { name: 'ASUS', looksLike: /\basus/i, help: { label: 'ASUS support', url: 'https://www.asus.com/support/' } },
  linksys: { name: 'Linksys', looksLike: /linksys|velop/i, help: { label: 'Linksys support', url: 'https://support.linksys.com/' } },
  eero: { name: 'eero', looksLike: /\beero\b/i, help: { label: 'eero support', url: 'https://support.eero.com/' } },
  google: { name: 'Google Nest', looksLike: /google|nest wifi/i, help: { label: 'Google Nest support', url: 'https://support.google.com/googlenest' } },
  xfinity: { name: 'Xfinity', looksLike: /xfinity|comcast/i, help: { label: 'Xfinity support', url: 'https://www.xfinity.com/support' } },
  other: { name: 'Another brand' },
  unknown: { name: 'I don’t know' },
}

export function guessRouter(words: (string | null)[]): string | null {
  const text = words.filter(Boolean).join(' ')
  return Object.keys(ROUTERS).find((key) => ROUTERS[key].looksLike?.test(text)) ?? null
}

export const routerSteps = (brand: string | undefined) => ROUTERS[brand ?? '']?.steps ?? GENERAL

/** Steps written for this brand, not the general ones. */
export const hasOwnSteps = (brand: string | undefined) => Boolean(ROUTERS[brand ?? '']?.steps)
