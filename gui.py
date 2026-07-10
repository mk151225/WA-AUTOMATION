import customtkinter as ctk
from customtkinter import filedialog
from tkinter import messagebox
import tkinter as tk
import threading
import os
import csv
import datetime

from logger import logger
from database import get_db_connection
from settings import SettingsManager
from file_reader import extract_data_from_file, get_file_metadata
from automation import execute_schedule, dry_run, retry_failed, substitute_variables
from scheduler import app_scheduler

# ── Status colour map ──────────────────────────────────────────────────────────
STATUS_COLORS = {
    "Pending":   ("#3498db", "white"),
    "Running":   ("#f39c12", "white"),
    "Completed": ("#27ae60", "white"),
    "Failed":    ("#e74c3c", "white"),
    "Cancelled": ("#95a5a6", "white"),
    "Paused":    ("#8e44ad", "white"),
}


def status_badge(parent, status: str) -> ctk.CTkLabel:
    fg, txt = STATUS_COLORS.get(status, ("#7f8c8d", "white"))
    lbl = ctk.CTkLabel(parent, text=f" {status} ",
                       fg_color=fg, text_color=txt,
                       corner_radius=8,
                       font=ctk.CTkFont(size=11, weight="bold"))
    return lbl


# ══════════════════════════════════════════════════════════════════════════════
#  DASHBOARD
# ══════════════════════════════════════════════════════════════════════════════
class DashboardFrame(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master)
        ctk.CTkLabel(self, text="Dashboard",
                     font=ctk.CTkFont(size=26, weight="bold")).pack(pady=(20, 10), padx=20, anchor="w")

        # ── Row 1: Status Stat Cards ───────────────────────────────────────────────
        card_row = ctk.CTkFrame(self, fg_color="transparent")
        card_row.pack(fill="x", padx=20)
        card_row.grid_columnconfigure((0, 1, 2, 3, 4), weight=1)

        self._vars = {}
        for i, (label, key, color) in enumerate([
            ("Campaigns",  "campaigns",  "#3d5a80"),
            ("Pending",    "pending",    "#3498db"),
            ("Running",    "running",    "#f39c12"),
            ("Completed",  "completed",  "#27ae60"),
            ("Failed",     "failed",     "#e74c3c"),
        ]):
            var = ctk.StringVar(value="0")
            self._vars[key] = var
            card = ctk.CTkFrame(card_row, fg_color=color, corner_radius=12)
            card.grid(row=0, column=i, padx=6, pady=8, sticky="ew")
            ctk.CTkLabel(card, text=label,
                         font=ctk.CTkFont(size=12, weight="bold"),
                         text_color="white").pack(pady=(12, 2))
            ctk.CTkLabel(card, textvariable=var,
                         font=ctk.CTkFont(size=30, weight="bold"),
                         text_color="white").pack(pady=(0, 12))

        # ── Row 2: Info Cards (Today / Next / Last) ──────────────────────────────
        info_row = ctk.CTkFrame(self, fg_color="transparent")
        info_row.pack(fill="x", padx=20)
        info_row.grid_columnconfigure((0, 1, 2), weight=1)

        self._today_var     = ctk.StringVar(value="—")
        self._next_var      = ctk.StringVar(value="—")
        self._last_exec_var = ctk.StringVar(value="—")

        for i, (label, var, icon) in enumerate([
            ("Today's Messages", self._today_var,     "💬"),
            ("Next Schedule",    self._next_var,      "⏰"),
            ("Last Execution",   self._last_exec_var, "✅"),
        ]):
            card = ctk.CTkFrame(info_row, fg_color="gray20", corner_radius=12)
            card.grid(row=0, column=i, padx=6, pady=4, sticky="ew")
            ctk.CTkLabel(card, text=f"{icon}  {label}",
                         font=ctk.CTkFont(size=12, weight="bold"),
                         text_color="gray70").pack(anchor="w", padx=12, pady=(10, 2))
            ctk.CTkLabel(card, textvariable=var,
                         font=ctk.CTkFont(size=13),
                         wraplength=260, justify="left").pack(anchor="w", padx=12, pady=(0, 10))

        # ── Lists side-by-side ────────────────────────────────────────────────
        lists = ctk.CTkFrame(self, fg_color="transparent")
        lists.pack(fill="both", expand=True, padx=20, pady=10)
        lists.grid_columnconfigure((0, 1), weight=1)
        lists.grid_rowconfigure(0, weight=1)

        # Upcoming
        up_frame = ctk.CTkFrame(lists)
        up_frame.grid(row=0, column=0, padx=(0, 8), sticky="nsew")
        ctk.CTkLabel(up_frame, text="Upcoming / Active",
                     font=ctk.CTkFont(weight="bold")).pack(pady=8)
        self._upcoming_scroll = ctk.CTkScrollableFrame(up_frame)
        self._upcoming_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # Completed / Failed
        done_frame = ctk.CTkFrame(lists)
        done_frame.grid(row=0, column=1, padx=(8, 0), sticky="nsew")
        ctk.CTkLabel(done_frame, text="Completed / Failed",
                     font=ctk.CTkFont(weight="bold")).pack(pady=8)
        self._done_scroll = ctk.CTkScrollableFrame(done_frame)
        self._done_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        
        self._start_auto_refresh()

    def _start_auto_refresh(self):
        """Refreshes the dashboard every 10 seconds while the widget exists. Guards against duplicate loops."""
        if not getattr(self, "_auto_refresh_running", False):
            self._auto_refresh_running = True
            self._auto_refresh_loop()

    def _auto_refresh_loop(self):
        if self.winfo_exists():
            self.refresh_stats()
            self.after(10_000, self._auto_refresh_loop)
        else:
            self._auto_refresh_running = False

    def refresh_stats(self):
        conn = get_db_connection()
        try:
            # ── Status counts ─────────────────────────────────────────────────────────
            self._vars["campaigns"].set(
                str(conn.execute("SELECT COUNT(*) FROM Campaigns").fetchone()[0]))
            for key in ("Pending", "Running", "Completed", "Failed"):
                n = conn.execute(
                    "SELECT COUNT(*) FROM CampaignSchedules WHERE status=?", (key,)
                ).fetchone()[0]
                self._vars[key.lower()].set(str(n))

            # ── Today's messages sent ───────────────────────────────────────────────
            today = datetime.date.today().strftime("%Y-%m-%d")
            today_count = conn.execute(
                "SELECT COUNT(*) FROM History WHERE execution_date=? AND status='Success'",
                (today,)
            ).fetchone()[0]
            self._today_var.set(f"{today_count} message{'s' if today_count != 1 else ''} sent today")

            # ── Next scheduled run ───────────────────────────────────────────────────
            next_row = conn.execute("""
                SELECT s.automation_date, s.automation_time, c.name
                FROM CampaignSchedules s
                JOIN Campaigns c ON s.campaign_id = c.id
                WHERE s.status = 'Pending'
                  AND (s.automation_date > ? OR
                       (s.automation_date = ? AND s.automation_time >= ?))
                ORDER BY s.automation_date, s.automation_time
                LIMIT 1
            """, (today, today, datetime.datetime.now().strftime("%H:%M"))).fetchone()

            if next_row:
                self._next_var.set(
                    f"{next_row['automation_date']}  {next_row['automation_time']}\n└ {next_row['name']}")
            else:
                self._next_var.set("No upcoming schedules")

            # ── Last execution ──────────────────────────────────────────────────────────
            last_row = conn.execute("""
                SELECT h.execution_date, h.execution_time, h.campaign_name, h.status
                FROM History h
                ORDER BY h.id DESC LIMIT 1
            """).fetchone()

            if last_row:
                icon = "✅" if last_row["status"] == "Success" else "❌"
                self._last_exec_var.set(
                    f"{last_row['execution_date']}  {last_row['execution_time']}\n└ {last_row['campaign_name']}  {icon}")
            else:
                self._last_exec_var.set("No executions yet")

            # Refresh lists
            for w in self._upcoming_scroll.winfo_children():
                w.destroy()
            for w in self._done_scroll.winfo_children():
                w.destroy()

            rows = conn.execute("""
                SELECT s.id, s.status, s.automation_date, s.automation_time,
                       s.description, c.name AS campaign_name
                FROM CampaignSchedules s
                JOIN Campaigns c ON s.campaign_id = c.id
                ORDER BY s.automation_date, s.automation_time
            """).fetchall()

            for r in rows:
                parent = self._upcoming_scroll if r["status"] in ("Pending","Running","Paused") \
                         else self._done_scroll
                f = ctk.CTkFrame(parent, fg_color="gray25", corner_radius=8)
                f.pack(fill="x", pady=3)
                top = ctk.CTkFrame(f, fg_color="transparent")
                top.pack(fill="x", padx=8, pady=4)
                ctk.CTkLabel(top, text=r["campaign_name"],
                             font=ctk.CTkFont(weight="bold")).pack(side="left")
                status_badge(top, r["status"]).pack(side="right")
                desc = r["description"] or ""
                ctk.CTkLabel(f, text=f'{r["automation_date"]} {r["automation_time"]}  {desc}',
                             font=ctk.CTkFont(size=12),
                             text_color="gray70").pack(anchor="w", padx=8, pady=(0, 4))

        finally:
            conn.close()


