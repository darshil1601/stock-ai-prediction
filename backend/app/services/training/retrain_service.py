"""Training triggers and coordination for AI models."""
from __future__ import annotations

import logging
import os
import threading
import time

logger = logging.getLogger(__name__)

_training_mutex = threading.Lock()
_training_active = threading.Event()

# Full-retrain throttling: news events can fire many times per hour, and each
# full retrain pins the CPU for minutes. Allow at most one per cooldown window.
_full_retrain_lock = threading.Lock()
_full_retrain_queued = False
_last_full_retrain_started = 0.0  # time.monotonic(); 0 = never


# The in-memory timestamp above is lost on every restart, so the first check
# after a start reads the real last-training time from model_info instead.
_cooldown_seeded_from_db = False


def _persisted_full_retrain_age_seconds() -> float | None:
    """
    Seconds since the last full retrain, read from model_info: the age of the
    least recently trained symbol. Symbols with no record are ignored (a missing
    model file is handled at startup instead), so one symbol that never logs
    cannot switch the cooldown off. Returns None when nothing is known (no
    records at all, or the DB failed), in which case the cooldown does not apply.
    """
    try:
        import pandas as pd
        from app.database import get_latest_model_info

        now = pd.Timestamp.now(tz="UTC")
        oldest_age: float | None = None
        from app.services.asset_profile import active_symbols

        for symbol in active_symbols():
            info = get_latest_model_info(symbol)
            trained_at = (info or {}).get("last_trained_at")
            if not trained_at:
                continue
            age = (now - pd.to_datetime(trained_at, utc=True)).total_seconds()
            oldest_age = age if oldest_age is None else max(oldest_age, age)
        return oldest_age
    except Exception as exc:
        logger.warning("[retrain_model] Could not read last training time: %s", exc)
        return None


def _full_retrain_cooldown_seconds() -> float:
    try:
        hours = float(os.environ.get("RETRAIN_COOLDOWN_HOURS", "12"))
    except ValueError:
        hours = 12.0
    return max(0.0, hours) * 3600.0


def auto_retrain_enabled() -> bool:
    """Master switch: must be 1/true/yes for any automatic train_all."""
    return os.environ.get("ENABLE_AUTO_RETRAIN", "").lower() in ("1", "true", "yes")


def is_training_active() -> bool:
    return _training_active.is_set()


def wait_for_training(timeout: float = 300.0, poll_interval: float = 1.0) -> bool:
    start = time.monotonic()
    while _training_active.is_set():
        if time.monotonic() - start >= timeout:
            return False
        time.sleep(poll_interval)
    return True


def _run_training_job(label: str, fn) -> None:
    with _training_mutex:
        _training_active.set()
        logger.info("[Training] START %s", label)
        try:
            fn()
            logger.info("[Training] END %s", label)
        finally:
            _training_active.clear()


def check_and_trigger_event_retrain() -> None:
    """
    Checks event_log for impact_level >= 2 AND triggered_retrain = false.
    Triggers retrain for affected symbols without overlapping inference.
    """
    if not auto_retrain_enabled():
        return

    from app.database import fetch_pending_events, mark_event_processed
    from app.services.training.lstm_trainer import train

    events = fetch_pending_events()
    if not events:
        return

    logger.info("[EventHandler] Found %s pending high-impact events.", len(events))
    for ev in events:
        symbol = ev.get("symbol")
        event_id = ev.get("id")
        if not symbol:
            continue

        try:
            _run_training_job(
                f"event:{symbol}",
                lambda sym=symbol: train(sym),
            )
            mark_event_processed(event_id)
        except Exception as exc:
            logger.error("[EventHandler] Event retrain failed for %s: %s", symbol, exc)


def retrain_model(async_start: bool = True, ignore_cooldown: bool = False) -> None:
    """
    Event-driven full retrain. Training is serialized and blocks prediction refreshes.
    ignore_cooldown is for the case where a model file is missing and must be built.
    """
    if not auto_retrain_enabled():
        logger.info("[retrain_model] Skipped - set ENABLE_AUTO_RETRAIN=1")
        return

    if os.environ.get("RETRAIN_ON_EVENTS", "").lower() not in ("1", "true", "yes"):
        logger.info("[retrain_model] Skipped - set RETRAIN_ON_EVENTS=1")
        return

    global _full_retrain_queued, _last_full_retrain_started, _cooldown_seeded_from_db
    with _full_retrain_lock:
        if _full_retrain_queued or _training_active.is_set():
            logger.info("[retrain_model] Skipped - a retrain is already queued or running")
            return
        cooldown = _full_retrain_cooldown_seconds()
        if not ignore_cooldown:
            if not _last_full_retrain_started and not _cooldown_seeded_from_db:
                # Fresh process: recover the last training time so a restart
                # or deploy does not count as "never trained".
                _cooldown_seeded_from_db = True
                age = _persisted_full_retrain_age_seconds()
                if age is not None and age < cooldown:
                    # max() keeps the value truthy even right after boot.
                    _last_full_retrain_started = max(time.monotonic() - age, 1e-9)
            elapsed = time.monotonic() - _last_full_retrain_started
            if _last_full_retrain_started and elapsed < cooldown:
                logger.info(
                    "[retrain_model] Skipped - cooldown active (%.1fh left)",
                    (cooldown - elapsed) / 3600.0,
                )
                return
        _full_retrain_queued = True
        _last_full_retrain_started = time.monotonic()

    def _safe_log(data: dict) -> None:
        # Status logging must never block training (intelligence_logs has NOT NULL columns).
        try:
            from app.database import save_intelligence_log
            save_intelligence_log(data)
        except Exception as log_exc:
            logger.warning("[retrain_model] Could not save intelligence log: %s", log_exc)

    def _run():
        try:
            from app.utils.train_all import train_all_symbols

            _safe_log({
                "message": "[AI-Core] Weekly retrain sequence started.",
                "level": "INFO",
                "type": "retraining",
            })

            _run_training_job("full_retrain", train_all_symbols)

            _safe_log({
                "message": "[AI-Core] Weekly retrain sequence complete. All models updated.",
                "level": "SUCCESS",
                "type": "retraining",
            })
        except Exception as exc:
            logger.error("[retrain_model] Failed: %s", exc, exc_info=True)
        finally:
            global _full_retrain_queued
            with _full_retrain_lock:
                _full_retrain_queued = False

    if async_start:
        threading.Thread(target=_run, daemon=True, name="full-retrain").start()
    else:
        _run()
