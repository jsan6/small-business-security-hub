// Doors on a server you proved is yours: what each kind is, and how to close
// it. Which ones are checked is the server's list (backend/app/server_doors.py).

import type { DoorWords } from './networkDoors'

const FIREWALL = 'In your hosting provider’s firewall (or “security group”), allow only the doors that should be open, and block the rest.'

export const SERVER_DOORS: Record<string, DoorWords> = {
  website: {
    title: 'A website',
    what: '443 is the secure one (https). 80 is the old one without encryption: fine if all it does is send visitors on to 443.',
    close: ['Don’t need a website here? Stop the web server.', FIREWALL],
  },
  settings: {
    title: 'A second website or a settings page',
    what: 'Often the control panel of an app or of the server. The whole internet can reach its sign-in page.',
    close: ['Find out what it is: open it in a browser.', FIREWALL, 'Do you need it from outside? Put it behind a VPN, or allow only your own address.'],
  },
  ssh: {
    title: 'Remote sign-in (SSH)',
    what: 'How servers are managed. It’s encrypted, and passwords are tried on it all day long.',
    close: ['Allow only your own address in the firewall, if it doesn’t change much.', 'Sign in with a key, and turn off signing in with a password.', 'If you manage it on purpose this way, say it should be open.'],
  },
  telnet: {
    title: 'Remote sign-in without encryption (Telnet)',
    what: 'Anyone along the way can read the password.',
    close: ['Stop the Telnet service, and use SSH instead.', FIREWALL],
  },
  ftp: {
    title: 'File transfer without encryption (FTP)',
    what: 'The password travels readably over the internet.',
    close: ['Use SFTP instead, which comes with SSH.', 'Then stop the FTP service.', FIREWALL],
  },
  files: {
    title: 'File sharing (SMB)',
    what: 'Made for a local network, never for the internet. It’s one of the ways ransomware gets in.',
    close: [FIREWALL, 'Do people need these files from outside? Use a VPN or a file service.'],
  },
  database: {
    title: 'A database',
    what: 'Your data, one password away from everyone on the internet. Some databases don’t even ask for one.',
    close: ['Let it listen only to the server itself (“localhost” or “127.0.0.1”), or to your own app’s address.', FIREWALL, 'It was open? Change its password, and look for anything that shouldn’t be there.'],
  },
  screen: {
    title: 'Remote control of its screen',
    what: 'Remote Desktop or VNC. Criminals look for these all day, and one weak password gives them everything.',
    close: [FIREWALL, 'Do you use it? Put it behind a VPN, so it’s not on the internet itself.'],
  },
}