# ══════════════════════════════════════════════════════════════════════════════
#  CAMPAIGNS FRAME
# ══════════════════════════════════════════════════════════════════════════════
class CampaignsFrame(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master)
        ctk.CTkLabel(self, text="Campaigns",
                     font=ctk.CTkFont(size=26, weight="bold")).pack(pady=(20, 10), padx=20, anchor="w")

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=20)
        ctk.CTkButton(top, text="+ New Campaign",
                      command=self.open_campaign_wizard).pack(side="left")

        self._scroll = ctk.CTkScrollableFrame(self)
        self._scroll.pack(fill="both", expand=True, padx=20, pady=10)

        self.refresh()
        self._start_auto_refresh()

    def _start_auto_refresh(self):
        if self.winfo_exists():
            self.refresh()
            self.after(8000, self._start_auto_refresh)

    # ── Refresh list ──────────────────────────────────────────────────────────
    def refresh(self):
        for w in self._scroll.winfo_children():
            w.destroy()
        conn = get_db_connection()
        try:
            campaigns = conn.execute("SELECT * FROM Campaigns ORDER BY id DESC").fetchall()
            for camp in campaigns:
                self._render_campaign(dict(camp), conn)
        finally:
            conn.close()

    def _render_campaign(self, camp: dict, conn):
        cid = camp["id"]
        outer = ctk.CTkFrame(self._scroll, fg_color="gray20")
        outer.pack(fill="x", pady=8)

        # Campaign header
        header = ctk.CTkFrame(outer, fg_color="transparent")
        header.pack(fill="x", padx=10, pady=6)
        ctk.CTkLabel(header, text=f"📁  {camp['name']}",
                     font=ctk.CTkFont(size=15, weight="bold")).pack(side="left")
        fname = os.path.basename(camp["file_path"])
        ctk.CTkLabel(header, text=fname,
                     font=ctk.CTkFont(size=12), text_color="gray70").pack(side="left", padx=8)
        ctk.CTkButton(header, text="Delete Campaign", width=100,
                      fg_color="darkred", hover_color="red",
                      command=lambda c=cid: self._delete_campaign(c)).pack(side="right")

        # Schedules
        schedules = conn.execute(
            "SELECT * FROM CampaignSchedules WHERE campaign_id=? ORDER BY automation_date, automation_time",
            (cid,)
        ).fetchall()

        for sched in schedules:
            self._render_schedule(outer, dict(sched), camp)

    def _render_schedule(self, parent, sched: dict, camp: dict):
        sid    = sched["id"]
        status = sched["status"]

        row = ctk.CTkFrame(parent, fg_color="gray30")
        row.pack(fill="x", padx=10, pady=3)

        # Info
        info = ctk.CTkFrame(row, fg_color="transparent")
        info.pack(side="left", fill="x", expand=True, padx=8, pady=6)
        desc  = f"  ({sched['description']})" if sched.get("description") else ""
        ctk.CTkLabel(info, text=f"{sched['automation_date']}  {sched['automation_time']}{desc}").pack(anchor="w")
        badge = status_badge(info, status)
        badge.pack(anchor="w")

        # Buttons
        btns = ctk.CTkFrame(row, fg_color="transparent")
        btns.pack(side="right", padx=8, pady=6)

        if status == "Pending":
            ctk.CTkButton(btns, text="Run Now", width=80,
                          command=lambda s=sid: self._run_now(s)).pack(side="left", padx=2)
            ctk.CTkButton(btns, text="Dry Run", width=80,
                          command=lambda s=sid: self._dry_run(s)).pack(side="left", padx=2)
            ctk.CTkButton(btns, text="Test", width=60,
                          command=lambda s=sid: self._test_mode(s)).pack(side="left", padx=2)
            ctk.CTkButton(btns, text="Pause", width=70, fg_color="#8e44ad",
                          command=lambda s=sid: self._pause(s)).pack(side="left", padx=2)
            ctk.CTkButton(btns, text="Cancel", width=70, fg_color="darkred",
                          command=lambda s=sid: self._cancel(s)).pack(side="left", padx=2)

        elif status == "Paused":
            ctk.CTkButton(btns, text="Resume", width=80, fg_color="#27ae60",
                          command=lambda s=sid: self._resume(s)).pack(side="left", padx=2)
            ctk.CTkButton(btns, text="Cancel", width=70, fg_color="darkred",
                          command=lambda s=sid: self._cancel(s)).pack(side="left", padx=2)

        elif status in ("Completed", "Failed"):
            failed_count = self._get_failed_count(sid)
            if failed_count > 0:
                ctk.CTkButton(btns, text=f"Retry Failed ({failed_count})",
                              fg_color="#e67e22", hover_color="#d35400",
                              command=lambda s=sid: self._retry_failed(s)).pack(side="left", padx=2)

        ctk.CTkButton(btns, text="Delete", width=60, fg_color="darkred", hover_color="red",
                      command=lambda s=sid: self._delete_schedule(s)).pack(side="left", padx=2)

    def _get_failed_count(self, schedule_id):
        conn = get_db_connection()
        try:
            return conn.execute(
                "SELECT COUNT(*) FROM FailedNumbers WHERE schedule_id=?", (schedule_id,)
            ).fetchone()[0]
        finally:
            conn.close()

    # ── Actions ───────────────────────────────────────────────────────────────
    def _run_now(self, sid):
        messagebox.showinfo("Started", f"Schedule {sid} is starting in the background.")
        threading.Thread(target=execute_schedule, args=(sid,), daemon=True).start()
        self.after(2000, self.refresh)

    def _dry_run(self, sid):
        def fetch():
            preview = dry_run(sid)
            self.after(0, lambda: DryRunWindow(self, preview))
        threading.Thread(target=fetch, daemon=True).start()

    def _test_mode(self, sid):
        TestModeWindow(self, sid)

    def _pause(self, sid):
        app_scheduler.pause_schedule(sid)
        self.refresh()

    def _resume(self, sid):
        app_scheduler.resume_schedule(sid)
        self.refresh()

    def _cancel(self, sid):
        if messagebox.askyesno("Cancel", "Cancel this schedule?"):
            app_scheduler.cancel_schedule(sid)
            self.refresh()

    def _retry_failed(self, sid):
        messagebox.showinfo("Retry", "Retrying failed numbers in the background.")
        threading.Thread(target=retry_failed, args=(sid,), daemon=True).start()

    def _delete_schedule(self, sid):
        if messagebox.askyesno("Delete", "Delete this schedule?"):
            conn = get_db_connection()
            try:
                conn.execute("DELETE FROM CampaignSchedules WHERE id=?", (sid,))
                conn.commit()
            finally:
                conn.close()
            self.refresh()

    def _delete_campaign(self, cid):
        if messagebox.askyesno("Delete", "Delete this campaign and all its schedules?"):
            conn = get_db_connection()
            try:
                conn.execute("DELETE FROM Campaigns WHERE id=?", (cid,))
                conn.commit()
            finally:
                conn.close()
            self.refresh()

    def open_campaign_wizard(self):
        CampaignWizard(self)


