import { expect, test } from '@playwright/test'

async function session(page, team, admin) {
  let journalCalls = 0
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname.slice(5)
    if (path === 'feedback/journal') journalCalls++
    const data = {
      'auth/me': { name: 'Тест', can_view_team: team, can_manage_roles: admin, shifts: [], roles: [] },
      'staff/today': { day: '2026-12-02', required: 0, filled: 0, gaps: [] },
      'quizzes/pending': [],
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
  await page.getByText('Журнал оценок').click()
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

for (const admin of [false, true]) {
  test('employee card and role controls ' + admin, async ({ page }) => {
    await session(page, true, admin)
    const employee = {
      id: 7,
      name: 'Тестовый сотрудник',
      roles: ['doctor', 'assistant'],
      jobs: [],
      active: true,
      self: false,
    }
    await page.route('**/api/staff/directory?include_archived=true', route =>
      route.fulfill({ json: [employee] }),
    )
    await page.route('**/api/staff/schedule-issues', route => route.fulfill({ json: [] }))
    await page.route('**/api/feedback/summary?worker_id=7', route =>
      route.fulfill({ json: { ratings: [], comments: [], history: [] } }),
    )
    await page.getByRole('navigation').getByRole('link', { name: 'Сотрудники' }).click()
    const report = page.waitForRequest('**/api/staff/report?worker_id=7&doctor=true')
    await page.getByText(employee.name).click()
    await report
    await expect(page.getByRole('rowheader', { name: 'По графику' })).toBeVisible()
    await page.getByText('Как ассистент').click()
    await expect(page.getByText('Отдано смен', { exact: true })).toBeVisible()
    await page.route('**/api/quizzes/worker/7', r =>
      r.fulfill({ json: [{ id: 2, title: 'Инструкция', score: 0, total: 3 }] }),
    )
    await page.getByRole('link', { name: 'Тесты', exact: true }).click()
    await expect(page.getByText('Сдан · 0 из 3')).toBeVisible()
    await page.getByRole('link', { name: 'Оценки', exact: true }).click()
    await expect(page.getByText('Пока нет опубликованных ответов.')).toBeVisible()
    const promote = page.getByText('Назначить старшей медсестрой')
    if (admin) {
      await page.route('**/api/staff/7/roles', route => {
        employee.roles = route.request().postDataJSON().roles
        return route.fulfill({ json: employee.roles })
      })
      await page.getByText('Управление доступом').click()
      await promote.click()
      await page.getByRole('dialog').getByText('Назначить', { exact: true }).click()
      await expect(page.getByText('Врач · Старшая медсестра')).toBeVisible()
    } else {
      await expect(promote).toHaveCount(0)
      await page.getByText('Отчёты', { exact: true }).click()
      await expect(page.getByText('Журнал оценок')).toHaveCount(0)
    }
  })
}

test('archive restores the original employee with version check', async ({ page }) => {
  await session(page, true, true)
  const person = { id: 9, version: 3, active: false, roles: ['assistant'], name: 'Тестовая запись', jobs: [] }
  await page.route('**/api/staff/schedule-issues', r => r.fulfill({ json: [] }))
  await page.route('**/api/staff/directory?include_archived=true', r => r.fulfill({ json: [person] }))
  await page.route('**/api/staff/directory/9/toggle?active=true&version=3', r => {
    person.active = true
    person.version++
    return r.fulfill({ json: { ok: true } })
  })
  await page.getByRole('navigation').getByRole('link', { name: 'Сотрудники' }).click()
  await page.getByRole('button', { name: 'Архив · 1' }).click()
  await page.getByText(person.name).click()
  await page.getByText('Восстановить', { exact: true }).click()
  await page.getByRole('dialog').getByText('Восстановить', { exact: true }).click()
  await page.getByRole('button', { name: 'Работают · 1' }).click()
  await expect(page.getByText(person.name)).toBeVisible()
})

test('directory back, forward, reload and unsaved employee edits', async ({ page }) => {
  await session(page, true, true)
  await page.setViewportSize({ width: 320, height: 740 })
  const person = { id: 7, name: 'Тестовая запись', active: true, jobs: [], roles: ['assistant'], version: 1 }
  await page.route('**/api/staff/directory?include_archived=true', r => r.fulfill({ json: [person] }))
  await page.goto('/#directory')
  await page.getByRole('searchbox').fill('Тест')
  await page.getByText(person.name).click()
  await expect(page).toHaveURL(/directory\/7$/)
  await expect(page.getByRole('table')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)
  expect(
    await page
      .getByRole('navigation')
      .locator('a')
      .evaluateAll(links => links.every(el => el.scrollWidth <= el.clientWidth + 1)),
  ).toBe(true)
  await page.getByText('Изменить данные и должности').click()
  const name = page.getByLabel('Фамилия, имя, отчество')
  await name.fill('Новая фамилия')
  await page.goBack()
  await page.getByRole('dialog').getByText('Отмена').click()
  await expect(name).toHaveValue('Новая фамилия')
  await page.getByRole('link', { name: 'Главная', exact: true }).click()
  await page.getByRole('dialog').getByText('Отмена').click()
  await page.goBack()
  await page.getByRole('dialog').getByText('Выйти', { exact: true }).click()
  await expect(page.getByText('Статистика смен')).toBeVisible()
  await page.goBack()
  await expect(page.getByRole('searchbox')).toHaveValue('Тест')
  await page.goForward()
  await page.reload()
  await expect(page.getByText(person.name)).toBeVisible()
})
test('knowledge links and article editing', async ({ page }) => {
  await session(page, true, true)
  await page.route('**/api/knowledge', r =>
    r.fulfill({ json: [{ id: 2, title: 'Раздел', articles: [{ id: 4, title: 'Статья' }] }] }),
  )
  await page.route('**/api/knowledge/archive', r => r.fulfill({ json: [] }))
  await page.route('**/api/knowledge/articles/4', r =>
    r.fulfill({ json: { id: 4, title: 'Статья', items: [], files: [] } }),
  )
  await page.getByRole('link', { name: 'Знания' }).click()
  await page.getByText('Статья', { exact: true }).click()
  await page.reload()
  await page.getByText('Редактировать', { exact: true }).click()
  await expect(page.getByLabel('Название статьи')).toHaveValue('Статья')
  await page.goBack()
  await expect(page.getByText('Редактировать', { exact: true })).toBeVisible()
  await page.goBack()
  await expect(page.getByRole('searchbox')).toBeVisible()
})
test('legacy link and discard guard on quiz creation', async ({ page }) => {
  await session(page, true, true)
  await page.goto('/#assign-test')
  await page.getByText('+ Создать тест').click()
  await page.getByLabel('Название').fill('Черновик')
  await page.getByText('Отменить создание').click()
  await page.getByRole('dialog').getByText('Отмена').click()
  await expect(page.getByLabel('Название')).toHaveValue('Черновик')
  await page.goBack()
  await page.getByRole('dialog').getByText('Выйти', { exact: true }).click()
  await expect(page.getByText('Выберите сохранённый тест')).toBeVisible()
})

test('narrow employee navigation and assigned test deep link', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 })
  await session(page, false, false)
  await page.route('**/api/quizzes', r =>
    r.fulfill({
      json: [
        {
          id: 22,
          title: 'Техника безопасности',
          version: 0,
          answers: [null],
          questions: [{ text: 'Вопрос', options: ['Да', 'Нет'] }],
        },
      ],
    }),
  )
  await page.goto('/#/tests/22')
  await expect(page.getByText('Начать тест')).toBeVisible()
  await expect(page.getByRole('navigation').getByRole('link', { name: 'Знания' })).toHaveAttribute(
    'aria-current',
    'page',
  )
  await expect(page.getByRole('navigation').getByText('Сотрудники')).toHaveCount(0)
  await expect(page.getByRole('link', { name: 'Профиль', exact: true })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)
})

