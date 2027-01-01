// What to take back when someone leaves the business. The keys are the server's too
// (backend/app/leaving.py); tests/leaving.test.ts compares them.

export interface LeavingStep { key: string; title: string; how: string }
export const LEAVING_STEPS: LeavingStep[] = [
  { key: 'email', title: 'Work email', how: 'Change its password, sign it out everywhere, and decide who reads new messages. Do this first: other passwords can be reset through it.' },
  { key: 'files', title: 'Shared files', how: 'Move what they own to someone who stays, then take away their access to shared folders and drives.' },
  { key: 'passwords', title: 'Passwords they knew', how: 'Change every shared password they used, and the Wi-Fi password.' },
  { key: 'codes', title: 'Sign-in codes', how: 'Does a work account send its codes to their phone or email? Change that before they go, or you may be locked out.' },
  { key: 'accounts', title: 'Work accounts', how: 'Close their own sign-ins at the services you use, or hand them to someone else.' },
  { key: 'money', title: 'Bank and payments', how: 'Bank access, company cards, payroll, accounting and online shops.' },
  { key: 'public', title: 'Website and social media', how: 'The domain name, the website, your business listing and social media. Make sure someone who stays is an administrator.' },
  { key: 'remote', title: 'Remote access', how: 'VPN and remote desktop, and work email or files on their own phone and computer.' },
  { key: 'things', title: 'Computers and phones', how: 'Get back computers, phones, drives and security keys. Save what you need before you erase anything.' },
  { key: 'doors', title: 'Keys and alarm codes', how: 'Keys, badges, and the codes for the alarm, the door and the safe.' },
  { key: 'tell', title: 'Tell the others', how: 'Tell colleagues, your bank and suppliers who takes over, so that nobody acts on a message “from” them.' },
]