# ══════════════════════════════════════════════════════════════════════════════
#  CAMPAIGN CREATION WIZARD
# ══════════════════════════════════════════════════════════════════════════════
class CampaignWizard(ctk.CTkToplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("New Campaign")
        self.geometry("960x900")
        self.grab_set()
        self.resizable(True, True)

        self._file_path = None
        self._columns   = []
        self._schedule_rows = []

        # ── Scrollable main body ──────────────────────────────────────────────
        body = ctk.CTkScrollableFrame(self)
        body.pack(fill="both", expand=True, padx=20, pady=10)

        # ── Section 1: File ───────────────────────────────────────────────────
        self._build_section_header(body, "1. Upload File")

        file_row = ctk.CTkFrame(body, fg_color="transparent")
        file_row.pack(fill="x", pady=4)
        self._file_lbl = ctk.CTkLabel(file_row, text="No file selected", width=300)
        self._file_lbl.pack(side="left")
        ctk.CTkButton(file_row, text="Browse…", command=self._browse).pack(side="left", padx=8)

        ws_row = ctk.CTkFrame(body, fg_color="transparent")
        ws_row.pack(fill="x", pady=4)
        ctk.CTkLabel(ws_row, text="Worksheet:").pack(side="left")
        self._ws_dd = ctk.CTkOptionMenu(ws_row, values=["—"])
        self._ws_dd.pack(side="left", padx=8)
        self._ws_dd.configure(state="disabled")

        ctk.CTkLabel(body, text="Campaign Name:").pack(anchor="w", pady=(8, 0))
        self._name_entry = ctk.CTkEntry(body, width=300)
        self._name_entry.pack(anchor="w")

        ctk.CTkLabel(body, text="Description (optional):").pack(anchor="w", pady=(8, 0))
        self._desc_entry = ctk.CTkEntry(body, width=400)
        self._desc_entry.pack(anchor="w")

        ctk.CTkButton(body, text="Preview & Scan Numbers",
                      command=self._preview_numbers).pack(anchor="w", pady=10)

        # Stats panel
        self._stats_frame = ctk.CTkFrame(body, fg_color="gray25")
        self._stats_frame.pack(fill="x", pady=4)
        self._stats_labels = {}
        for key in ("File", "Rows", "Numbers Found", "Duplicates", "Unique Numbers", "Invalid"):
            row = ctk.CTkFrame(self._stats_frame, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=2)
            ctk.CTkLabel(row, text=f"{key}:", width=140, anchor="w").pack(side="left")
            var = ctk.StringVar(value="—")
            self._stats_labels[key] = var
            ctk.CTkLabel(row, textvariable=var, anchor="w").pack(side="left")

        # ── Section 2: Variables helper ───────────────────────────────────────────────
        self._build_section_header(body, "2. Available Message Variables")
        ctk.CTkLabel(body,
                     text="Upload a file first. Then click a variable to copy it to clipboard.",
                     wraplength=700, justify="left",
                     font=ctk.CTkFont(size=12), text_color="gray70").pack(anchor="w", pady=(4, 0))
        # Pill container — populated after file scan
        self._pills_frame = ctk.CTkFrame(body, fg_color="transparent")
        self._pills_frame.pack(anchor="w", pady=4)

        # ── Section 3: Schedules ──────────────────────────────────────────────
        self._build_section_header(body, "3. Add Schedules")
        ctk.CTkButton(body, text="+ Add Schedule",
                      command=self._add_schedule_row).pack(anchor="w", pady=4)
        self._sched_container = ctk.CTkFrame(body, fg_color="transparent")
        self._sched_container.pack(fill="x")
        self._add_schedule_row()

        # ── Save ──────────────────────────────────────────────────────────────
        ctk.CTkButton(self, text="Save Campaign",
                      fg_color="green", hover_color="dark green",
                      command=self._save).pack(pady=16)

    def _build_section_header(self, parent, text):
        f = ctk.CTkFrame(parent, fg_color="gray30", corner_radius=6)
        f.pack(fill="x", pady=(14, 4))
        ctk.CTkLabel(f, text=text, font=ctk.CTkFont(size=14, weight="bold")).pack(
            anchor="w", padx=10, pady=6)

    # ── File browse ───────────────────────────────────────────────────────────
    def _browse(self):
        fp = filedialog.askopenfilename(
            filetypes=[("Excel / CSV", "*.xlsx *.xls *.csv")]
        )
        if not fp:
            return
        self._file_path = fp
        self._file_lbl.configure(text=os.path.basename(fp))
        meta = get_file_metadata(fp)
        if meta.get("worksheets"):
            self._ws_dd.configure(state="normal", values=meta["worksheets"])
            self._ws_dd.set(meta["worksheets"][0])
        else:
            self._ws_dd.configure(state="disabled", values=["N/A"])
            self._ws_dd.set("N/A")
        # After selecting a file, populate attachment options (future placeholder)
        self._update_attachment_section()

    # ── Placeholder Attachments Section (Future) ────────────────────────────────
    def _update_attachment_section(self):
        # Simple UI showing a note; real implementation will allow file selection.
        if hasattr(self, "_attach_frame"):
            return  # already added
        self._attach_frame = ctk.CTkFrame(self, fg_color="transparent")
        self._attach_frame.pack(fill="x", pady=4)
        ctk.CTkLabel(self._attach_frame, text="Attachments (future):",
                     font=ctk.CTkFont(size=12, slant="italic"), text_color="gray60").pack(side="left")
        ctk.CTkLabel(self._attach_frame, text="(PDF, Image, etc. – not yet supported)",
                     font=ctk.CTkFont(size=11), text_color="gray70").pack(side="left", padx=4)

    # ── Preview numbers ───────────────────────────────────────────────────────
    def _preview_numbers(self):
        if not self._file_path:
            messagebox.showerror("Error", "Please select a file first.")
            return
        ws = self._ws_dd.get()
        ws = None if ws in ("N/A", "—") else ws

        self.title("Scanning…")

        def fetch():
            entries, cols, stats = extract_data_from_file(self._file_path, ws)
            self._columns = cols
            self.after(0, lambda: self._update_preview(entries, cols, stats))
            self.after(0, lambda: self.title("New Campaign"))

        threading.Thread(target=fetch, daemon=True).start()

    def _update_preview(self, entries, cols, stats):
        fname = os.path.basename(self._file_path)
        self._stats_labels["File"].set(fname)
        self._stats_labels["Rows"].set(str(stats["total_rows"]))
        self._stats_labels["Numbers Found"].set(str(stats["raw_found"]))
        self._stats_labels["Duplicates"].set(str(stats["duplicates"]))
        self._stats_labels["Unique Numbers"].set(str(stats["unique"]))
        self._stats_labels["Invalid"].set(str(stats["invalid"]))

        # ── Clickable variable pills ──────────────────────────────────────────────────────
        # Clear old pills container
        for w in self._pills_frame.winfo_children():
            w.destroy()

        if cols:
            pills_row = ctk.CTkFrame(self._pills_frame, fg_color="transparent")
            pills_row.pack(anchor="w")
            for col in cols:
                token = "{" + col + "}"
                pill = ctk.CTkButton(
                    pills_row,
                    text=token,
                    width=0,
                    fg_color="#1a3a5c",
                    hover_color="#2980b9",
                    font=ctk.CTkFont(size=11, family="Courier"),
                    command=lambda t=token: self._copy_variable(t),
                )
                pill.pack(side="left", padx=4, pady=2)
        else:
            ctk.CTkLabel(self._pills_frame,
                         text="No column headers detected in this file.",
                         text_color="gray60").pack(anchor="w")

    def _copy_variable(self, token: str):
        """Copies the variable token to the system clipboard."""
        self.clipboard_clear()
        self.clipboard_append(token)
        self.update()
        # Brief visual feedback via window title
        orig = self.title()
        self.title(f"Copied: {token}")
        self.after(1200, lambda: self.title(orig))

    # ── Schedule row ──────────────────────────────────────────────────────────
    def _add_schedule_row(self):
        card = ctk.CTkFrame(self._sched_container, fg_color="gray28")
        card.pack(fill="x", pady=5)

        r1 = ctk.CTkFrame(card, fg_color="transparent")
        r1.pack(fill="x", padx=8, pady=4)

        ctk.CTkLabel(r1, text="Date (YYYY-MM-DD):").pack(side="left", padx=(0, 4))
        date_e = ctk.CTkEntry(r1, width=110)
        date_e.insert(0, datetime.datetime.now().strftime("%Y-%m-%d"))
        date_e.pack(side="left", padx=(0, 12))

        ctk.CTkLabel(r1, text="Time (HH:MM):").pack(side="left", padx=(0, 4))
        time_e = ctk.CTkEntry(r1, width=75)
        time_e.insert(0, datetime.datetime.now().strftime("%H:%M"))
        time_e.pack(side="left", padx=(0, 12))

        ctk.CTkLabel(r1, text="Delay (s):").pack(side="left", padx=(0, 4))
        delay_e = ctk.CTkEntry(r1, width=55)
        delay_e.insert(0, "15")
        delay_e.pack(side="left", padx=(0, 4))
        ctk.CTkLabel(r1, text="(min 5s)",
                     font=ctk.CTkFont(size=11), text_color="gray60").pack(side="left", padx=(0, 8))

        ctk.CTkLabel(r1, text="Browser:").pack(side="left", padx=(0, 4))
        browser_dd = ctk.CTkOptionMenu(r1, values=["chrome", "edge", "brave", "firefox"], width=100)
        browser_dd.pack(side="left", padx=(0, 12))

        ctk.CTkLabel(r1, text="Desc:").pack(side="left", padx=(0, 4))
        desc_e = ctk.CTkEntry(r1, width=160)
        desc_e.pack(side="left")

        row_data = dict(date=date_e, time=time_e, delay=delay_e, browser=browser_dd, desc=desc_e)

        def remove():
            card.destroy()
            self._schedule_rows.remove(row_data)

        ctk.CTkButton(r1, text="✕", width=32, fg_color="darkred",
                      command=remove).pack(side="right", padx=4)

        r2 = ctk.CTkFrame(card, fg_color="transparent")
        r2.pack(fill="x", padx=8, pady=(0, 6))
        ctk.CTkLabel(r2, text="Message:").pack(side="left", anchor="n", padx=(0, 4))
        msg_e = ctk.CTkTextbox(r2, height=70)
        msg_e.pack(side="left", fill="x", expand=True)
        row_data["message"] = msg_e

        self._schedule_rows.append(row_data)

    # ── Save ──────────────────────────────────────────────────────────────────
    def _save(self):
        if not self._file_path:
            messagebox.showerror("Error", "Please select a file.")
            return
        name = self._name_entry.get().strip()
        if not name:
            messagebox.showerror("Error", "Campaign Name is required.")
            return
        if not self._schedule_rows:
            messagebox.showerror("Error", "Add at least one schedule.")
            return

        ws = self._ws_dd.get()
        ws = None if ws in ("N/A", "—") else ws

        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO Campaigns (name, file_path, worksheet_name, description) VALUES (?,?,?,?)",
                (name, self._file_path, ws, self._desc_entry.get().strip())
            )
            camp_id = cur.lastrowid

            for row in self._schedule_rows:
                date_val  = row["date"].get().strip()
                raw_time  = row["time"].get().strip().replace(".", ":")
                parts = raw_time.split(":")
                time_val  = f"{int(parts[0]):02d}:{int(parts[1]):02d}" if len(parts) == 2 else raw_time
                delay_val = int(row["delay"].get() or 15)
                browser   = row["browser"].get()
                desc      = row["desc"].get().strip()
                msg       = row["message"].get("1.0", "end-1c")

                cur.execute("""
                    INSERT INTO CampaignSchedules
                        (campaign_id, message_template, automation_date, automation_time,
                         message_delay, browser, description, status)
                    VALUES (?,?,?,?,?,?,?,'Pending')
                """, (camp_id, msg, date_val, time_val, delay_val, browser, desc))
                sched_id = cur.lastrowid
                # Register with APScheduler
                app_scheduler.register_schedule(sched_id, date_val, time_val)

            conn.commit()
            messagebox.showinfo("Saved", "Campaign and schedules saved successfully!")
            if hasattr(self.master, "refresh"):
                self.master.refresh()
            self.destroy()

        except Exception as e:
            messagebox.showerror("Error", f"Failed to save: {e}")
        finally:
            conn.close()


