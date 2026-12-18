import type { Assessment } from '../services/api'
import { isOtherChecklistKey, type WorkspaceProfile } from '../data/controls'

/** The most recent assessment for each control key (keys upper-cased). */
export function latestByKey(assessments: Assessment[]) {
  const latest = new Map<string, Assessment>()

  for (const assessment of assessments) {
    const key = assessment.control_key.toUpperCase()
    const existing = latest.get(key)

    if (
      !existing ||
      assessment.assessed_at > existing.assessed_at ||
      (assessment.assessed_at === existing.assessed_at &&
        assessment.id > existing.id)
    ) {
      latest.set(key, assessment)
    }
  }

  return latest
}

/**
 * latestByKey, leaving out the other profile's checklist. Those assessments
 * are kept in the database and come back if the workspace switches back.
 */
export function latestForProfile(assessments: Assessment[], profile: WorkspaceProfile) {
  const latest = latestByKey(assessments)
  for (const key of [...latest.keys()]) {
    if (isOtherChecklistKey(key, profile)) latest.delete(key)
  }
  return latest
}
