import { expect, test } from '@playwright/test'

async function session(page, team, admin) {
  let journalCalls = 0
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname.slice(5)
    if (path === 'feedback/journal') journalCalls++
    const data = {
      'auth/me': {
        worker_id: 1,
        name: 'Тест',
        can_view_team: team,
        can_manage_roles: admin,
        shifts: [],
        roles: [],
      },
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
      await page.getByText('Роли и права доступа').click()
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
  await page.getByRole('button', { name: 'Статья', exact: true }).click()
  await page.reload()
  await page.getByRole('button', { name: 'Редактировать статью' }).click()
  await expect(page.getByLabel('Название статьи')).toHaveValue('Статья')
  await page.goBack()
  await expect(page.getByRole('button', { name: 'Редактировать статью' })).toBeVisible()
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

test('draft survives reload and preview spends no attempt', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 740 })
  await session(page, true, false)
  const writes = []
  page.on('request', req => {
    if (req.method() === 'POST' && req.url().includes('/api/quizzes')) writes.push(req.url())
  })
  await page.getByText('Мои тесты', { exact: true }).click()
  await page.getByText('Библиотека', { exact: true }).click()
  await page.getByText('+ Создать тест').click()
  await page.getByLabel('Название').fill('Рабочий тест')
  await page.getByLabel('Вопрос', { exact: true }).fill('Что выбрать?')
  await page.getByPlaceholder('Вариант 1').fill('Первый')
  await page.getByPlaceholder('Вариант 2').fill('Второй')
  await page.getByLabel('Верный вариант 2').check()
  await expect(page.getByText('Черновик сохранён в этой вкладке')).toBeVisible()
  await page.reload()
  await expect(page.getByLabel('Название')).toHaveValue('Рабочий тест')
  await page.getByText('Предпросмотр', { exact: true }).click()
  await page.getByLabel('Первый').check()
  await expect(page.getByText('Сдать тест')).toHaveCount(0)
  expect(writes).toEqual([])
  await page.getByText('Вернуться к редактированию').click()
  await expect(page.getByLabel('Верный вариант 2')).toBeChecked()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)
})

test('library edits include version and result filters use IDs', async ({ page }) => {
  await session(page, true, true)
  const quiz = { id: 7, title: 'Инструкция', editable: true, total: 1, archived: false, results: [] }
  const result = id => ({ id, worker: id, score: id === 1 ? 0 : 1, total: 1, name: 'Тёзка' })
  await page.route('**/api/quizzes/results?grouped=true', r =>
    r.fulfill({
      json: [
        quiz,
        { ...quiz, id: 8, editable: false, title: 'Другой тест', results: [result(1), result(2)] },
      ],
    }),
  )
  await page.route('**/api/quizzes/7/template?editing=true', r =>
    r.fulfill({
      json: {
        title: quiz.title,
        version: 'v1',
        questions: [{ text: 'Вопрос', options: ['Да', 'Нет'], correct: [0] }],
      },
    }),
  )
  let edited
  await page.route('**/api/quizzes/7/edit', r => {
    edited = r.request().postDataJSON()
    return r.fulfill({ json: { ok: true } })
  })
  await page.goto('/#/test-library')
  await page.getByText('Изменить', { exact: true }).click()
  await page.getByLabel('Название').fill('Изменение')
  await page.getByText('Сохранить тест').click()
  await expect(page.getByText(/Тест сохранён/)).toBeVisible()
  expect(edited).toMatchObject({ title: 'Изменение', version: 'v1' })
  await page.getByText('Результаты', { exact: true }).click()
  await page.getByRole('combobox', { name: 'Сотрудник', exact: true }).selectOption('1')
  await page.getByRole('combobox', { name: 'Тест', exact: true }).selectOption('8')
  await page.locator('summary').click()
  await expect(page.getByText(/Сдан · 0 из 1/)).toBeVisible()
  await expect(page.getByText(/Сдан · 1 из 1/)).toHaveCount(0)
})