test('instrument photos and survey answers block accidental navigation', async ({ page }) => {
  await session(page, false, false)
  await page.route('**/api/instruments', r =>
    r.fulfill({
      json: {
        items: [
          { id: 1, name: 'Набор', room: 'Кабинет', destinations: [{ id: 3, name: 'Стерилизационная' }] },
        ],
        history: [],
      },
    }),
  )
  await page.route('**/api/feedback', r =>
    r.fulfill({
      json: [
        { id: 2, day: '2026-12-27', colleague: 'Коллега', questions: [{ text: 'Вопрос', rating: true }] },
      ],
    }),
  )
  await page.getByText('Инструменты').click()
  await page.getByText('Набор').click()
  await page
    .getByLabel('До перемещения')
    .setInputFiles({ name: 'sample.png', mimeType: 'image/png', buffer: Buffer.from('test') })
  await page.goBack()
  await page.getByRole('dialog').getByText('Выйти', { exact: true }).click()
  await page.getByRole('navigation').getByText('Главная').click()
  await page.getByText('Оценить коллегу').click()
  await page.getByRole('button', { name: '5', exact: true }).click()
  await page.goBack()
  await page.getByRole('dialog').getByText('Отмена').click()
  await expect(page.getByRole('button', { name: '5', exact: true })).toHaveAttribute('aria-pressed', 'true')
})

