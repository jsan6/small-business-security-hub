import { isOtherChecklistKey, type WorkspaceProfile } from '../data/controls.ts'

/** What this needs of an Assessment (services/api.ts). */
interface Answer { id: number; control_key: string; assessed_at: string }


/** The most recent assessment for each control key (keys upper-cased). */
export function latestByKey<One extends Answer>(assessments: One[]) {
  const latest = new Map<string, One>()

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
export function latestForProfile<One extends Answer>(assessments: One[], profile: WorkspaceProfile) {
  const latest = latestByKey(assessments)
  for (const key of [...latest.keys()]) {
    if (isOtherChecklistKey(key, profile)) latest.delete(key)
  }
  return latest
}
