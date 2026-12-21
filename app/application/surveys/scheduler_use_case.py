from collections import defaultdict
from datetime import datetime

from app.application.surveys.flow_use_case import SurveyFlowService
from app.application.surveys.ports import SurveyDelivery
from app.domain.entities import Pair
from app.logger import setup_logger


class SurveyScheduler:
    def __init__(self, survey_flow: SurveyFlowService):
        self.survey_flow = survey_flow
        self.logger = setup_logger("surveys", "surveys.log")

    async def send_surveys(self, delivery: SurveyDelivery) -> None:
        self.logger.info("📤 Запуск рассылки опросов")
        await self.survey_flow.reset_incomplete()

        today = datetime.now().date()
        pairs = await self.survey_flow.get_ready_pairs_for_today(today)

        by_user: dict[int, list[Pair]] = defaultdict(list)
        for p in pairs:
            if p.subject_id is not None and p.object_id is not None:
                by_user[p.subject_id].append(p)

        for subject, user_pairs in by_user.items():
            try:
                worker = await self.survey_flow.get_worker(subject)
            except Exception as exc:
                self.logger.error("get_worker_by_id: %s. subject: %s.", exc, subject)
                continue

            if not worker or not worker.chat_id:
                self.logger.warning("Не найден chat_id для %s", subject)
                continue

            if any(p.status == "in_progress" for p in user_pairs):
                self.logger.warning("У %s уже есть незавершённый опрос", subject)
                continue

            pair = user_pairs[0]

            try:
                await self.survey_flow.mark_pair_status(pair.id, "in_progress")
                file_id = await self.survey_flow.get_worker_file_id(pair.object_id)
                await delivery.start_pair_survey(int(worker.chat_id), pair, file_id=file_id)
                self.logger.info("Отправлен опрос для %s от %s, id: %s", pair.subject, pair.date, pair.id)
            except Exception as exc:
                self.logger.error("Failed to start pair survey: %s. id: %s", exc, pair.id)
