"""Monthly Excel books (pharmalens/metrics/books.py): the sector and every tracked group, for the month just ended."""
import os

from .base import Connector


class BooksMonthly(Connector):
    name = "books_monthly"
    title = "Monthly Excel books"
    agency = "PharmaLens"
    schedule = {"trigger": "cron", "day": 1, "hour": 7, "minute": 30}
    description = "Builds the sector book and one book per tracked group for the month just ended (owner only, BOOKS screen)."

    def run(self):
        from ..metrics.books import build_month
        r = build_month()
        self.stats.rows_new = r["books"]
        self.stats.notes.append(f"{r['books']} books for {r['month']}")
        chat = os.getenv("HEALTH_TELEGRAM_CHAT")
        if chat:
            try:
                from ..alerts import send_telegram
                url = (os.getenv("PHARMALENS_PUBLIC_URL") or "").rstrip("/") + "/books"
                send_telegram(chat, "PharmaLens books", f"{r['books']} Excel books for {r['month']} are ready: the sector book and one per group.", url or None)
            except Exception as e:  # noqa: BLE001 — the books are built either way
                self.stats.notes.append(f"telegram failed: {e}")
