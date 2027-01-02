// Open doors: what each kind is, and how to close it. Which ones are on the
// list, and which count as risky for which device, is the server's
// (backend/app/network_doors.py).

export interface DoorWords {
  title: string
  /** What it is, and why it matters. */
  what: string
  /** How to close it. */
  close: string[]
}

const UPDATE_OR_REPLACE = 'No such setting? Install the latest update and look again. If it stays open and you can’t turn it off, plan to replace the device.'

export const DOORS: Record<string, DoorWords> = {
  telnet: {
    title: 'Remote sign-in without encryption (Telnet)',
    what: 'An old way to control a device from another one. Nothing about it is encrypted, and it’s how many cameras and routers have been taken over, often with a factory password.',
    close: [
      'Open the device’s settings page or app and look for “Telnet”, often under “Advanced”, “System” or “Remote management”.',
      'Turn it off. You don’t need it for normal use.',
      UPDATE_OR_REPLACE,
    ],
  },
  ftp: {
    title: 'File transfer without encryption (FTP)',
    what: 'An old way to copy files. The password travels readably, so anyone on the same network could pick it up.',
    close: [
      'Open the device’s settings page and look for “FTP”, often under “Sharing”, “Storage” or “USB”.',
      'Turn it off. If you use it, look for “SFTP” or “FTPS” instead.',
      UPDATE_OR_REPLACE,
    ],
  },
  files: {
    title: 'File sharing',
    what: 'Other devices on your network can ask for files here. Fine if you share files on purpose and it asks for a password. Otherwise it’s a way to your files, and one that ransomware uses.',
    close: [
      'On a Mac: System Settings, General, Sharing, then turn off File Sharing.',
      'On a Windows PC: Settings, Network & internet, Advanced network settings, Advanced sharing settings, then turn off File and printer sharing.',
      'On something else: look for “Sharing”, “SMB” or “Samba” in its settings.',
    ],
  },
  video: {
    title: 'A video stream',
    what: 'This is how cameras send their picture. You wouldn’t expect it on this type of device.',
    close: [
      'Is it really a camera? Then change its type under Details, and this counts as normal.',
      'Otherwise look for “RTSP” or “Streaming” in its settings and turn it off.',
      UPDATE_OR_REPLACE,
    ],
  },
  database: {
    title: 'A database',
    what: 'A program that stores data, and that other devices can reach. Some let anyone in without a password. It’s rarely meant to be open to the whole network.',
    close: [
      'Did you or someone else here install it, for example for a website, a smart home or a hobby project? Ask them first.',
      'In that program’s settings, let it listen only to the device itself (“localhost” or “127.0.0.1”), and set a password.',
      'Nobody knows what it is? Look at which apps were installed on the device, and remove what you don’t use.',
    ],
  },
  screen: {
    title: 'Remote control of its screen',
    what: 'Someone who knows the password can use this device from another one. Criminals look for this, because it gives them everything at once.',
    close: [
      'On a Mac: System Settings, General, Sharing, then turn off Screen Sharing and Remote Management.',
      'On a Windows PC: Settings, System, Remote Desktop, then turn it off.',
      'Do you use it? Keep it to your own network, with a strong password, and say it’s open on purpose.',
    ],
  },
  ssh: {
    title: 'Remote sign-in (SSH)',
    what: 'A way to control a device from another one. It’s encrypted, and often on purpose on computers and storage. If you’ve never heard of it, you can turn it off.',
    close: [
      'On a Mac: System Settings, General, Sharing, then turn off Remote Login.',
      'On something else: look for “SSH” in its settings and turn it off.',
      'Do you use it? Then a strong password matters.',
    ],
  },
  settings: {
    title: 'A settings page',
    what: 'Most routers, printers and cameras have one, so you can change their settings in a browser. That’s normal on your own network. What matters is its password.',
    close: [
      'Make sure its password isn’t the one from the factory.',
      'On a router: also check that “Remote management” is off, so the page can’t be reached from the internet. This check only looks from inside your network.',
    ],
  },
  upnp: {
    title: 'Probably automatic setup (UPnP)',
    what: 'TVs, speakers and routers often use this door to find each other, though other programs use it too. On a router, it also lets any device open a door to the internet without asking you.',
    close: [
      'On a router: look for “UPnP” in its settings, often under “Advanced”, and turn it off. Games or video calls may need it; if something stops working, turn it on again.',
      'On other devices there’s usually nothing to do.',
    ],
  },
}

/** Why a check didn't happen, and what to do. */
export const DOOR_PROBLEMS: Record<string, string> = {
  gone: 'Your Mac couldn’t find it, or its address changed during the check. Wake it up or turn it on, then try again.',
  no_answer: 'Your Mac didn’t answer in time. Make sure it’s awake and on your network.',
  not_home: 'Your Mac wasn’t on the network you said is yours, so it didn’t check.',
  offline: 'Your Mac wasn’t connected to your network, so it didn’t check.',
  vpn: 'A VPN is on, so your Mac didn’t check. Turn the VPN off and try again.',
  router_unknown: 'Your Mac couldn’t recognize your router just now, so it didn’t check. Try again in a minute.',
  no_permission: 'macOS didn’t let the checker reach it. On your Mac: System Settings, Privacy & Security, Local Network, then allow Python.',
  moved: 'Your Mac changed networks during the check, so the result was thrown away.',
  doors_too_soon: 'Your Mac checked this device less than an hour ago. Try again later.',
  failed: 'Something went wrong with your Mac’s own connection, so this says nothing about the device. Try again in an hour.',
  not_by_itself: 'Several devices share its address, so a check couldn’t say which one answered.',
}

/** Why this device can't be checked at all. */
export const CANNOT: Record<string, string> = {
  this_mac: 'This is the Mac that does the checking, so it can’t look at itself from the outside.',
  extender: 'Several devices share this one’s address, so a check couldn’t say which one answered.',
  no_mac: 'Choose the Mac that scans first, and turn scanning on there.',
  old_checker: 'The checker on your Mac needs an update before it can do this. The Device checks page has the command.',
  unreadable: 'Its details can’t be read here, so it can’t be checked.',
  behind: 'It’s behind an extender that hides it, so it can’t be checked.',
}
