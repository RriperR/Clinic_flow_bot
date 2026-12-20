import test from 'node:test'
import assert from 'node:assert/strict'
import { changeAnswer, mergeAttempts, groupResults } from '../src/quizzes/model.ts'

const attempt = {
  id: 1,
  version: 2,
  questions: [{ multiple: false }, { multiple: true }],
  answers: [null, null],
  done: false,
}
test('single choice replaces the first option, multiple choice can be cleared', () => {
  const first = changeAnswer(attempt, 0, 0)
  const next = changeAnswer(changeAnswer(first, 0, 1), 1, 0)
  assert.deepEqual(next.answers, [1, [0]])
  assert.deepEqual(changeAnswer(next, 1, 1).answers, [1, [0, 1]])
  assert.deepEqual(changeAnswer(next, 1, 0).answers, [1, null])
  assert.deepEqual(attempt.answers, [null, null])
})
test('new assignments keep unsaved answers only for matching versions', () => {
  const draft = changeAnswer(attempt, 0, 1)
  const added = { ...attempt, id: 2 }
  assert.deepEqual(mergeAttempts([draft], [added, attempt]), [added, draft])
  for (const updated of [
    { ...attempt, version: 3 },
    { ...attempt, done: true },
  ]) {
    assert.deepEqual(mergeAttempts([draft], [updated]), [updated])
  }
})
test('results use quiz identities and keep server order', () => {
  const rows = [{ quiz: 2 }, { quiz: 1 }, { quiz: 2 }]
  assert.deepEqual(groupResults(rows), [
    [2, [rows[0], rows[2]]],
    [1, [rows[1]]],
  ])
})
