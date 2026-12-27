import { useState } from 'react'
import { QuizAttempt } from './QuizAttempt'
import type { Attempt, Template } from './model'
import { useQuery } from '../hooks/useQuery'
import { State } from '../components/Navigation'

export function SavedPreview({ id }: { id: number }) {
  const { data, failed, reload } = useQuery<Pick<Attempt, 'title' | 'questions'>>(
    'quizzes/' + id + '/preview',
  )
  if (failed) return <State retry={reload}>Предпросмотр недоступен</State>
  return data ? <Preview template={data} /> : <State>Загружаю вопросы…</State>
}

export function Preview({ template }: { template: Template | Pick<Attempt, 'title' | 'questions'> }) {
  const [attempt, set] = useState<Attempt>(() => ({
    id: 0,
    version: 1,
    score: null,
    done: false,
    title: template.title,
    questions: template.questions.map(q => ({
      text: q.text,
      options: q.options,
      multiple: 'multiple' in q ? q.multiple : q.correct.length > 1,
    })),
    answers: template.questions.map(() => null),
  }))
  return (
    <>
      <p>Предпросмотр. Ответы не сохраняются и попытка не расходуется.</p>
      <QuizAttempt preview attempt={attempt} busy={false} saving={false} failed={false} save={a => set(a)} />
    </>
  )
}