test('knowledge search and chat open source without management privileges', async ({ page }) => {
  await session(page, false, false)
  await page.route('**/api/knowledge', r => r.fulfill({ json: [] }))
  const source = { id: 4, title: 'Протокол' }
  await page.route('**/api/knowledge/search', r =>
    r.fulfill({ json: [{ ...source, excerpt: 'Текст документа' }] }),
  )
  await page.route('**/api/knowledge/articles/4', r =>
    r.fulfill({ json: { ...source, items: [], files: [] } }),
  )
  await page.route('**/api/assistant/chats', r => r.fulfill({ json: [{ id: 'legacy', title: 'Вопрос' }] }))
  await page.route('**/api/assistant/history?chat_id=legacy', r =>
    r.fulfill({ json: [{ question: 'Вопрос', answer: 'Ответ из статьи', sources: [source] }] }),
  )
  await page.goto('/#/knowledge/manage')
  await expect(page).toHaveURL(/#\/knowledge$/)
  await expect(page.getByRole('button', { name: 'Добавить раздел' })).toHaveCount(0)
  await page.getByRole('searchbox').fill('Текст')
  await page.getByText('Искать в тексте и PDF').click()
  await expect(page.getByText('Текст документа')).toBeVisible()
  await page.getByRole('link', { name: 'ИИ-помощник' }).click()
  await expect(page.getByRole('log')).toContainText('Ответ из статьи')
  await page.getByText('Протокол ↗').click()
  await expect(page.getByRole('heading', { name: 'Протокол' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Редактировать статью' })).toHaveCount(0)
  await page.getByText('К диалогу').click()
  await expect(page.getByRole('log')).toContainText('Ответ из статьи')
})

test('searching recipients keeps selections across queries and groups', async ({ page }) => {
  await session(page, true, false)
  await page.route('**/api/staff', r =>
    r.fulfill({
      json: [
        { id: 7, name: 'Анна', roles: ['head_nurse'] },
        { id: 9, name: 'Мария', roles: ['doctor'] },
        { id: 10, name: 'Вера', roles: ['assistant'] },
      ],
    }),
  )
  await page.route('**/api/quizzes/results?grouped=true', r =>
    r.fulfill({ json: [{ id: 2, title: 'Тест', archived: false, results: [], total: 1 }] }),
  )
  await page.route('**/api/quizzes/2/assign', r => r.fulfill({ json: { ok: true } }))
  await page.goto('/#/assign-test')
  await page.getByText('Назначить сотрудникам').click()
  const search = page.getByRole('searchbox')
  await search.fill('Анна')
  await page.getByText('Все ассистенты').click()
  await search.fill('Мари')
  await page.getByText('Мария').click()
  const sent = page.waitForRequest('**/api/quizzes/2/assign')
  await expect(page.getByText('Вне фильтра · 1')).toBeVisible()
  await page.getByRole('button', { name: 'Проверить список · 2' }).click()
  await expect(page.getByText('Анна')).toBeVisible()
  await page.getByRole('button', { name: 'К выбору' }).click()
  await expect(search).toHaveValue('Мари')
  await page.getByRole('button', { name: 'Проверить список · 2' }).click()
  await page.getByRole('button', { name: 'Подтвердить назначение · 2' }).click()
  expect((await sent).postDataJSON().workers).toEqual([7, 9])
})

test('Markdown import, formatting and preview keep safe links and the draft', async ({ page }) => {
  await session(page, true, false)
  await page.route('**/api/knowledge', r => r.fulfill({ json: [{ id: 1, title: 'Памятки', articles: [] }] }))
  await page.goto('/#/knowledge/manage')
  await page.getByRole('button', { name: /Добавить статью в раздел/ }).click()
  const field = page.getByLabel('Текст статьи')
  await page.getByLabel('Импорт Markdown').setInputFiles({
    name: 'file.md',
    mimeType: 'text/markdown',
    buffer: Buffer.from(
      '# Инструкция\n\n## Подготовка\n\n- Важно\n- [Сайт](https://example.org)\n- [Опасно](javascript:alert(1))\n![Нет](https://example.org/x.png)',
    ),
  })
  await expect(page.getByLabel('Название статьи')).toHaveValue('Инструкция')
  await field.evaluate(el => {
    const i = el.value.indexOf('Важно')
    el.setSelectionRange(i, i + 5)
  })
  await page.getByRole('button', { name: 'Жирный' }).click()
  await expect(field).toHaveValue(/\*\*Важно\*\*/)
  await page.getByText('Предпросмотр').click()
  await expect(page.locator('.markdown strong')).toHaveText('Важно')
  await expect(page.locator('.markdown img')).toHaveCount(0)
  await expect(page.locator('.markdown a')).toHaveCount(1)
  await expect(page.getByRole('link', { name: 'Сайт' })).toHaveAttribute('href', 'https://example.org')
  await page.getByText('К редактированию').click()
  await expect(field).toHaveValue(/Подготовка/)
})
test('system status is admin-only and unknown services are not presented as healthy', async ({ page }) => {
  await session(page, true, false)
  await page.goto('/#/admin/status')
  await expect(page).toHaveURL(/#\/home$/)
  await page.route('**/api/auth/me', r =>
    r.fulfill({ json: { name: 'Тест', roles: [], can_view_team: true, can_manage_roles: true, shifts: [] } }),
  )
  await page.route('**/api/admin/status', r =>
    r.fulfill({
      json: { version: 'abcdef', scheduler: false, failed: [], sync: null, host: null, services: null },
    }),
  )
  await page.reload()
  await page.goto('/#/admin/status')
  await expect(page.getByText('Версия · abcdef')).toBeVisible()
  await expect(page.getByText('Нет свежих показателей')).toBeVisible()
  await expect(page.getByText('Проверить', { exact: true })).toBeVisible()
})

test('head nurse can manage a long article on a narrow phone', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 650 })
  await session(page, true, false)
  const title = 'Подготовка кабинета к приёму'
  const items = Array.from({ length: 15 }, (_, id) => ({ id: id + 1, text: 'Инструкция '.repeat(30) }))
  await page.route('**/api/knowledge', r =>
    r.fulfill({
      json: [{ id: 2, title: 'Правила работы в стерилизационной', articles: [{ id: 4, title }] }],
    }),
  )
  await page.route('**/api/knowledge/articles/4', r =>
    r.fulfill({ json: { id: 4, title, items, files: [] } }),
  )
  const button = name => page.getByRole('button', { name })
  await page.goto('/#/knowledge')
  await expect(button('Добавить раздел')).toBeInViewport()
  await expect(button(/Переименовать раздел/)).toBeInViewport()
  await expect(button(/Добавить статью/)).toBeInViewport()
  await button(title).click()
  for (const name of ['Редактировать статью', 'Добавить файл', 'В архив'])
    await expect(button(name)).toBeInViewport()
  await button('Редактировать статью').click()
  await expect(page.getByLabel('Название статьи')).toHaveValue(title)
  await page.evaluate(() => window.scrollTo(0, 1300))
  await expect(page.getByLabel('Название статьи')).not.toBeInViewport()
  await expect(button('Сохранить')).toBeInViewport()
  await expect(button('Предпросмотр')).toBeInViewport()
  await button('Предпросмотр').click()
  await expect(button('К редактированию')).toBeInViewport()
})

test('login retries failed methods and opens the configured bot', async ({ page }) => {
  let ok = false
  await page.route('**/api/**', r => r.fulfill({ status: 401 }))
  await page.route('**/api/auth/methods', r =>
    r.fulfill(ok ? { json: { methods: ['telegram'], bot_username: 'example_bot' } } : { status: 503 }),
  )
  await page.goto('/')
  await expect(page.getByText('Повторить')).toBeVisible()
  ok = true
  await page.getByText('Повторить').click()
  await expect(page.getByText('откройте бота клиники')).toHaveAttribute('href', 'https://t.me/example_bot')
})
test('quiz load failure is distinct from empty and retry keeps the answer', async ({ page }) => {
  await session(page, false, false)
  let loaded = false,
    saved = false
  const questions = Array.from({ length: 12 }, (_, i) => ({
    text: 'Вопрос ' + i,
    options: ['Да', 'Нет'],
    multiple: false,
  }))
  await page.route('**/api/quizzes', r =>
    r.fulfill(
      loaded
        ? {
            json: [
              {
                id: 2,
                version: 1,
                title: 'Проверка',
                questions,
                answers: questions.map(() => null),
                done: false,
              },
            ],
          }
        : { status: 503 },
    ),
  )
  await page.route('**/api/quizzes/2', r => r.fulfill(saved ? { json: { score: null } } : { status: 503 }))
  await page.goto('/#/tests')
  await expect(page.getByText('Не удалось загрузить тесты')).toBeVisible()
  await expect(page.getByText('Вам пока не назначили тесты')).toHaveCount(0)
  loaded = true
  await page.getByText('Повторить').click()
  await page.getByText('Проверка', { exact: false }).first().click()
  await page.getByRole('radio').first().check()
  await expect(page.getByText('Не сохранено')).toBeInViewport()
  await page.evaluate(() => window.scrollTo(0, 1200))
  await expect(page.getByText('Не сохранено')).toBeInViewport()
  saved = true
  await page.getByText('Повторить сохранение').click()
  await expect(page.locator('.attempt-status')).toContainText('Сохранено')
  await expect(page.getByRole('radio').first()).toBeChecked()
})

test('booking reconciles a failed write and separates management from signup', async ({ page }) => {
  await session(page, true, true)
  await page.route('**/api/auth/me', r =>
    r.fulfill({
      json: {
        name: 'Тест',
        roles: ['assistant', 'doctor'],
        can_take_shifts: true,
        can_view_team: true,
        can_manage_roles: true,
        shifts: [],
      },
    }),
  )
  let current = null,
    requests = 0
  await page.route('**/api/shifts', r => {
    if (r.request().method() === 'POST') {
      requests++
      expect(r.request().postDataJSON()).toMatchObject({ action: 'manual', target: 2, branch_id: 2 })
      if (requests === 2) current = { id: 1, name: 'Врач · Гамидова' }
      return r.fulfill({ status: 503 })
    }
    return r.fulfill({
      json: {
        day: '2026-12-27',
        slot: 'morning',
        assistant: true,
        manager: true,
        current,
        free: [],
        branches: [
          { id: 1, name: 'Шамиля' },
          { id: 2, name: 'Гамидова' },
        ],
        doctors: [{ id: 2, name: 'Врач' }],
        rooms: [{ id: 4, name: 'Стерилизационная Шамиля' }],
        slots: [],
      },
    })
  })
  await page.reload()
  await page.getByRole('navigation').getByText('Смены').click()
  await expect(page.getByText('Обновить', { exact: true })).toHaveCount(1)
  await page.getByText('К врачу вручную').click()
  await page.getByLabel('Выбрать врача').selectOption('2')
  await page.getByLabel('Филиал смены').selectOption('2')
  const submit = async () => {
    await page.getByRole('button', { name: 'Записаться', exact: true }).click()
    const dialog = page.getByRole('dialog')
    await expect(dialog).toContainText('Врач · Гамидова')
    await dialog.getByRole('button', { name: 'Записаться' }).click()
  }
  await submit()
  await expect(page.getByText(/Сейчас записи нет/)).toBeInViewport()
  await expect(page.getByLabel('Филиал смены')).toHaveValue('2')
  await submit()
  await expect(page.getByText(/Ваша смена/)).toBeVisible()
  await expect(page.getByText('Создать смену', { exact: true })).toHaveCount(0)
  await page.getByText('Управление', { exact: true }).click()
  await expect(page.getByText('Создать смену', { exact: true })).toBeVisible()
  expect(requests).toBe(2)
})

test('knowledge preserves full text results, scroll and question while reading sources', async ({ page }) => {
  await session(page, false, false)
  await page.route('**/api/knowledge', r =>
    r.fulfill({
      json: Array.from({ length: 25 }, (_, id) => ({
        id,
        title: 'Раздел ' + id,
        articles: [{ id: 1, title: 'Памятка ' + id }],
      })),
    }),
  )
  await page.route('**/api/knowledge/articles/1', r =>
    r.fulfill({ json: { id: 1, title: 'Статья', items: [], files: [] } }),
  )
  await page.route('**/api/knowledge/search', r =>
    r.fulfill({ json: [{ id: 1, title: 'Результат', excerpt: 'По тексту' }] }),
  )
  await page.route('**/api/assistant/chats', r => r.fulfill({ json: [{ id: 'legacy', title: 'Вопрос' }] }))
  await page.route('**/api/assistant/history?chat_id=legacy', r =>
    r.fulfill({ json: [{ question: 'Вопрос', answer: 'Ответ', sources: [{ id: 1, title: 'Источник' }] }] }),
  )
  await page.goto('/#/knowledge')
  await page.getByText('Памятка 22').click()
  await page.getByText('К разделам').click()
  await expect(page.getByText('Памятка 22')).toBeInViewport()
  await page.getByRole('searchbox').fill('Документ')
  await page.getByText('Искать в тексте и PDF').click()
  await page.getByText('Результат', { exact: false }).first().click()
  await page.getByText('К разделам').click()
  await expect(page.getByText(/Результат/)).toBeVisible()
  await page.getByText('ИИ-помощник', { exact: true }).click()
  await page.getByLabel('Ваш вопрос').fill('Черновик')
  await page.getByText('Источник ↗').click()
  await page.getByText('К диалогу').click()
  await expect(page.getByLabel('Ваш вопрос')).toHaveValue('Черновик')
  await page.getByRole('link', { name: 'Тесты' }).click()
  await expect(page).toHaveURL(/tests$/)
})

test('employee access links to the correct administrator even for namesakes', async ({ page }) => {
  await session(page, true, true)
  const people = [
    { id: 1, name: 'Тёзка', admin: false },
    { id: 2, name: 'Тёзка', admin: true },
  ]
  await page.route('**/api/staff/directory?include_archived=true', r =>
    r.fulfill({ json: people.map(p => ({ ...p, active: true, roles: ['assistant'], jobs: [] })) }),
  )
  await page.route('**/api/admin', r => r.fulfill({ json: { people, branches: [], rooms: [], items: [] } }))
  await page.goto('/#/directory/2/access')
  await page.getByText('Права администратора →').click()
  await expect(page.getByText('Администратор · №2')).toBeVisible()
  await expect(page.getByText(/Без прав администратора/)).toHaveCount(0)
  await page.getByText('К правам сотрудника').click()
  await expect(page).toHaveURL(/directory\/2\/access$/)
})
test('failed custom shift range can be reset on the same screen', async ({ page }) => {
  await session(page, false, false)
  await page.route('**/api/staff/report?start=*', r => r.fulfill({ status: 503 }))
  await page.goto('/#/reports')
  await page.getByText(/Выбрать даты/).click()
  await page.locator('input[name=start]').fill('2026-11-02')
  await page.getByText('Показать', { exact: true }).click()
  await expect(page.getByText(/Ошибка загрузки/)).toBeVisible()
  await page.getByText('Сбросить даты').click()
  await expect(page.getByRole('table')).toBeVisible()
})
test('install hint opens instructions and stays dismissed', async ({ page }) => {
  await session(page, false, false)
  await page.getByText('Установить на телефон').click()
  await expect(page.getByText(/В Safari нажмите/)).toBeVisible()
  await page.getByRole('navigation').getByText('Главная').click()
  await expect(page.getByText('Установить на телефон')).toHaveCount(0)
})

test('instrument previews can be replaced independently', async ({ page }) => {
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
  await page.goto('/#/instruments/1')
  await page.getByLabel('До перемещения').setInputFiles('public/icon-180.png')
  await page.getByLabel('После перемещения').setInputFiles('public/icon-192.png')
  const img = page.getByAltText('Снимок · После перемещения')
  await expect(img).toBeVisible()
  const after = await img.getAttribute('src')
  await page.getByLabel('До перемещения').setInputFiles('public/icon-512.png')
  await expect(img).toHaveAttribute('src', after)
  await expect(page.getByAltText('Снимок · До перемещения')).toHaveJSProperty('naturalWidth', 512)
})

test('assistant starts a clean chat and reopens or deletes just one thread', async ({ page }) => {
  await session(page, false, false)
  let chats = [{ id: 'legacy', title: 'Старый вопрос' }]
  await page.route('**/api/assistant/chats', r => r.fulfill({ json: chats }))
  await page.route('**/api/assistant/history?chat_id=legacy', r =>
    r.fulfill({ json: [{ question: 'Старый вопрос', answer: 'Ответ из истории', sources: [] }] }),
  )
  await page.route('**/api/assistant', r => {
    expect(r.request().postDataJSON().chat_id).toBe('new')
    chats.unshift({ id: 'abc', title: 'Новый вопрос' })
    return r.fulfill({ json: { chat_id: 'abc', answer: '**Ответ**', sources: [] } })
  })
  await page.route('**/api/assistant/clear?chat_id=abc', r => {
    chats = chats.slice(1)
    return r.fulfill({ json: { ok: true } })
  })
  await page.goto('/#/knowledge/chat')
  await expect(page.getByText('Ответ из истории')).toBeVisible()
  await expect(page.getByText('О чате')).toHaveCount(0)
  await page.getByText('Новый чат').click()
  await expect(page.getByText('Ответ из истории')).toHaveCount(0)
  await page.getByLabel('Ваш вопрос').fill('Новый вопрос')
  await page.getByRole('button', { name: 'Отправить' }).click()
  await expect(page.locator('.reply strong')).toHaveText('Ответ')
  await page.getByText('История').click()
  await page.getByText('Старый вопрос').click()
  await expect(page.getByText('Ответ из истории')).toBeVisible()
  await page.getByText('История').click()
  await page.getByRole('button', { name: /Удалить чат «Новый вопрос/ }).click()
  await page.getByRole('dialog').getByText('Удалить', { exact: true }).click()
  await expect(page.getByText('Новый вопрос')).toHaveCount(0)
  await expect(page.getByText('Старый вопрос')).toBeVisible()
})
