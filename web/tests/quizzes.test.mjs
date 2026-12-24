import test from 'node:test'
import assert from 'node:assert/strict'
import { changeAnswer, mergeAttempts, pickGroup } from '../src/quizzes/model.ts'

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
test('groups include head nurses as assistants and combined roles once', () => {
  const staff = [
    { id: 1, roles: ['doctor'] },
    { id: 2, roles: ['head_nurse'] },
    { id: 3, roles: ['doctor', 'assistant'] },
    { id: 4, roles: [] },
  ]
  assert.deepEqual(pickGroup(staff, 'doctor'), [1, 3])
  assert.deepEqual(pickGroup(staff, 'assistant'), [2, 3])
  assert.deepEqual(pickGroup(staff, 'all'), [1, 2, 3, 4])
})
