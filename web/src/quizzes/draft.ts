import type { Template } from './model'
const key = 'clinic.newQuiz'
export function readDraft(worker: number) {
  try {
    const saved = JSON.parse(sessionStorage.getItem(key) ?? 'null')
    if (
      worker &&
      saved?.worker === worker &&
      typeof saved.data?.title === 'string' &&
      Array.isArray(saved.data.questions) &&
      saved.data.questions.length &&
      saved.data.questions.every(
        (q: Template['questions'][number]) =>
          typeof q.text === 'string' &&
          Array.isArray(q.options) &&
          q.options.every(x => typeof x === 'string') &&
          Array.isArray(q.correct),
      )
    )
      return saved.data as Template
  } catch {}
}
export function storeDraft(worker: number, data: Template) {
  try {
    if (!worker) return false
    sessionStorage.setItem(key, JSON.stringify({ worker, data }))
    return true
  } catch {
    return false
  }
}
export function clearDraft() {
  try {
    sessionStorage.removeItem(key)
  } catch {}
}
