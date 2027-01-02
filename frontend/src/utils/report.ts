import type {
  Asset,
  Assessment,
  AssessmentStatus,
  EvidenceStatus,
  RemediationAction,
  RemediationPriority,
  Risk,
} from '../services/api'

import {
  CATALOGS,
  CUSTOM_CATEGORY,
  categoryForKey,
  type WorkspaceProfile,
} from '../data/controls'

import { latestForProfile } from './assessments'
import { CHANGES_NOTE, changesInShort, scoreLine, type Changes } from './changes'
import { isOpenRisk, riskLevel, riskScore, type RiskLevel } from './risks'

// -----------------------------------------
// Types
// -----------------------------------------

export interface ReportInput {
  assets: Asset[]
  assessments: Assessment[]
  risks: Risk[]
  actions: RemediationAction[]
  today: string // YYYY-MM-DD
  /** Picks the checklist (see data/controls.ts). */
  profile: WorkspaceProfile
}

export interface CategorySummary {
  name: string
  total: number
  inPlace: number
  needsImprovement: number
  notInPlace: number
  notApplicable: number
  notAssessed: number
}

export interface ControlGap {
  key: string
  title: string
  category: string
  status: AssessmentStatus
  evidence: EvidenceStatus
  notes: string | null
  plannedAction: RemediationAction | null
}

export interface RiskEntry {
  risk: Risk
  level: RiskLevel
  openActions: number
}

export interface NextAction {
  title: string
  reason: string
  owner: string | null
  dueDate: string | null
  overdue: boolean
  planned: boolean
}

export interface Report {
  today: string
  /** The words for whoever this workspace is for. */
  controls: {
    total: number
    assessed: number
    /** Without an answer. While there are any, nothing may say that all is well. */
    unanswered: number
    inPlace: number
    attention: number
    /** Of those, how many have no action at all, open or done. */
    unplanned: number
    reviewedEvidence: number
    categories: CategorySummary[]
    gaps: ControlGap[]
  }
  risks: {
    open: RiskEntry[]
    /** Open critical or high risks. */
    highOpen: number
    closed: number
    unplanned: number
  }
  actions: {
    open: RemediationAction[]
    overdue: number
    done: number
  }
  assets: {
    total: number
    high: Asset[]
    byType: [string, number][]
    lost: number
  }
  nextActions: NextAction[]
}

// -----------------------------------------
// Labels
// -----------------------------------------

export const ASSESSMENT_LABELS: Record<AssessmentStatus, string> = {
  in_place: 'In place',
  needs_improvement: 'Needs improvement',
  not_in_place: 'Not in place',
  not_applicable: 'Doesn’t apply',
  not_assessed: 'Not answered',
}

export const EVIDENCE_LABELS: Record<EvidenceStatus, string> = {
  not_provided: 'Not checked',
  customer_reported: 'Own answer',
  reviewed: 'Reviewed',
}

export const RISK_STATUS_LABELS: Record<Risk['status'], string> = {
  open: 'Open',
  in_progress: 'In progress',
  mitigated: 'Dealt with',
  accepted: 'Accepted',
}

export const ACTION_STATUS_LABELS: Record<RemediationAction['status'], string> = {
  todo: 'To do',
  in_progress: 'In progress',
  blocked: 'Blocked',
  done: 'Done',
}

const PRIORITY_RANK: Record<RemediationPriority, number> = {
  high: 0,
  medium: 1,
  low: 2,
}

export function capitalize(value: string) {
  return value.charAt(0).toUpperCase() + value.slice(1)
}

