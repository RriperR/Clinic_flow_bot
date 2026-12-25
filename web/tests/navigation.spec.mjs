import { expect, test } from '@playwright/test'

async function session(page, team, admin) {
  let journalCalls = 0
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname.slice(5)
    if (path === 'feedback/journal') journalCalls++
    const data = {
      'auth/me': { name: 'Тест', can_view_team: team, can_manage_roles: admin, shifts: [], roles: [] },
      'feedback/count': { count: 0 },
      'feedback/journal': {
        items: [
          {
            id: 1,
            author: 'Автор',
            recipient: 'Коллега',
            responses: [{ question: 'Комментарий', value: 'Всё отлично' }],
          },
        ],
        more: false,
      },
      'staff/report': {
        today: '2026-12-02',
        starts: { week: '2026-11-30', month: '2026-12-01' },
        rows: [],
      },
      staff: [{ id: 2, name: 'Получатель', roles: ['assistant'] }],
      quizzes: [],
      'quizzes/results': [],
    }
    return path in data ? route.fulfill({ json: data[path] }) : route.fulfill({ status: 404 })
  })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Тест', exact: true })).toBeVisible()
  return () => journalCalls
}

test('opening a response keeps the filtered journal intact', async ({ page }) => {
  const calls = await session(page, true, true)
  await page.getByText('Отчёты', { exact: true }).click()
  await page.getByText('Все оценки с авторами').click()
  const panel = page.getByText('Оценки и комментарии')
  await panel.click()
  await expect(page.getByText('Всё отлично')).toBeVisible()
  await panel.click()
  await expect(page.getByText('Всё отлично')).toBeHidden()
  await panel.click()
  await expect(page.getByText('Всё отлично')).toBeVisible()
  expect(calls()).toBe(1)
})

for (const admin of [false, true]) {
  test('assignment from home for ' + (admin ? 'admin' : 'head nurse'), async ({ page }) => {
    await session(page, true, admin)
    await page.getByRole('link', { name: 'Назначить тест' }).click()
    await expect(page.getByText('Выберите сохранённый тест')).toBeVisible()
    const catalog = []
    let saved, assigned
    await page.route('**/api/quizzes/results?grouped=true', route => route.fulfill({ json: catalog }))
    await page.route('**/api/quizzes', route => {
      saved = route.request().postDataJSON()
      catalog.push({ id: 7, title: saved.title, archived: false, total: 1, results: [] })
      return route.fulfill({ json: { ok: true } })
    })
    await page.route('**/api/quizzes/7/assign', route => {
      assigned = route.request().postDataJSON()
      return route.fulfill({ json: { ok: true } })
    })
    await page.getByText('+ Создать тест').click()
    await expect(page.getByText('Получатель')).toHaveCount(0)
    await page.getByLabel('Название').fill('Гигиена')
    await page.getByLabel('Вопрос', { exact: true }).fill('Верно?')
    await page.getByPlaceholder('Вариант 1').fill('Да')
    await page.getByPlaceholder('Вариант 2').fill('Нет')
    await page.getByLabel('Верный вариант 1').check()
    await page.getByText('Сохранить тест').click()
    await expect(page.getByText('Гигиена')).toBeVisible()
    expect(saved).not.toHaveProperty('workers')
    expect(assigned).toBeUndefined()
    await page.reload()
    await page.getByText('Назначить сотрудникам').click()
    await page.getByText('Получатель').click()
    await page.getByRole('button', { name: 'Назначить · 1' }).click()
    await expect(page.getByText('Тест назначен')).toBeVisible()
    expect(assigned).toEqual({ workers: [2] })
  })
}
test('employee has no assignment shortcut or access via hash', async ({ page }) => {
  await session(page, false, false)
  await expect(page.getByText('Назначить тест')).toHaveCount(0)
  await page.goto('/#assign-test')
  await expect(page.getByText('Оценить коллегу')).toBeVisible()
  await expect(page.getByLabel('Название')).toHaveCount(0)
})
