import { parseProject, type Project } from './schema.ts'

const STORAGE_KEY = 'behind6.project'
const TIMES_KEY = 'behind6.times'

export function loadLocalProject(): Project | null {
  const raw = localStorage.getItem(STORAGE_KEY)
  if (!raw) {
    return null
  }
  try {
    return parseProject(JSON.parse(raw) as unknown)
  } catch {
    return null
  }
}

export function saveLocalProject(project: Project): boolean {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(project))
    return true
  } catch {
    return false
  }
}

export function loadLocalTimes(): Record<string, number[]> {
  const raw = localStorage.getItem(TIMES_KEY)
  if (!raw) {
    return {}
  }
  try {
    const parsed: unknown = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object') {
      return {}
    }
    const result: Record<string, number[]> = {}
    for (const [key, value] of Object.entries(parsed)) {
      if (Array.isArray(value) && value.every((item) => typeof item === 'number')) {
        result[key] = value
      }
    }
    return result
  } catch {
    return {}
  }
}

export function clearPrivateCache(): void {
  try {
    localStorage.removeItem(STORAGE_KEY)
    localStorage.removeItem(TIMES_KEY)
  } catch {
    // Ignore storage access errors while signing out.
  }
}

export function saveLocalTimes(times: Record<string, number[]>): boolean {
  try {
    localStorage.setItem(TIMES_KEY, JSON.stringify(times))
    return true
  } catch {
    return false
  }
}

export function stampRevision(project: Project, revision: number): Project {
  return project.revision === revision ? project : { ...project, revision }
}

export function exportProjectJson(project: Project): string {
  return `${JSON.stringify(project, null, 2)}\n`
}

export function restoreProjectJson(text: string): Project {
  return parseProject(JSON.parse(text) as unknown)
}

export function downloadText(filename: string, text: string, type = 'application/json'): void {
  const blob = new Blob([text], { type })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}