export function formatDate(iso: string) {
  const [year, month, day] = iso.slice(0, 10).split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

// -----------------------------------------
// Building the report
// -----------------------------------------

function isOverdue(action: RemediationAction, today: string) {
  return action.status !== 'done' && !!action.due_date && action.due_date < today
}

/** Overdue first, then priority, then earliest due date. */
function compareActions(today: string) {
  return (a: RemediationAction, b: RemediationAction) => {
    const overdue = Number(isOverdue(b, today)) - Number(isOverdue(a, today))
    if (overdue) return overdue

    const priority = PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority]
    if (priority) return priority

    return (a.due_date ?? '9999-12-31').localeCompare(b.due_date ?? '9999-12-31')
  }
}

export function buildReport({
  assets,
  assessments,
  risks,
  actions,
  today,
  profile,
}: ReportInput): Report {
  const catalog = CATALOGS[profile]
  const latest = latestForProfile(assessments, profile)
  const openActions = actions
    .filter((action) => action.status !== 'done')
    .sort(compareActions(today))

  // Controls: the catalog plus any custom controls that have an assessment.
  const catalogKeys = new Set(catalog.controls.map((control) => control.key))
  const controls = [
    ...catalog.controls.map((control) => ({ key: control.key, title: control.title })),
    ...[...latest.entries()]
      .filter(([key]) => !catalogKeys.has(key))
      .map(([key, assessment]) => ({ key, title: assessment.title })),
  ].map((control) => ({
    ...control,
    category: categoryForKey(control.key, catalog),
    assessment: latest.get(control.key) ?? null,
  }))

  const statusOf = (control: (typeof controls)[number]): AssessmentStatus =>
    control.assessment?.status ?? 'not_assessed'

  const categories: CategorySummary[] = [
    ...catalog.categories.map((category) => category.name),
    CUSTOM_CATEGORY,
  ]
    .map((name) => {
      const inCategory = controls.filter((control) => control.category === name)
      const count = (status: AssessmentStatus) =>
        inCategory.filter((control) => statusOf(control) === status).length

      return {
        name: name === CUSTOM_CATEGORY ? name : name,
        total: inCategory.length,
        inPlace: count('in_place'),
        needsImprovement: count('needs_improvement'),
        notInPlace: count('not_in_place'),
        notApplicable: count('not_applicable'),
        notAssessed: count('not_assessed'),
      }
    })
    .filter((category) => category.total > 0)

  const assessed = controls.filter((control) => statusOf(control) !== 'not_assessed')

  const gaps: ControlGap[] = controls
    .filter((control) => {
      const status = statusOf(control)
      return status === 'not_in_place' || status === 'needs_improvement'
    })
    .map((control) => ({
      key: control.key,
      title: control.title,
      category: control.category,
      status: statusOf(control),
      evidence: control.assessment?.evidence_status ?? 'not_provided',
      notes: control.assessment?.notes ?? null,
      plannedAction:
        openActions.find((action) => action.control_key === control.key) ?? null,
    }))
    .sort((a, b) =>
      a.status === b.status ? a.key.localeCompare(b.key) : a.status === 'not_in_place' ? -1 : 1,
    )

  // Risks
  const openRisks: RiskEntry[] = risks
    .filter(isOpenRisk)
    .map((risk) => ({
      risk,
      level: riskLevel(risk),
      openActions: openActions.filter((action) => action.risk_id === risk.id).length,
    }))
    .sort((a, b) => riskScore(b.risk) - riskScore(a.risk))

  const risksWithAnyAction = new Set(
    actions.map((action) => action.risk_id).filter((id) => id !== null),
  )
  const controlsWithAnyAction = new Set(
    actions.map((action) => action.control_key).filter(Boolean),
  )

  // The next three things to do. Each candidate gets a rank (lower is more urgent):
  //   0 overdue planned action
  //   1 high-priority planned action
  //   2 unplanned critical or high risk, or unplanned control that is not in place
  //   3 medium-priority planned action
  //   4 unplanned medium risk, or unplanned control that needs improvement
  //   5 low-priority planned action
  //   6 unplanned low risk
  // Ties keep their order: planned actions by due date, risks by score.
  const risksById = new Map(risks.map((risk) => [risk.id, risk]))
  const candidates: { rank: number; item: NextAction }[] = []

  const PLANNED_RANK: Record<RemediationPriority, number> = { high: 1, medium: 3, low: 5 }

  for (const action of openActions) {
    const risk = action.risk_id !== null ? risksById.get(action.risk_id) : undefined
    const overdue = isOverdue(action, today)
    const reasons = [
      risk && `For the risk: ${risk.title}`,
      action.control_key && 'From your checklist',
    ].filter(Boolean)

    candidates.push({
      rank: overdue ? 0 : PLANNED_RANK[action.priority],
      item: {
        title: action.title,
        reason: reasons.join(' · ') || `${capitalize(action.priority)} priority`,
        owner: action.owner,
        dueDate: action.due_date,
        overdue,
        planned: true,
      },
    })
  }

  const UNPLANNED_RISK_RANK: Record<RiskLevel, number> = { critical: 2, high: 2, medium: 4, low: 6 }

  for (const entry of openRisks) {
    if (risksWithAnyAction.has(entry.risk.id)) continue

    candidates.push({
      rank: UNPLANNED_RISK_RANK[entry.level],
      item: {
        title: entry.risk.action?.trim() || `Plan a fix for: ${entry.risk.title}`,
        reason: `${capitalize(entry.level)} risk with nothing planned: ${entry.risk.title}`,
        owner: null,
        dueDate: null,
        overdue: false,
        planned: false,
      },
    })
  }

  for (const gap of gaps) {
    if (controlsWithAnyAction.has(gap.key)) continue

    const missing = gap.status === 'not_in_place'

    candidates.push({
      rank: missing ? 2 : 4,
      item: {
        title: `${missing ? 'Put in place' : 'Improve'}: ${gap.title}`,
        reason: `On your checklist this ${missing ? 'isn’t in place' : 'needs improvement'}, and nothing is planned yet`,
        owner: null,
        dueDate: null,
        overdue: false,
        planned: false,
      },
    })
  }

  // Array.prototype.sort is stable, so equal ranks keep insertion order.
  const nextActions = candidates
    .sort((a, b) => a.rank - b.rank)
    .slice(0, 3)
    .map((candidate) => candidate.item)

  // Assets
  // Group types ignoring case and spacing ("Laptop" and "laptop " count
  // together), labelled with the first spelling seen.
  const typeCounts = new Map<string, { label: string; count: number }>()
  for (const asset of assets) {
    const key = asset.asset_type.trim().toLowerCase()
    const entry = typeCounts.get(key)
    if (entry) entry.count += 1
    else typeCounts.set(key, { label: asset.asset_type.trim(), count: 1 })
  }

  return {
    today,
    controls: {
      total: controls.length,
      assessed: assessed.length,
      unanswered: controls.length - assessed.length,
      inPlace: controls.filter((control) => statusOf(control) === 'in_place').length,
      attention: gaps.length,
      unplanned: gaps.filter((gap) => !controlsWithAnyAction.has(gap.key)).length,
      reviewedEvidence: assessed.filter(
        (control) => control.assessment?.evidence_status === 'reviewed',
      ).length,
      categories,
      gaps,
    },
    risks: {
      open: openRisks,
      highOpen: openRisks.filter((entry) => entry.level === 'critical' || entry.level === 'high').length,
      closed: risks.length - openRisks.length,
      unplanned: openRisks.filter((entry) => !risksWithAnyAction.has(entry.risk.id)).length,
    },
    actions: {
      open: openActions,
      overdue: openActions.filter((action) => isOverdue(action, today)).length,
      done: actions.length - openActions.length,
    },
    assets: {
      total: assets.length,
      high: assets
        .filter((asset) => asset.criticality === 'high')
        .sort((a, b) => a.name.localeCompare(b.name)),
      byType: [...typeCounts.values()]
        .map(({ label, count }): [string, number] => [label, count])
        .sort((a, b) => b[1] - a[1]),
      lost: assets.filter((asset) => asset.status === 'lost').length,
    },
    nextActions,
  }
}

