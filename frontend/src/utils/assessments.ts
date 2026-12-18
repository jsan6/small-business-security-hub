import type { Assessment } from '../services/api'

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