test('combined roles see doctor team, open places, signup and assigned tests on a phone', async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 740 })
  await session(page, true, false)
  const day = '2026-12-02'
  await page.route('**/api/auth/me', r =>
    r.fulfill({
      json: {
        name: 'Тест',
        roles: ['head_nurse', 'doctor'],
        can_view_team: true,
        can_take_shifts: true,
        today: day,
        shifts: [
          { id: 1, day, type: 'morning', finished: true, doctor: 'Прошлая смена' },
          { id: 2, day, type: 'evening', team: { planned: 'Сотрудник А', actual: 'Сотрудник Б' } },
          { id: 3, day, type: 'evening', team: { assistant_required: false } },
        ],
      },
    }),
  )
  await page.route('**/api/staff/today', r =>
    r.fulfill({
      json: {
        day,
        required: 2,
        filled: 1,
        gaps: [{ id: 1, branch: 'Шамиля', room: '2 · кресло 2', type: 'morning', target: 'Врач' }],
      },
    }),
  )
  await page.route('**/api/quizzes/pending', r =>
    r.fulfill({ json: [{ id: 5, title: 'Гигиена', started: true }] }),
  )
  await page.reload()
  await page.getByText('Без записи · 1').click()
  await expect(page.getByText(/Шамиля/)).toBeVisible()
  await expect(page.getByText('Прошлая смена')).toHaveCount(0)
  await expect(page.getByText('Ассистент не требуется')).toBeVisible()
  await expect(page.getByText('По графику · Сотрудник А')).toBeVisible()
  await expect(page.getByText('Записан ассистент · Сотрудник Б')).toBeVisible()
  await expect(page.getByText('Записаться на смену')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Продолжить · Гигиена' })).toHaveAttribute('href', '#/tests/5')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)
  await page.getByText('Результаты тестирования').click()
  await expect(page.getByText('Тесты ещё не назначали')).toBeVisible()
  await page.goto('/#/reports/journal')
  await expect(page).toHaveURL(/#\/reports$/)
})

test('journal uses exact employee IDs and an inclusive shift date', async ({ page }) => {
  await session(page, true, true)
  await page.route('**/api/staff/directory?include_archived=true', r =>
    r.fulfill({ json: [1, 2].map(id => ({ id, name: 'Тёзка', active: true })) }),
  )
  await page.goto('/#/reports/journal?recipient=2')
  await expect(page.getByLabel('Кого оценили')).toHaveValue('2')
  await page.getByLabel('Кто оценил').selectOption('1')
  await page.getByLabel('Дата смены с').fill('2026-12-02')
  await page.getByLabel('По включительно').fill('2026-12-02')
  const sent = page.waitForRequest('**/api/feedback/journal')
  await page.getByText('Показать ответы').click()
  expect((await sent).postDataJSON()).toEqual({
    author_id: 1,
    recipient_id: 2,
    start: '2026-12-02',
    end: '2026-12-02',
  })
  await page.getByText('Сбросить фильтры').click()
  await expect(page.getByLabel('Кого оценили')).toHaveValue('')
})