/** What the report is, and isn't. */
export function aboutReport() {
  return 'This report sums up what was written down in Security Hub. It isn’t a scan, an audit or a certificate. Nobody else has checked the answers, unless it says “Reviewed”.'
}

/** What the report says when it has no next action to show. */
export function noNextActions({ total, unanswered }: Report['controls']) {
  return unanswered
    ? `Start with the checklist: ${unanswered} of ${total} items have no answer yet, so this report can't say whether there are gaps.`
    : 'There are no open tasks, and no gaps in what’s written down here.'
}

/** What it says when no gap is recorded. */
export function noGaps({ total, unanswered }: Report['controls']) {
  return unanswered
    ? `No gaps are written down, but ${unanswered} of ${total} questions haven’t been answered.`
    : 'Nothing you answered needs improvement or isn’t in place.'
}

// -----------------------------------------
// Markdown export
// -----------------------------------------

function cell(value: string | number | null | undefined) {
  return String(value ?? '—').replace(/\|/g, '\\|').replace(/\s*\n\s*/g, ' ')
}

function table(headers: string[], rows: (string | number | null | undefined)[][]) {
  return [
    `| ${headers.join(' | ')} |`,
    `| ${headers.map(() => '---').join(' | ')} |`,
    ...rows.map((row) => `| ${row.map(cell).join(' | ')} |`),
  ].join('\n')
}

