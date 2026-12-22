-- Only invoked explicitly, writes a private local report with the original labels.
SELECT 'Смена' AS "Раздел", id, date AS "Дата", type AS "Смена", cabinet AS "Кабинет", doctor_name AS "Врач или автор", scheduled_assistant_name AS "План или получатель", assistant_name AS "Факт",
       concat_ws(', ', CASE WHEN legacy_doctor_id IS NULL AND lower(btrim(coalesce(doctor_name,''))) <> 'стерилизационная' THEN 'врач' END,
                       CASE WHEN legacy_planned_id IS NULL AND nullif(btrim(scheduled_assistant_name),'') IS NOT NULL
                            THEN 'план' END,
                       CASE WHEN assistant_id IS NULL AND nullif(btrim(assistant_name),'') IS NOT NULL
                            THEN 'факт' END) AS "Не определено"
FROM shifts
WHERE NOT EXISTS (SELECT 1 FROM shift_plans WHERE shift_id=shifts.id)
  AND (legacy_doctor_id IS NULL AND lower(btrim(coalesce(doctor_name,''))) <> 'стерилизационная'
       OR (legacy_planned_id IS NULL AND nullif(btrim(scheduled_assistant_name),'') IS NOT NULL)
       OR (assistant_id IS NULL AND nullif(btrim(assistant_name),'') IS NOT NULL))
UNION ALL
SELECT 'Анкета', id, date, NULL, NULL, subject, object, NULL,
       concat_ws(', ', CASE WHEN subject_id IS NULL THEN 'автор' END, CASE WHEN object_id IS NULL THEN 'получатель' END)
FROM pairs WHERE (subject_id IS NULL OR object_id IS NULL) AND id NOT IN (SELECT id FROM clinic_archive.pairs)
UNION ALL
SELECT 'Ответ', id, survey_date, NULL, NULL, subject, object, NULL,
       concat_ws(', ', CASE WHEN subject_id IS NULL THEN 'автор' END, CASE WHEN object_id IS NULL THEN 'получатель' END)
FROM answers WHERE (subject_id IS NULL OR object_id IS NULL) AND id NOT IN (SELECT id FROM clinic_archive.answers)
ORDER BY 3, 2;