# ══════════════════════════════════════════════════════════════════════════════
#  DRY RUN WINDOW
# ══════════════════════════════════════════════════════════════════════════════
class DryRunWindow(ctk.CTkToplevel):
    def __init__(self, master, preview):
        super().__init__(master)
        self.title("Dry Run Preview")
        self.geometry("800x550")
        self.grab_set()

        ctk.CTkLabel(self, text="Dry Run Preview — No messages will be sent",
                     font=ctk.CTkFont(size=14, weight="bold")).pack(pady=10)

        scroll = ctk.CTkScrollableFrame(self)
        scroll.pack(fill="both", expand=True, padx=16, pady=10)

        # Headers
        hdr = ctk.CTkFrame(scroll, fg_color="gray35")
        hdr.pack(fill="x", pady=2)
        for col, w in [("Phone", 150), ("Message Preview", 450), ("Status", 80)]:
            ctk.CTkLabel(hdr, text=col, width=w, font=ctk.CTkFont(weight="bold"),
                         anchor="w").pack(side="left", padx=4, pady=4)

        if not preview:
            ctk.CTkLabel(scroll, text="No numbers found.").pack(pady=20)
        else:
            for item in preview:
                row = ctk.CTkFrame(scroll, fg_color="gray25")
                row.pack(fill="x", pady=1)
                ctk.CTkLabel(row, text=item["phone"], width=150, anchor="w").pack(side="left", padx=4, pady=4)
                msg_short = item["message"][:80].replace("\n", " ") + ("…" if len(item["message"]) > 80 else "")
                ctk.CTkLabel(row, text=msg_short, width=450, anchor="w",
                             wraplength=440).pack(side="left", padx=4, pady=4)
                status_badge(row, item["status"]).pack(side="left", padx=4, pady=4)

        ctk.CTkLabel(self, text=f"Total: {len(preview)} recipients").pack(pady=6)


