
import asyncio
import logging

from . import expert_review

logger = logging.getLogger(__name__)


def schedule_review(app, settings, owner_id: str, question: str, answer: str) -> None:
    ask = expert_review.model_asker(settings)
    if ask is None:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return

    async def review():
        try:
            await expert_review.run(settings.state_dir, owner_id, question, answer, ask=ask)
        except Exception as exc:
            logger.warning("expert review failed: %s", type(exc).__name__)

    app.state.expert_reviews = getattr(app.state, "expert_reviews", set())
    task = loop.create_task(review())
    app.state.expert_reviews.add(task)
    task.add_done_callback(app.state.expert_reviews.discard)


