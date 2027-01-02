import { useEffect, useState, type ReactNode } from 'react'
import { ArrowLeft, RefreshCw, Shield } from 'lucide-react'

import SiteLinks from './SiteLinks'
import { apiErrorMessage, getPrivacyFacts, type PrivacyFacts } from '../services/api'

/*
 * The public privacy page. Every number on it comes from GET /privacy, which
 * reads the server's real settings, so the page can't drift from the code.
 * Anything with no time limit in the code says "until you delete it".
 * docs/privacy.md lists the same facts and what still needs a limit.
 */

const UNTIL_DELETED = 'Until you delete it, or the workspace'

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="border-t border-line pt-6">
      <h2 id={id} className="text-lg font-semibold text-ink">
        {title}
      </h2>
      <div className="mt-3 space-y-3 text-sm leading-6 text-body">{children}</div>
    </section>
  )
}

interface Row {
  what: string
  holds: string
  why: string
  kept: string
}

function rows(facts: PrivacyFacts): Row[] {
  const location = facts.sign_in_location
    ? ', and a rough location (city and country) worked out from the address on this server'
    : ''
  return [
    {
      what: 'Your account',
      holds:
        'Your name, email address, role, and your password stored only as a one-way hash (we can’t read it).',
      why: 'So you can sign in and others in your workspace know who did what.',
      kept: UNTIL_DELETED,
    },
    {
      what: 'Two-step sign-in, if you turn it on',
      holds:
        'The secret your authenticator app shares with us to make its codes, stored encrypted, and your recovery codes as one-way hashes (we can’t read them). Never included in “Download my data”.',
      why: 'So a code from your phone is needed as well as your password.',
      kept: 'Until you turn it off, or your account is deleted',
    },
    {
      what: 'Your workspace',
      holds:
        'Its name and type, the country if you said it, and what you enter: things you own, checklist answers, risks, tasks, domains and settings, plus score history and reminder settings.',
      why: 'This is the product: it’s how Security Hub tracks your security.',
      kept: UNTIL_DELETED,
    },
    {
      what: 'Computers you pair',
      holds:
        'Each computer’s name, model and system version, and its checker’s reports: which checks passed or failed, with a short note on what was found (the report’s details are stored encrypted). From a Mac, also which of 16 well-known apps are on it, such as Chrome or Word, and their versions (stored encrypted). No other app is looked at. Its key is stored only as a hash.',
      why: 'To show each computer’s security, count it in your score, and say when an app may need an update.',
      kept: `The newest ${facts.reports_kept_per_computer} reports per computer; the computer until you remove it`,
    },
    {
      what: 'Phones you add',
      holds: 'Each phone’s name and type, and your answers to its checklist (stored encrypted), with the system version if you typed it.',
      why: 'To show each phone’s security.',
      kept: `The newest ${facts.checks_kept_per_phone} checks per phone; the phone until you remove it`,
    },
    {
      what: 'Online accounts you list',
      holds:
        'What kind each one is, your name for it, the email address it uses, how important it is, and your answers about its two-step sign-in, recovery and, for a phone company, number lock (all stored encrypted). Also whose it is, and when it was added and last looked at. Never a password, PIN, recovery code or security answer. Owners see everyone’s in the same workspace; others see only their own.',
      why: 'To show which accounts need protecting first.',
      kept: 'Until you take it off the list',
    },
    {
      what: 'Leaving checklists (businesses)',
      holds: 'The name of someone who leaves, and which steps an owner did and when (stored encrypted). Also whose account here it is, and when the list was started and finished. Only owners see it.',
      why: 'So that nobody keeps access by accident after they leave.',
      kept: 'Until an owner removes the list, even after the person’s account is gone',
    },
    {
      what: 'Guides you follow',
      holds: 'Which steps you ticked and when (stored encrypted), and the day you want a reminder. Only you see it, not even owners.',
      why: 'So you can stop and carry on later.',
      kept: 'Until you clear it',
    },
    ...(facts.hosted ? [{
      what: 'Someone you let help you, or a home you help',
      holds: 'Whose account helps, when the home said yes, and when they last looked. The home’s owners see the helper’s name and email address. The helper sees the home’s name, its score and the score’s parts, and the title, date and priority of its open to-dos. Nothing else, and every look is in the home’s audit log.',
      why: 'So someone you trust can tell you what to do next.',
      kept: 'Until either of you ends it',
    }] : []),
    ...(facts.breach_alerts ? [{
      what: 'Email addresses you watch for data breaches',
      holds: 'The address, and which breaches it was found in (both stored encrypted), when you agreed, and when it was last checked. Only you see them: owners don’t, not even in the workspace’s download.',
      why: 'To tell you when it appears in a new breach.',
      kept: 'Until you stop watching it',
    }] : []),
    {
      what: 'If you use “I think I got hacked” while signed in',
      holds: 'What you chose, and which steps you did and when (stored encrypted). Only you can see it in Security Hub. The page for people who aren’t signed in keeps nothing.',
      why: 'So you can stop and carry on later, and show your bank or the police what you did.',
      kept: `${facts.bad_day_days} days after your last change, or until you delete it`,
    },
    {
      what: 'Sign-in records',
      holds: `Each sign-in attempt: when, whether it worked, the internet (IP) address, the browser, system and device type${location}.`,
      why: 'So you can spot sign-ins that weren’t you, and to slow down password guessing.',
      kept: `${facts.sign_in_records_days} days, then removed automatically`,
    },
    {
      what: 'Sign-in tries for an email with no account',
      holds:
        'When, the internet (IP) address and the browser. Not what was typed: people sometimes type their password into the email box by mistake.',
      why: 'To spot someone guessing at accounts.',
      kept: `${facts.unknown_sign_in_days} days, then removed automatically`,
    },
    {
      what: 'Being signed in',
      holds: 'One cookie in your browser. The server keeps only a hash of it.',
      why: 'To keep you signed in between pages.',
      kept: `${facts.session_days} days, or until you sign out`,
    },
    {
      what: 'Codes we email you',
      holds: 'When you asked for one, the new address if you’re changing yours, and a scrambled copy that can check a code but not show it. Never the code itself.',
      why: 'To confirm that your email address is yours, and to let you back in if you forget your password.',
      kept: 'Each works for 15 minutes, and is removed within about an hour after that',
    },
    {
      what: 'Your network, if you turn on scanning',
      holds:
        'The devices found on your home or office network: names, makers, models, network and hardware addresses, and names you give them or their users (all stored encrypted). Also each one’s type, your answer, the days it was first and last seen, and which steps you finished. Never your Wi-Fi password, or what anyone does online.',
      why: 'So you can recognize each device and protect it.',
      kept: `${facts.network_device_days} days after a device was last seen, or until you turn scanning off`,
    },
    {
      what: 'About the network itself',
      holds: `Who agreed to scanning and when, what you told us about your router and how many devices you have, how the newest ${facts.network_scans_kept} scans went, and the network score each time it changed (kept for ${facts.network_score_days} days).`,
      why: 'To know what a scan may have missed, and to show how the score moved.',
      kept: 'Until you turn scanning off',
    },
    {
      what: 'Open doors, if you ask for a check',
      holds:
        'For a device on your network, or a server you proved is yours: which doors (ports) on a short list were open, which should be, and a server’s address (all stored encrypted). Also who agreed to the check and when.',
      why: 'To show what others could connect to.',
      kept: 'As long as the device or the domain is kept here',
    },
    {
      what: 'Audit log',
      holds:
        'A record of changes in the workspace: who changed what and when, with the IP address and browser it came from (removed from sign-in entries after ' +
        `${facts.sign_in_records_days} days). Never passwords.`,
      why: 'So owners can see what changed and who changed it.',
      kept: UNTIL_DELETED,
    },
    {
      what: 'Invites and sign-up links',
      holds: 'The invited email address, and who sent it. Links are stored only as hashes.',
      why: 'So people can join.',
      kept: `Usable for ${facts.invite_days} days (invites) or ${facts.signup_link_days} days (sign-up links); the record stays until the workspace is deleted`,
    },
    {
      what: 'Feedback you send',
      holds: 'Your message, which page you were on (without anything after “?” or “#”), your workspace type and when.',
      why: 'So we can fix what isn’t working.',
      kept: 'Until we delete it, or you delete your account',
    },
    {
      what: 'Usage numbers',
      holds:
        'A count of a few actions, such as “a guide was started”: the action and the time, per workspace. Not who did it.',
      why: 'So we know which parts of the product are used.',
      kept: UNTIL_DELETED,
    },
    {
      what: 'How often pages are opened',
      holds: 'The page’s name, the week, and how many times. Not who opened it. “I think I got hacked” and the guides are never counted. Only the owners of your workspace see it.',
      why: 'So an owner sees what gets used at home or at work.',
      kept: '13 weeks, or until an owner switches it off',
    },
    {
      what: 'Email settings',
      holds: 'Whether you want emails, and how often.',
      why: 'To send only the emails you asked for.',
      kept: UNTIL_DELETED,
    },
  ]
}