# ══════════════════════════════════════════════════════════════════════════════
#  TEST MODE WINDOW
# ══════════════════════════════════════════════════════════════════════════════
class TestModeWindow(ctk.CTkToplevel):
    def __init__(self, master, schedule_id: int):
        super().__init__(master)
        self.title("Test Mode")
        self.geometry("420x220")
        self.grab_set()
        self._sid = schedule_id

        ctk.CTkLabel(self, text="Send Test Message",
                     font=ctk.CTkFont(size=16, weight="bold")).pack(pady=16)
        ctk.CTkLabel(self, text="Enter a phone number to send a test message:").pack()

        self._num_entry = ctk.CTkEntry(self, width=260, placeholder_text="e.g. 9042368553")
        self._num_entry.pack(pady=10)

        ctk.CTkButton(self, text="Send Test", fg_color="green",
                      command=self._send_test).pack(pady=10)

    def _send_test(self):
        num = self._num_entry.get().strip()
        if not num:
            messagebox.showerror("Error", "Enter a phone number.")
            return
        messagebox.showinfo("Test Started", f"Sending test message to {num}…")
        threading.Thread(target=execute_schedule, args=(self._sid, num), daemon=True).start()
        self.destroy()


# ══════════════════════════════════════════════════════════════════════════════
#  HISTORY FRAME
# ══════════════════════════════════════════════════════════════════════════════
class HistoryFrame(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master)
        ctk.CTkLabel(self, text="Execution History",
                     font=ctk.CTkFont(size=26, weight="bold")).pack(pady=(20, 10), padx=20, anchor="w")

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=20, pady=4)
        ctk.CTkButton(top, text="Clear All History",
                      fg_color="darkred", hover_color="red",
                      command=self._clear).pack(side="left")

        self._scroll = ctk.CTkScrollableFrame(self)
        self._scroll.pack(fill="both", expand=True, padx=20, pady=10)

    def refresh_history(self):
        for w in self._scroll.winfo_children():
            w.destroy()
        conn = get_db_connection()
        try:
            rows = conn.execute(
                "SELECT * FROM History ORDER BY id DESC LIMIT 200"
            ).fetchall()
            for r in rows:
                row_f = ctk.CTkFrame(self._scroll, fg_color="gray25")
                row_f.pack(fill="x", pady=2)
                top = ctk.CTkFrame(row_f, fg_color="transparent")
                top.pack(fill="x", padx=8, pady=4)
                ctk.CTkLabel(top, text=f"[{r['execution_date']} {r['execution_time']}] "
                                       f"{r['campaign_name']} — {r['phone_number']}",
                             font=ctk.CTkFont(weight="bold")).pack(side="left")
                status_badge(top, r["status"]).pack(side="right")
                if r["errors"]:
                    ctk.CTkLabel(row_f, text=f"Error: {r['errors']}",
                                 text_color="tomato", font=ctk.CTkFont(size=11)).pack(
                        anchor="w", padx=8, pady=(0, 4))
        finally:
            conn.close()

    def _clear(self):
        if messagebox.askyesno("Clear", "Delete all history records?"):
            conn = get_db_connection()
            try:
                conn.execute("DELETE FROM History")
                conn.commit()
            finally:
                conn.close()
            self.refresh_history()


