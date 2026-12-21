BEGIN;
INSERT INTO workers (id, full_name, phone, chat_id, is_active, shifts_week, shifts_month,
                     given_week, given_month, replacement_week, replacement_month, manual_week, manual_month)
SELECT i, 'Load '||i, '7000000'||lpad(i::text,4,'0'), (900000+i)::text, true,0,0,0,0,0,0,0,0
FROM generate_series(1,105) i;
INSERT INTO worker_roles SELECT id, 1, CASE WHEN id<=85 THEN 'assistant' ELSE 'doctor' END FROM workers;
INSERT INTO appointments(id,worker_id,branch_id,role,speciality)
SELECT worker_id,worker_id,1,role,'Test' FROM worker_roles;
INSERT INTO admins(chat_id) VALUES ('900001'),('900011'),('900036');
INSERT INTO cabinets(id,name,is_active) VALUES (1,'Source',true),(2,'Стерилизационная',true);
INSERT INTO instruments(id,name,cabinet_id,is_active) SELECT i,'Test '||i,1,true FROM generate_series(1,85) i;
INSERT INTO knowledge_sections(id,title,position,is_active) VALUES(1,'Test',1,true);
INSERT INTO knowledge_manipulations(id,section_id,title,position,is_active) VALUES(1,1,'Test',1,true);
INSERT INTO shifts(id, date, type, doctor_name, assistant_id, assistant_name, scheduled_assistant_name, manual, legacy_doctor_id, legacy_planned_id)
SELECT i+1, current_date-1-i/30, CASE WHEN i%30<15 THEN 'morning' ELSE 'evening' END,
       'Load '||(86+i%15), 1+i%85, 'Load '||(1+i%85), 'Load '||(1+i%85),false,86+i%15,1+i%85
FROM generate_series(0,6299) i;
INSERT INTO shifts(id,date,type,doctor_name,speciality,cabinet,manual,from_schedule)
SELECT 7000+i,current_date+i/20,'morning','Load '||(86+i%20),'Test','1',false,true
FROM generate_series(0,139) i;
INSERT INTO shift_plans(shift_id,doctor_position,assistant_position)
SELECT 7000+i,86+i%20,1+i%85 FROM generate_series(0,139) i;
COMMIT;