function Facts({ facts }: { facts: PrivacyFacts }) {
  const backups = facts.backups
  return (
    <>
      <Section id="privacy-what" title="What we keep, why, and for how long">
        {/* Focusable so the table can be scrolled sideways from the keyboard on a phone. */}
        <div
          role="region"
          aria-label="What Security Hub stores (scrolls sideways on small screens)"
          tabIndex={0}
          className="overflow-x-auto rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent-line"
        >
          <table className="w-full min-w-[40rem] text-left text-sm">
            <caption className="sr-only">What Security Hub stores</caption>
            <thead className="text-xs uppercase tracking-wide text-quiet">
              <tr>
                <th scope="col" className="py-2 pr-4 font-semibold">What</th>
                <th scope="col" className="py-2 pr-4 font-semibold">What it holds</th>
                <th scope="col" className="py-2 pr-4 font-semibold">Why</th>
                <th scope="col" className="py-2 font-semibold">How long</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line align-top">
              {rows(facts).map((row) => (
                <tr key={row.what}>
                  <th scope="row" className="py-3 pr-4 font-medium text-ink">{row.what}</th>
                  <td className="py-3 pr-4">{row.holds}</td>
                  <td className="py-3 pr-4">{row.why}</td>
                  <td className="py-3">{row.kept}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          Your browser also remembers a few display choices on your own device, such as which chart you last looked
          at. Those never leave it.
        </p>
      </Section>

      <Section id="privacy-not" title="What we don’t do">
        <ul className="list-disc space-y-1 pl-5">
          <li>No ads.</li>
          <li>We don’t sell your data, or share it for anyone’s marketing.</li>
          <li>No outside trackers or analytics. The usage numbers above are counted in our own database.</li>
        </ul>
      </Section>

      <Section id="privacy-services" title="Outside services">
        <p>Security Hub doesn’t send your data to other companies, with these exceptions:</p>
        <ul className="list-disc space-y-1 pl-5">
          {facts.email_sending ? (
            <li>Email: the security summaries you choose to get go through our email provider, which sees your address and the message.</li>
          ) : (
            <li>Email isn’t switched on here, so nothing is sent by email.</li>
          )}
          {facts.password_breach_check && (
            <li>
              When you set a password, and when you sign in, we check it against{' '}
              <a href="https://haveibeenpwned.com/Passwords" className="text-link underline">
                Have I Been Pwned
              </a>
              ’s list of leaked passwords. Only the first 5 characters of a scrambled version of your password are
              sent, never the password itself, and their reply doesn’t tell them whether it matched.
            </li>
          )}
          {facts.breach_alerts && (
            <li>
              If you ask for breach alerts, the email address you choose is sent to{' '}
              <a href="https://haveibeenpwned.com/Privacy" className="text-link underline">Have I Been Pwned</a> (servers in the
              United States), at most once a day, until you stop it. Nothing says whose it is. Without your yes, no address is sent.
            </li>
          )}
          <li>
            The domain check looks up the domain you type, the way any browser would: it asks the internet’s address
            book (DNS) and connects to that website. If an owner has a verified domain’s certificate watched, our server does
            that by itself: once a week, and every day in the certificate’s last month.
          </li>
          <li>
            If you ask for a door check of your server, we read the small file there that shows it’s yours, then
            connect to a short list of doors. Nothing is sent through them.
          </li>
          {(facts.downloads_maker_list || facts.downloads_weakness_list) && (
            <li>
              {facts.downloads_weakness_list ? 'For the Network page and the app versions of your Macs' : 'For the Network page'}, our server downloads{' '}
              {[
                facts.downloads_maker_list && 'the IEEE’s public list of device makers',
                facts.downloads_weakness_list && 'CISA’s public list of known weaknesses',
              ].filter(Boolean).join(' and ')}
              . Your devices{facts.downloads_weakness_list && ' and apps'} are compared here, and nothing about them is sent.
              {facts.downloads_weakness_list && ' CISA isn’t involved in Security Hub and doesn’t endorse it.'}
            </li>
          )}
          {facts.hosted && <li>The company that runs our server stores the database for us.</li>}
          <li>We plan to add error reporting (Sentry) later. This page will say so before it’s switched on.</li>
        </ul>
      </Section>

      <Section id="privacy-encryption" title="What’s encrypted">
        <p>
          Two-step sign-in secrets, computer reports and app versions, phone checklist answers, domain check results, what a
          network scan finds and which doors are open are encrypted in our database, with a key that’s kept apart from it. A stolen copy of the database or a backup doesn’t show
          them. Someone who controlled the running server could still read them, because the server needs the key.
        </p>
        <p>
          Everything else can be read by whoever holds the database: names, emails, the names and models of
          computers and phones you add, tasks, risks, notes and the audit log. Backups made before encryption was switched on aren’t encrypted.
        </p>
      </Section>

      <Section id="privacy-backups" title="Backups">
        {backups.built_in ? (
          <p>
            We back up the database every day and keep the newest {backups.daily_kept} daily backups, so something
            you delete can stay in a backup for about {backups.daily_kept} days. A few extra backups are also made by
            hand and before upgrades and restores (we keep up to {backups.manual_kept},{' '}
            {backups.before_upgrade_kept} and {backups.before_restore_kept} of those). They’re replaced as new ones
            are made, so occasionally deleted data can stay longer, until those are replaced too. If the database file
            was ever damaged and replaced, the damaged file is kept next to them until someone deletes it by hand.
          </p>
        ) : (
          <p>
            Our database provider keeps its own backups, usually for between 7 and 35 days. Something you delete can
            stay in those backups until they’re replaced.
          </p>
        )}
        <p>Backups are only used to recover from a mistake or a failure, never for anything else.</p>
      </Section>

      <Section id="privacy-delete" title="Getting or deleting your data">
        <ul className="list-disc space-y-1 pl-5">
          <li>
            <strong className="text-ink">Download:</strong> on the Account page, “Download my data” gives you a
            file (JSON) with your data. Owners get the whole workspace.
          </li>
          <li>
            <strong className="text-ink">Delete the workspace:</strong> owners can delete it on the Account page.
            This deletes everything in it, including every account in it, and signs everyone out straight away.
          </li>
          <li>
            <strong className="text-ink">Leave:</strong> anyone else can leave on the Account page. That deletes
            their account, sign-in records and feedback. The workspace keeps its audit log, which still shows what
            they changed.
          </li>
        </ul>
        <p>
          After a deletion we keep only a note that a workspace was deleted, and when. It has no names, emails or
          device details.
        </p>
      </Section>

      <Section id="privacy-contact" title="Questions">
        <p>
          Email{' '}
          {facts.contact_email ? (
            <a href={`mailto:${facts.contact_email}`} className="text-link underline underline-offset-2">
              {facts.contact_email}
            </a>
          ) : (
            <span className="rounded bg-warn-soft px-1.5 py-0.5 text-ink">[contact email to be added]</span>
          )}{' '}
          with any question about your data, or if you can’t delete something yourself.
        </p>
      </Section>
    </>
  )
}

export default function PrivacyPage() {
  const [facts, setFacts] = useState<PrivacyFacts | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    document.title = 'Privacy · Security Hub'
    let active = true
    getPrivacyFacts()
      .then((result) => active && setFacts(result))
      .catch((err) => active && setError(apiErrorMessage(err, 'This page couldn’t load. Try again.')))
    return () => {
      active = false
    }
  }, [attempt])

  return (
    <div className="min-h-screen bg-page px-4 py-10 text-ink">
      <main className="mx-auto max-w-4xl">
        <a href="/" className="inline-flex min-h-11 items-center gap-2 text-sm text-link underline-offset-2 hover:underline">
          <ArrowLeft size={16} aria-hidden="true" />
          Back to Security Hub
        </a>

        <div className="mt-6 flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-accent-soft text-link">
            <Shield size={24} aria-hidden="true" />
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-ink">Privacy</h1>
        </div>
        <p className="mt-3 max-w-3xl text-sm leading-6 text-body">
          What Security Hub keeps about you, why, for how long, and how to delete it. In plain words.
        </p>

        <div className="mt-8 space-y-8">
          {facts ? (
            <Facts facts={facts} />
          ) : error ? (
            <div role="alert" className="space-y-3 text-sm">
              <p>{error}</p>
              <button
                type="button"
                onClick={() => {
                  setError('')
                  setAttempt((n) => n + 1)
                }}
                className="btn btn-quiet btn-small"
              >
                <RefreshCw size={15} aria-hidden="true" />
                Try again
              </button>
            </div>
          ) : (
            <p className="text-sm text-quiet">Loading…</p>
          )}
        </div>
        <p className="mt-10 border-t border-line pt-4 text-sm"><SiteLinks /></p>
      </main>
    </div>
  )
}