# ══════════════════════════════════════════════════════════════════════════════
#  SETTINGS FRAME
# ══════════════════════════════════════════════════════════════════════════════
class SettingsFrame(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master)
        ctk.CTkLabel(self, text="Settings",
                     font=ctk.CTkFont(size=26, weight="bold")).pack(pady=(20, 10), padx=20, anchor="w")

        container = ctk.CTkFrame(self, fg_color="transparent")
        container.pack(padx=20, pady=10, fill="x")

        # Theme
        ctk.CTkLabel(container, text="Appearance Mode:").pack(anchor="w", pady=(10, 2))
        self._theme_dd = ctk.CTkOptionMenu(container, values=["Light", "Dark", "System"],
                                           command=self._change_theme)
        self._theme_dd.pack(anchor="w")
        self._theme_dd.set(SettingsManager.get_setting("theme", "Dark"))

        # Country Code
        ctk.CTkLabel(container, text="Default Country Code:").pack(anchor="w", pady=(16, 2))
        self._cc_entry = ctk.CTkEntry(container, width=120)
        self._cc_entry.insert(0, SettingsManager.get_setting("default_country_code", "+91"))
        self._cc_entry.pack(anchor="w")

        # Default Browser
        ctk.CTkLabel(container, text="Default Browser:").pack(anchor="w", pady=(16, 2))
        self._browser_dd = ctk.CTkOptionMenu(container, values=["chrome", "edge", "brave", "firefox"])
        self._browser_dd.set(SettingsManager.get_setting("browser", "chrome"))
        self._browser_dd.pack(anchor="w")

        ctk.CTkButton(container, text="Save Settings",
                      command=self._save).pack(anchor="w", pady=20)

    def _change_theme(self, val):
        ctk.set_appearance_mode(val)

    def _save(self):
        SettingsManager.update_setting("theme", self._theme_dd.get())
        SettingsManager.update_setting("default_country_code", self._cc_entry.get().strip())
        SettingsManager.update_setting("browser", self._browser_dd.get())
        messagebox.showinfo("Saved", "Settings saved.")