/** It only says three when there are three. */
export const nextHeading = (report: Pick<Report, 'nextActions'>) => report.nextActions.length === 3 ? 'The next three things to do' : 'What to do next'

export function reportToMarkdown(
  report: Report,
  meta: { preparedFor: string; preparedBy: string },
  changes: Changes | null = null,
  details = true,
  /** Checklist codes, such as AC-01. Not at home. */
  codes = true,
) {
  const { controls, risks, actions, assets } = report
  const lines: string[] = []

  lines.push(`# Security report${meta.preparedFor ? `: ${meta.preparedFor}` : ''}`)
  lines.push('')
  lines.push(
    [
      `Prepared ${formatDate(report.today)}`,
      meta.preparedBy && `by ${meta.preparedBy}`,
    ]
      .filter(Boolean)
      .join(' '),
  )
  lines.push('')
  lines.push(
    `> ${aboutReport()}`,
  )
  lines.push('')

  lines.push('## Summary')
  lines.push('')
  lines.push(`- **Checklist answered:** ${controls.assessed} of ${controls.total} (${controls.inPlace} in place, ${controls.attention} need attention)`)
  lines.push(`- **Checked by someone:** ${controls.reviewedEvidence} of ${controls.assessed} answers`)
  lines.push(`- **Open risks:** ${risks.open.length} (${risks.highOpen} high or critical; ${risks.unplanned} without a plan)`)
  lines.push(`- **Tasks to do:** ${actions.open.length} (${actions.overdue} overdue; ${actions.done} completed)`)
  lines.push(`- **Things you own:** ${assets.total} (${assets.high.length} that matter most)`)
  lines.push('')

  if (changes) lines.push(`**Since ${formatDate(changes.since)}:** ${changesInShort(changes)}`, '')

  lines.push(`## ${nextHeading(report)}`)
  lines.push('')
  if (report.nextActions.length === 0) {
    lines.push(noNextActions(controls))
  } else {
    report.nextActions.forEach((item, index) => {
      const details = [
        item.owner ? `Who: ${item.owner}` : item.planned ? 'Who: nobody yet' : 'Not yet planned',
        item.dueDate && `Due ${formatDate(item.dueDate)}${item.overdue ? ' (overdue)' : ''}`,
      ]
        .filter(Boolean)
        .join(' · ')
      lines.push(`${index + 1}. **${item.title}**  `)
      lines.push(`   ${item.reason}. ${details}.`)
    })
  }
  lines.push('')

  // Like the printed one: the first part says it all, and the rest is for who wants it.
  if (!details) return lines.join('\n')
  lines.push('---', '')

  if (changes) {
    const score = scoreLine(changes)
    lines.push(`## What changed since ${formatDate(changes.since)}`, '')
    if (score) lines.push(score, '')
    if (changes.groups.length === 0) lines.push('Nothing was added, answered or finished.', '')
    for (const group of changes.groups) {
      lines.push(`**${group.title} (${group.items.length})**`, '', ...group.items.map((item) => `- ${cell(item)}`), '')
    }
    lines.push(`_${CHANGES_NOTE}_`, '')
  }

  lines.push(`## Your checklist`)
  lines.push('')
  lines.push(
    table(
      ['Category', 'In place', 'Needs improvement', 'Not in place', 'N/A', 'Not answered'],
      controls.categories.map((category) => [
        category.name,
        category.inPlace,
        category.needsImprovement,
        category.notInPlace,
        category.notApplicable,
        category.notAssessed,
      ]),
    ),
  )
  lines.push('')

  if (controls.gaps.length > 0) {
    lines.push('### Gaps')
    lines.push('')
    lines.push(
      table(
        ['Item', 'Status', 'How you know', 'Notes', 'Planned task'],
        controls.gaps.map((gap) => [
          codes ? `${gap.key}: ${gap.title}` : gap.title,
          ASSESSMENT_LABELS[gap.status],
          EVIDENCE_LABELS[gap.evidence],
          gap.notes,
          gap.plannedAction?.title ?? 'None',
        ]),
      ),
    )
    lines.push('')
  } else {
    lines.push(noGaps(controls))
    lines.push('')
  }

  lines.push('## Open risks')
  lines.push('')
  if (risks.open.length === 0) {
    lines.push('No open risks are written down.')
  } else {
    lines.push(
      table(
        ['Risk', 'Level', 'Likelihood', 'Impact', 'Status', 'Open tasks'],
        risks.open.map((entry) => [
          entry.risk.title,
          capitalize(entry.level),
          capitalize(entry.risk.likelihood),
          capitalize(entry.risk.impact),
          RISK_STATUS_LABELS[entry.risk.status],
          entry.openActions,
        ]),
      ),
    )
  }
  lines.push('')
  lines.push(`${risks.closed} ${risks.closed === 1 ? 'risk' : 'risks'} dealt with or accepted.`)
  lines.push('')

  lines.push(`## To do`)
  lines.push('')
  if (actions.open.length === 0) {
    lines.push('Nothing to do right now.')
  } else {
    lines.push(
      table(
        ['Task', 'Who', 'Due', 'Priority', 'Status'],
        actions.open.map((action) => [
          action.title,
          action.owner ?? 'Nobody yet',
          action.due_date
            ? `${formatDate(action.due_date)}${action.due_date < report.today ? ' (overdue)' : ''}`
            : 'No due date',
          capitalize(action.priority),
          ACTION_STATUS_LABELS[action.status],
        ]),
      ),
    )
  }
  lines.push('')

  lines.push(`## Things you own`)
  lines.push('')
  lines.push(
    `${assets.total} on your list${
      assets.byType.length
        ? `: ${assets.byType.map(([type, count]) => `${count} ${type}`).join(', ')}`
        : ''
    }.${assets.lost ? ` ${assets.lost} marked lost.` : ''}`,
  )
  if (assets.high.length > 0) {
    lines.push('')
    lines.push(
      table(
        ['Matters most', 'Type', 'Whose', 'Status'],
        assets.high.map((asset) => [asset.name, asset.asset_type, asset.owner, capitalize(asset.status)]),
      ),
    )
  }
  lines.push('')

  return lines.join('\n')
}
