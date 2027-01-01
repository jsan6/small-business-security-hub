// The Online accounts page's API (backend/app/online_accounts.py). You get your own; an owner gets everyone's.
import { api } from './api'

export type TwoStep = 'app' | 'key' | 'text' | 'email' | 'on' | 'no' | 'unknown'
export type YesNo = 'yes' | 'no' | 'unknown'
export type Importance = 'high' | 'normal' | 'low'

/** What you say about an account. Never a password, PIN or code: there's no place for one. */
export interface AccountDetails {
  kind: string
  name: string
  /** The email address it uses. */
  sign_in: string | null
  importance: Importance
  two_step: TwoStep
  recovery: YesNo
  codes_saved: YesNo
  /** Only asked for a phone company. */
  number_lock: YesNo
}

export type OnlineAccount = AccountDetails & {
  id: number
  /** Whose it is. Null: nobody in particular. */
  user_id: number | null
  created_at: string
  reviewed_at: string
  /** Its details are encrypted with a key that isn't here, and are all null. */
  unreadable: boolean
}

export interface AccountsPage {
  accounts: OnlineAccount[]
  people: { id: number; name: string }[]
}

const PATH = '/online-accounts'
export const getOnlineAccounts = () => api.get<AccountsPage>(PATH).then((answer) => answer.data)
export const addOnlineAccount = (account: AccountDetails & { user_id: number | null }) =>
  api.post<OnlineAccount>(PATH, account).then((answer) => answer.data)
export const changeOnlineAccount = (id: number, change: Partial<AccountDetails> & { user_id?: number | null; reviewed?: true }) =>
  api.patch<OnlineAccount>(`${PATH}/${id}`, change).then((answer) => answer.data)
export const removeOnlineAccount = (id: number) => api.delete(`${PATH}/${id}`)