# ══════════════════════════════════════════════════════════════════════════════
#  MAIN APP WINDOW
# ══════════════════════════════════════════════════════════════════════════════
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("WhatsApp Automation Pro")
        self.geometry("1200x800")

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        # Sidebar
        sidebar = ctk.CTkFrame(self, width=210, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_rowconfigure(8, weight=1)

        ctk.CTkLabel(sidebar, text="WA Auto Pro",
                     font=ctk.CTkFont(size=20, weight="bold")).grid(row=0, column=0, padx=20, pady=(24, 16))

        nav_items = [
            ("Dashboard",  self.show_dashboard),
            ("Campaigns",  self.show_campaigns),
            ("History",    self.show_history),
            ("Settings",   self.show_settings),
        ]
        for i, (label, cmd) in enumerate(nav_items, start=1):
            ctk.CTkButton(sidebar, text=label, command=cmd, anchor="w",
                          height=40).grid(row=i, column=0, padx=16, pady=5, sticky="ew")

        # Main container
        main = ctk.CTkFrame(self, corner_radius=0, fg_color="transparent")
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_rowconfigure(0, weight=1)
        main.grid_columnconfigure(0, weight=1)

        # Frames
        self._dashboard  = DashboardFrame(main)
        self._campaigns  = CampaignsFrame(main)
        self._history    = HistoryFrame(main)
        self._settings   = SettingsFrame(main)
        self._all_frames = [self._dashboard, self._campaigns, self._history, self._settings]

        # Apply theme
        ctk.set_appearance_mode(SettingsManager.get_setting("theme", "Dark"))
        ctk.set_default_color_theme(SettingsManager.get_setting("theme_color", "blue"))

        self.show_dashboard()

    def _hide_all(self):
        for f in self._all_frames:
            f.grid_forget()

    def show_dashboard(self):
        self._hide_all()
        self._dashboard.refresh_stats()   # immediate refresh on switch
        self._dashboard._start_auto_refresh()  # idempotent — won't spawn a second loop
        self._dashboard.grid(row=0, column=0, sticky="nsew")

    def show_campaigns(self):
        self._hide_all()
        self._campaigns.refresh()
        self._campaigns.grid(row=0, column=0, sticky="nsew")

    def show_history(self):
        self._hide_all()
        self._history.refresh_history()
        self._history.grid(row=0, column=0, sticky="nsew")

    def show_settings(self):
        self._hide_all()
        self._settings.grid(row=0, column=0, sticky="nsew")
