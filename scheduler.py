import threading
import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.date import DateTrigger
from apscheduler.jobstores.memory import MemoryJobStore
from apscheduler.executors.pool import ThreadPoolExecutor

from logger import logger
from database import get_db_connection
from automation import execute_schedule


class AutomationScheduler:
    """
    Wraps APScheduler's BackgroundScheduler.

    Jobs are keyed by their CampaignSchedule id (prefixed: "sched_{id}").
    On startup, loads all Pending schedules from DB and re-registers them.
    """

    JOB_PREFIX = "sched_"

    def __init__(self):
        jobstores  = {"default": MemoryJobStore()}
        executors  = {"default": ThreadPoolExecutor(max_workers=5)}
        self._scheduler = BackgroundScheduler(
            jobstores=jobstores,
            executors=executors,
            timezone="Asia/Kolkata"
        )
        self._lock = threading.Lock()

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    def start(self):
        self._scheduler.start()
        logger.info("APScheduler started.")
        self._load_pending_schedules()

    def stop(self):
        self._scheduler.shutdown(wait=False)
        logger.info("APScheduler stopped.")

    # ── Internal: load pending jobs from DB ───────────────────────────────────

    def _load_pending_schedules(self):
        conn = get_db_connection()
        try:
            rows = conn.execute(
                "SELECT id, automation_date, automation_time FROM CampaignSchedules WHERE status='Pending'"
            ).fetchall()
        finally:
            conn.close()

        for row in rows:
            sched_id   = row["id"]
            date_str   = row["automation_date"]
            time_str   = row["automation_time"]
            try:
                run_at = datetime.datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
                self._add_job(sched_id, run_at)
            except ValueError:
                logger.warning(f"Invalid date/time for schedule {sched_id}: {date_str} {time_str}")

    # ── Add / Remove jobs ─────────────────────────────────────────────────────

    def _add_job(self, schedule_id: int, run_at: datetime.datetime):
        """Registers an APScheduler DateTrigger job for exact execution."""
        now = datetime.datetime.now()
        if run_at <= now:
            logger.info(f"Schedule {schedule_id} is in the past — skipping auto-add.")
            return

        job_id = f"{self.JOB_PREFIX}{schedule_id}"
        with self._lock:
            # Remove existing job if any
            if self._scheduler.get_job(job_id):
                self._scheduler.remove_job(job_id)

            self._scheduler.add_job(
                func=execute_schedule,
                trigger=DateTrigger(run_date=run_at, timezone="Asia/Kolkata"),
                args=[schedule_id],
                id=job_id,
                name=f"Campaign Schedule {schedule_id}",
                misfire_grace_time=120,   # allow up to 2-min late start
                replace_existing=True,
            )
            logger.info(f"Scheduled job {job_id} to run at {run_at}")

    def register_schedule(self, schedule_id: int, date_str: str, time_str: str):
        """Called from GUI after saving a new schedule."""
        try:
            run_at = datetime.datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
            self._add_job(schedule_id, run_at)
        except ValueError as e:
            logger.error(f"Cannot register schedule {schedule_id}: {e}")

    # ── Pause / Resume / Cancel ───────────────────────────────────────────────

    def pause_schedule(self, schedule_id: int):
        job_id = f"{self.JOB_PREFIX}{schedule_id}"
        job = self._scheduler.get_job(job_id)
        if job:
            job.pause()
            logger.info(f"Paused job {job_id}")
        _update_status(schedule_id, "Paused")

    def resume_schedule(self, schedule_id: int):
        job_id = f"{self.JOB_PREFIX}{schedule_id}"
        job = self._scheduler.get_job(job_id)
        if job:
            job.resume()
            logger.info(f"Resumed job {job_id}")
        _update_status(schedule_id, "Pending")

    def cancel_schedule(self, schedule_id: int):
        job_id = f"{self.JOB_PREFIX}{schedule_id}"
        with self._lock:
            if self._scheduler.get_job(job_id):
                self._scheduler.remove_job(job_id)
                logger.info(f"Cancelled job {job_id}")
        _update_status(schedule_id, "Cancelled")

    def run_now(self, schedule_id: int):
        """Immediately executes a schedule in a background thread."""
        t = threading.Thread(target=execute_schedule, args=(schedule_id,), daemon=True)
        t.start()


def _update_status(schedule_id: int, status: str):
    conn = get_db_connection()
    try:
        conn.execute("UPDATE CampaignSchedules SET status=? WHERE id=?", (status, schedule_id))
        conn.commit()
    finally:
        conn.close()


# Global instance
app_scheduler = AutomationScheduler()
