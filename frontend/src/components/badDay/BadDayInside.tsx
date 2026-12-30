import { useState } from 'react'

import type { User } from '../../services/api'
import { ChangePasswordForm } from '../auth/AuthScreens'
import { RecentSignIns } from '../SignIns'
import SignOutOthers from '../SignOutOthers'
import TwoStepSettings from '../TwoStepSettings'
import BadDay from './BadDay'
import NoticedList from './NoticedList'

interface Props {
  user: User
  onUserChange: (user: User) => void
}

function PasswordHere({ user, onUserChange }: Props) {
  const [changed, setChanged] = useState(false)
  if (changed) {
    return (
      <p role="status" className="text-emerald-200">
        Password changed. You’ve been signed out everywhere else.
      </p>
    )
  }
  return (
    <div className="rounded-xl border border-slate-700 bg-slate-900/70 p-5">
      <ChangePasswordForm
        user={user}
        onDone={(updated) => {
          setChanged(true)
          onUserChange(updated)
        }}
      />
    </div>
  )
}

function TwoStepHere({ user, onUserChange }: Props) {
  // As it was when this opened: turning it on shows recovery codes, which have to stay on the page.
  const [wasOn] = useState(Boolean(user.two_step_enabled_at))
  return wasOn ? (
    <p className="text-emerald-200">It’s on for your account.</p>
  ) : (
    <TwoStepSettings user={user} onUserChange={onUserChange} />
  )
}

/** "I think I got hacked", signed in: the Security Hub steps can be done right on the page. */
export default function BadDayInside({ user, onUserChange }: Props) {
  function action(stepId: string) {
    switch (stepId) {
      case 'hub-signout':
      case 'device-hub':
        return <SignOutOthers />
      case 'hub-password':
        return <PasswordHere user={user} onUserChange={onUserChange} />
      case 'hub-signins':
        return <RecentSignIns />
      case 'hub-two-step':
        return <TwoStepHere user={user} onUserChange={onUserChange} />
      default:
        return null
    }
  }

  return (
    <div className="mx-auto max-w-2xl">
      <BadDay here={{ action, start: <NoticedList /> }} />
      <p className="mt-10 border-t border-slate-800 pt-4 text-sm leading-6 text-slate-300">
        What you choose here isn’t saved. If you leave this page, you start again.
      </p>
    </div>
  )
}
