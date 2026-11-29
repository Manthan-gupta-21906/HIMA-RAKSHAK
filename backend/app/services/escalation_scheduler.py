"""Background worker for automatic alert escalation."""

import asyncio
import logging

from sqlalchemy.orm import Session, sessionmaker

from app.repositories.alert_escalation_repository import (
    AlertEscalationRepository,
)

logger = logging.getLogger(__name__)


def check_escalations(
    session_factory: sessionmaker[Session],
) -> int:
    """Run one escalation check using a fresh database session."""
    db = session_factory()
    try:
        repository = AlertEscalationRepository(db)
        return repository.process_due_escalations()
    finally:
        db.close()


async def escalation_worker(
    session_factory: sessionmaker[Session],
    interval_seconds: int = 15,
) -> None:
    """Periodically check whether any operator response deadline has expired."""
    logger.info("HIMA-RAKSHAK escalation worker started.")
    try:
        while True:
            try:
                processed = check_escalations(session_factory)
                if processed:
                    logger.info("Processed %d due alert escalation(s).", processed)
            except Exception:
                logger.exception("Error while checking due alert escalations.")
            await asyncio.sleep(interval_seconds)
    except asyncio.CancelledError:
        logger.info("HIMA-RAKSHAK escalation worker stopped.")
        raise
