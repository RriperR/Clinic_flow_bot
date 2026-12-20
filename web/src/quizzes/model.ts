export type Answer = number | number[] | null
export type Attempt = {
  id: number
  version: number
  title: string
  questions: { text: string; options: string[]; multiple: boolean }[]
  answers: Answer[]
  done: boolean
  score: number | null
}
export type Result = {
  id: number
  worker: number
  quiz: number
  name: string
  score: number | null
  total: number
  title: string
}

export function toggle(selected: number[], i: number) {
  return selected.includes(i) ? selected.filter(v => v !== i) : [...selected, i]
}

export function selectedOptions(answer: Answer) {
  return Array.isArray(answer) ? answer : answer === null ? [] : [answer]
}

export function changeAnswer(attempt: Attempt, index: number, option: number): Attempt {
  const { multiple } = attempt.questions[index]
  const selected = toggle(selectedOptions(attempt.answers[index]), option)
  const value = multiple ? (selected.length ? selected : null) : option
  return { ...attempt, answers: attempt.answers.map((answer, i) => (i === index ? value : answer)) }
}

// Assigning another test can change the list. Only keep drafts for the same open version.
export function mergeAttempts(previous: Attempt[], incoming: Attempt[]) {
  const drafts = new Map(previous.map(a => [a.id, a]))
  return incoming.map(a => {
    const draft = drafts.get(a.id)
    return !a.done && draft && !draft.done && draft.version === a.version
      ? { ...a, answers: draft.answers }
      : a
  })
}

export function groupResults(results: Result[]) {
  const groups = new Map<number, Result[]>()
  for (const row of results) {
    const group = groups.get(row.quiz)
    if (group) group.push(row)
    else groups.set(row.quiz, [row])
  }
  return [...groups]
}
