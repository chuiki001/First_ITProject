#!/usr/bin/env python3
# logger_system.py (v21)
# Clean rebuild based on your v19 UI + requested features:
# - Uses existing logger_system.db (adds admin_state table)
# - Admin: Logs (new since last view) & Feedback counters (hidden when zero)
# - Service Coordinator: Engineer availability in dropdown (no IDs shown)
# - IDs hidden from non-admins; sender names visible
# - Modify username + Modify password (admins can change others' passwords but not their own)
# - Centered UI like your v19 screenshot
# - Small emoji icons beside buttons (no external images required)

import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
from tkinter.scrolledtext import ScrolledText
import hashlib
import os
import csv
from datetime import datetime, timezone

DB_NAME = "logger_system.db"
ICON_PATH = "icon.ico"

# -------------------- Database Layer --------------------

class Database:
    def __init__(self, db_name=DB_NAME):
        self.db_name = db_name
        self.init_db()

    def get_conn(self):
        return sqlite3.connect(self.db_name)

    def init_db(self):
        """Create tables (if missing). Adds admin_state to track admin log views."""
        conn = self.get_conn()
        c = conn.cursor()

        # company_info
        c.execute("""
            CREATE TABLE IF NOT EXISTS company_info (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL
            )
        """)

        # users
        c.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('Admin','Service Coordinator','Engineer')),
                temp_pw INTEGER DEFAULT 0
            )
        """)

        # ✅ jobs table
        c.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT,
                assigned_to INTEGER,
                status TEXT NOT NULL CHECK(status IN ('Assigned','Accepted','Completed','Rejected')),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP,
                completion_note,
                rejection_reason TEXT,  -- ✅ new column added
                FOREIGN KEY(assigned_to) REFERENCES users(id)
            )
        """)
        # ✅ Add completion_note if missing
        c.execute("PRAGMA table_info(jobs)")
        cols = [row[1] for row in c.fetchall()]
        if "completion_note" not in cols:
            c.execute("ALTER TABLE jobs ADD COLUMN completion_note TEXT")


        # ✅ Auto-add 'rejection_reason' column if the table already exists
        c.execute("PRAGMA table_info(jobs)")
        cols = [row[1] for row in c.fetchall()]
        if "rejection_reason" not in cols:
            c.execute("ALTER TABLE jobs ADD COLUMN rejection_reason TEXT")

        # logs
        c.execute("""
            CREATE TABLE IF NOT EXISTS logs (
                id INTEGER PRIMARY KEY,
                job_id INTEGER,
                user_id INTEGER,
                log_text TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(job_id) REFERENCES jobs(id),
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)

        # admin_actions
        c.execute("""
            CREATE TABLE IF NOT EXISTS admin_actions (
                id INTEGER PRIMARY KEY,
                admin_id INTEGER,
                action TEXT,
                target_user_id INTEGER,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(admin_id) REFERENCES users(id),
                FOREIGN KEY(target_user_id) REFERENCES users(id)
            )
        """)

        # notifications
        c.execute("""
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY,
                user_id INTEGER,
                message TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                read INTEGER DEFAULT 0,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)

        # feedback
        c.execute("""
            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY,
                user_id INTEGER,
                feedback_text TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                status TEXT DEFAULT 'Pending',
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)

        # messages
        c.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY,
                sender_id INTEGER,
                recipient_id INTEGER,
                message TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                read INTEGER DEFAULT 0,
                FOREIGN KEY(sender_id) REFERENCES users(id),
                FOREIGN KEY(recipient_id) REFERENCES users(id)
            )
        """)

        # admin_state - per-admin metadata (last_logs_view)
        c.execute("""
            CREATE TABLE IF NOT EXISTS admin_state (
                admin_id INTEGER PRIMARY KEY,
                last_logs_view TIMESTAMP,
                FOREIGN KEY(admin_id) REFERENCES users(id)
            )
        """)

        conn.commit()
        conn.close()

    # ---------- Core methods ----------
    def is_first_run(self):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM company_info")
        company = c.fetchone()[0] > 0
        c.execute("SELECT COUNT(*) FROM users WHERE role='Admin'")
        admin = c.fetchone()[0] > 0
        conn.close()
        return not (company and admin)

    def set_company_name(self, name):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("DELETE FROM company_info")
        c.execute("INSERT INTO company_info (name) VALUES (?)", (name,))
        conn.commit()
        conn.close()

    def get_company_name(self):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT name FROM company_info LIMIT 1")
        row = c.fetchone()
        conn.close()
        return row[0] if row else "Logger System"

    def hash_password(self, password):
        return hashlib.sha256(password.encode()).hexdigest()

    def create_admin(self, username, password):
        pw = self.hash_password(password)
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("INSERT OR IGNORE INTO users (username, password, role) VALUES (?, ?, 'Admin')",
                  (username, pw))
        conn.commit()
        conn.close()

    def check_login(self, username, password):
        pw = self.hash_password(password)
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT id, role FROM users WHERE username=? AND password=?", (username, pw))
        res = c.fetchone()
        conn.close()
        return res

    def get_users(self):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT id, username, role FROM users ORDER BY username")
        res = c.fetchall()
        conn.close()
        return res

    def add_user(self, admin_id, username, password, role):
        pw = self.hash_password(password)
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", (username, pw, role))
        uid = c.lastrowid
        c.execute("INSERT INTO admin_actions (admin_id, action, target_user_id) VALUES (?, ?, ?)",
                  (admin_id, f"Added user {username} as {role}", uid))
        conn.commit()
        conn.close()

    def remove_user(self, admin_id, user_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT username FROM users WHERE id=?", (user_id,))
        row = c.fetchone()
        if row:
            uname = row[0]
            c.execute("DELETE FROM users WHERE id=?", (user_id,))
            c.execute("INSERT INTO admin_actions (admin_id, action, target_user_id) VALUES (?, ?, ?)",
                      (admin_id, f"Removed user {uname}", user_id))
            conn.commit()
        conn.close()

    def modify_user(self, admin_id, user_id, new_username):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT username FROM users WHERE id=?", (user_id,))
        old = c.fetchone()
        old_un = old[0] if old else ""
        c.execute("UPDATE users SET username=? WHERE id=?", (new_username, user_id))
        c.execute("INSERT INTO admin_actions (admin_id, action, target_user_id) VALUES (?, ?, ?)",
                  (admin_id, f"Changed username from {old_un} to {new_username}", user_id))
        conn.commit()
        conn.close()

    def reset_password(self, admin_id, user_id, new_password):
        # admin resets another user's password; log action
        pw = self.hash_password(new_password)
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("UPDATE users SET password=?, temp_pw=1 WHERE id=?", (pw, user_id))
        c.execute("INSERT INTO admin_actions (admin_id, action, target_user_id) VALUES (?, ?, ?)",
                  (admin_id, f"Reset password for user_id {user_id}", user_id))
        conn.commit()
        conn.close()

    def get_admin_actions_log(self):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("""
            SELECT aa.timestamp, u.username, aa.action
            FROM admin_actions aa
            LEFT JOIN users u ON aa.admin_id = u.id
            ORDER BY aa.timestamp DESC
        """)
        rows = c.fetchall()
        conn.close()
        return rows

    # ---------- Engineers & Jobs ----------
    def get_engineers(self):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT id, username FROM users WHERE role='Engineer' ORDER BY username")
        r = c.fetchall()
        conn.close()
        return r

    def get_engineer_availability(self):
        """
        Return list of tuples: (id, username, assigned_jobs_count)
        assigned_jobs_count counts jobs with status Assigned or Accepted.
        """
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("""
            SELECT u.id, u.username,
            COALESCE(SUM(CASE WHEN j.status IN ('Assigned','Accepted') THEN 1 ELSE 0 END),0) as assigned_jobs
            FROM users u
            LEFT JOIN jobs j ON u.id = j.assigned_to
            WHERE u.role='Engineer'
            GROUP BY u.id
            ORDER BY u.username
        """)
        res = c.fetchall()
        conn.close()
        return res

    def assign_job(self, title, description, engineer_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("""
            INSERT INTO jobs (title, description, assigned_to, status, created_at)
            VALUES (?, ?, ?, 'Assigned', CURRENT_TIMESTAMP)
        """, (title, description, engineer_id))
        conn.commit()
        conn.close()

    def get_jobs_for_engineer(self, engineer_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT id, title, description, status FROM jobs WHERE assigned_to=? ORDER BY created_at DESC",
                  (engineer_id,))
        rows = c.fetchall()
        conn.close()
        return rows

    def get_job_status(self, job_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT status FROM jobs WHERE id=?", (job_id,))
        r = c.fetchone()
        conn.close()
        return r[0] if r else None

    def update_job_status(self, job_id, status):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT status FROM jobs WHERE id=?", (job_id,))
        current_status = c.fetchone()[0]

        # ✅ Enforce logic
        if current_status == "Accepted" and status == "Rejected":
            conn.close()
            raise ValueError("❌ You cannot reject a job that was already accepted.")
        if current_status == "Rejected" and status == "Accepted":
            conn.close()
            raise ValueError("❌ You cannot accept a job that was rejected.")
        if status == "Completed" and current_status != "Accepted":
            conn.close()
            raise ValueError("❌ Only accepted jobs can be marked as completed.")

        c.execute("UPDATE jobs SET status=? WHERE id=?", (status, job_id))
        conn.commit()
        conn.close()

    def reject_job(self, job_id, reason=None):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT status FROM jobs WHERE id=?", (job_id,))
        current_status = c.fetchone()[0]

        if current_status == "Accepted":
            conn.close()
            raise ValueError("❌ Cannot reject a job that was already accepted.")

        c.execute("UPDATE jobs SET status='Rejected', rejection_reason=? WHERE id=?", (reason, job_id))
        conn.commit()
        conn.close()

    def mark_job_completed(self, job_id, note=None):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT status FROM jobs WHERE id=?", (job_id,))
        current_status = c.fetchone()[0]

        if current_status != "Accepted":
            conn.close()
            raise ValueError("❌ Only accepted jobs can be marked as completed.")

        c.execute("UPDATE jobs SET status='Completed', completion_note=? WHERE id=?", (note, job_id))
        conn.commit()
        conn.close()


    '''def log_job_completion(self, job_id, user_id, log_text):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("UPDATE jobs SET status='Completed', completed_at=CURRENT_TIMESTAMP WHERE id=?", (job_id,))
        c.execute("INSERT INTO logs (job_id, user_id, log_text) VALUES (?, ?, ?)",
                  (job_id, user_id, log_text))
        conn.commit()
        conn.close()'''

    # ---------- Logs & Feedback ----------
    def count_new_admin_actions_since(self, last_check_time):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM admin_actions WHERE timestamp > ?", (last_check_time,))
        count = c.fetchone()[0]
        conn.close()
        return count

    def get_all_logs(self):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("""
            SELECT l.id, l.timestamp, u.username, j.title, l.log_text
            FROM logs l
            LEFT JOIN users u ON l.user_id = u.id
            LEFT JOIN jobs j ON l.job_id = j.id
            ORDER BY l.timestamp DESC
        """)
        rows = c.fetchall()
        conn.close()
        return rows

    def add_log(self, job_id, user_id, text):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("INSERT INTO logs (job_id, user_id, log_text) VALUES (?, ?, ?)", (job_id, user_id, text))
        conn.commit()
        conn.close()

    def get_feedback(self):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("""
            SELECT f.id, u.username, f.feedback_text, f.timestamp, f.status
            FROM feedback f
            LEFT JOIN users u ON f.user_id = u.id
            ORDER BY f.timestamp DESC
        """)
        rows = c.fetchall()
        conn.close()
        return rows

    def add_feedback(self, user_id, text):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("INSERT INTO feedback (user_id, feedback_text) VALUES (?, ?)", (user_id, text))
        conn.commit()
        conn.close()

    def mark_feedback_addressed(self, feedback_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("UPDATE feedback SET status='Addressed' WHERE id=?", (feedback_id,))
        conn.commit()
        conn.close()

    def count_pending_feedback(self):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM feedback WHERE status='Pending'")
        cnt = c.fetchone()[0]
        conn.close()
        return cnt

    # ---------- Admin logs-since-last-view ----------
    def get_last_logs_view(self, admin_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT last_logs_view FROM admin_state WHERE admin_id=?", (admin_id,))
        row = c.fetchone()
        conn.close()
        return row[0] if row else None

    def set_last_logs_view(self, admin_id, ts_iso):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("INSERT OR REPLACE INTO admin_state (admin_id, last_logs_view) VALUES (?, ?)",
                  (admin_id, ts_iso))
        conn.commit()
        conn.close()

    def count_new_logs_since(self, admin_id):
        last_iso = self.get_last_logs_view(admin_id)
        conn = self.get_conn()
        c = conn.cursor()
        if last_iso:
            c.execute("SELECT COUNT(*) FROM logs WHERE timestamp > ?", (last_iso,))
        else:
            c.execute("SELECT COUNT(*) FROM logs")
        cnt = c.fetchone()[0]
        conn.close()
        return cnt

    # ---------- Notifications & Messaging ----------
    def get_notifications(self, user_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT id, message, timestamp, read FROM notifications WHERE user_id=? ORDER BY timestamp DESC",
                  (user_id,))
        rows = c.fetchall()
        conn.close()
        return rows

    def count_unread_notifications(self, user_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND read=0", (user_id,))
        cnt = c.fetchone()[0]
        conn.close()
        return cnt

    def mark_notification_read(self, notif_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("UPDATE notifications SET read=1 WHERE id=?", (notif_id,))
        conn.commit()
        conn.close()

    def mark_all_notifications_read(self, user_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("UPDATE notifications SET read=1 WHERE user_id=?", (user_id,))
        conn.commit()
        conn.close()

    def get_all_users_except_self(self, current_user_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT id, username FROM users WHERE id != ? ORDER BY username", (current_user_id,))
        rows = c.fetchall()
        conn.close()
        return rows

    def send_message(self, sender_id, recipient_id, message):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("INSERT INTO messages (sender_id, recipient_id, message) VALUES (?, ?, ?)",
                  (sender_id, recipient_id, message))
        # add notification for recipient
        c.execute("INSERT INTO notifications (user_id, message) VALUES (?, ?)",
                  (recipient_id, f"New message from {self.get_username(sender_id)}"))
        conn.commit()
        conn.close()

    def get_messages(self, user_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("""
            SELECT m.id, u.username as sender, m.message, m.timestamp, m.read
            FROM messages m
            LEFT JOIN users u ON m.sender_id = u.id
            WHERE m.recipient_id=?
            ORDER BY m.timestamp DESC
        """, (user_id,))
        rows = c.fetchall()
        conn.close()
        return rows

    def mark_message_read(self, msg_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("UPDATE messages SET read=1 WHERE id=?", (msg_id,))
        conn.commit()
        conn.close()

    def mark_all_messages_read(self, user_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("UPDATE messages SET read=1 WHERE recipient_id=?", (user_id,))
        conn.commit()
        conn.close()

    def count_unread_messages(self, user_id):
        """Return how many unread messages a user has."""
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM messages WHERE recipient_id=? AND read=0", (user_id,))
        cnt = c.fetchone()[0]
        conn.close()
        return cnt

    def get_username(self, user_id):
        conn = self.get_conn()
        c = conn.cursor()
        c.execute("SELECT username FROM users WHERE id=?", (user_id,))
        r = c.fetchone()
        conn.close()
        return r[0] if r else str(user_id)
# -------------------- UI Helpers --------------------

def make_table_with_hscroll(parent, columns, col_widths, height=12):
    """
    Returns (frame, tree) where frame contains the Treeview and a vertical scrollbar.
    Caller should pack/place/grid the returned frame.
    """
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=columns, show="headings", height=height)
    for col in columns:
        w = col_widths.get(col, 120)
        anchor = "center" if col.lower() == "id" else "w"
        tree.heading(col, text=col)
        tree.column(col, width=w, anchor=anchor)
    yscroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=yscroll.set)
    tree.grid(row=0, column=0, sticky="nsew")
    yscroll.grid(row=0, column=1, sticky="ns")
    frame.grid_rowconfigure(0, weight=1)
    frame.grid_columnconfigure(0, weight=1)
    return frame, tree

def center_container(parent, widget):
    """
    Place `widget` centered inside parent using relative placement.
    Matches the centered layout of your v19 screenshot.
    """
    widget.place(relx=0.5, rely=0.5, anchor="center")


# -------------------- Main Application --------------------

class LoggerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Logger System")
        self.geometry("1100x700")
        self.resizable(False, False)
        self.last_admin_log_opened = None
        try:
            if os.path.exists(ICON_PATH):
                self.iconbitmap(ICON_PATH)
        except Exception:
            pass

        # small emoji icons used beside buttons (no external files)
        # You can change these to any emoji you prefer.
        self.ic_users = "👤"
        self.ic_logs = "📁"
        self.ic_feedback = "📝"
        self.ic_messages = "✉"
        self.ic_notifications = "🔔"
        self.ic_assign = "➕"
        self.ic_jobs = "🧰"
        self.ic_back = "⬅"

        self.db = Database()
        self.current_user = None

        # show initial setup or login
        if self.db.is_first_run():
            self.show_initial_setup()
        else:
            self.show_login()

    def clear_window(self):
        for w in self.winfo_children():
            w.destroy()
    # Create the Admin Log Page
    def show_admin_actions(self):
        self.last_admin_log_opened = datetime.now()
        self.clear_window()
        container = ttk.Frame(self)
        center_container(self, container)

        ttk.Label(container, text="Admin Activity Log", font=("Segoe UI", 22, "bold")).pack(pady=(0, 14))

        logs = self.db.get_admin_actions_log()

        if not logs:
            ttk.Label(container, text="No admin activity recorded yet.", font=("Segoe UI", 14)).pack(pady=10)
        else:
            tree = ttk.Treeview(container, columns=("time", "admin", "action"), show="headings", height=14)
            tree.heading("time", text="Timestamp")
            tree.heading("admin", text="Admin")
            tree.heading("action", text="Action")

            tree.column("time", width=200)
            tree.column("admin", width=200)
            tree.column("action", width=400)

            for row in logs:
                tree.insert("", "end", values=row)

            tree.pack(pady=8, padx=10)

        ttk.Button(container, text=f"{self.ic_back} Back", width=20, command=self.show_dashboard).pack(pady=12)


    # -------------------- First-time Setup --------------------
    def show_initial_setup(self):
        self.clear_window()
        container = ttk.Frame(self, padding=20)
        center_container(self, container)

        ttk.Label(container, text="Welcome to the Logger System", font=("Segoe UI", 20, "bold")).pack(pady=(0,10))
        box = ttk.LabelFrame(container, text="Initial Setup", padding=20)
        box.pack(pady=10)

        ttk.Label(box, text="Company Name:").grid(row=0, column=0, sticky="e", padx=6, pady=6)
        company_entry = ttk.Entry(box, width=36)
        company_entry.grid(row=0, column=1, pady=6)

        ttk.Label(box, text="Admin Username:").grid(row=1, column=0, sticky="e", padx=6, pady=6)
        admin_user_entry = ttk.Entry(box, width=36)
        admin_user_entry.grid(row=1, column=1, pady=6)

        ttk.Label(box, text="Admin Password:").grid(row=2, column=0, sticky="e", padx=6, pady=6)
        admin_pass_entry = ttk.Entry(box, width=36, show="*")
        admin_pass_entry.grid(row=2, column=1, pady=6)

        def do_init():
            cname = company_entry.get().strip()
            auser = admin_user_entry.get().strip()
            apw = admin_pass_entry.get().strip()
            if not cname or not auser or not apw:
                messagebox.showerror("Missing fields", "All fields are required.")
                return
            self.db.set_company_name(cname)
            self.db.create_admin(auser, apw)
            messagebox.showinfo("Initialized", "System initialized. Please log in.")
            self.show_login()

        ttk.Button(container, text="Initialize", command=do_init).pack(pady=(10,0))
        ttk.Label(container, text="v1 | Powered by Chuiki", font=("Segoe UI", 9, "italic")).pack(pady=(12,0))

    # -------------------- Login Screen (centered) --------------------
    def show_login(self):
        self.clear_window()
        container = ttk.Frame(self)
        center_container(self, container)

        title = ttk.Label(container, text=f"Welcome to {self.db.get_company_name()}", font=("Segoe UI", 26, "bold"))
        title.pack(pady=(0, 18))

        login_box = ttk.LabelFrame(container, text="Login", padding=18)
        login_box.pack()

        ttk.Label(login_box, text="Username:").grid(row=0, column=0, sticky="e", padx=6, pady=6)
        user_entry = ttk.Entry(login_box, width=36)
        user_entry.grid(row=0, column=1, pady=6)

        ttk.Label(login_box, text="Password:").grid(row=1, column=0, sticky="e", padx=6, pady=6)
        pass_entry = ttk.Entry(login_box, width=36, show="*")
        pass_entry.grid(row=1, column=1, pady=6)

        def do_login():
            username = user_entry.get().strip()
            password = pass_entry.get().strip()
            if not username or not password:
                messagebox.showerror("Login Failed", "Username and password required.")
                return
            res = self.db.check_login(username, password)
            if not res:
                messagebox.showerror("Login Failed", "Invalid credentials.")
                return
            uid, role = res
            self.current_user = {"id": uid, "username": username, "role": role}
            self.show_dashboard()

        ttk.Button(container, text="Login", command=do_login).pack(pady=(12,6))
        ttk.Label(container, text="v1 | Powered by Chuiki", font=("Segoe UI", 9, "italic")).pack(pady=(10,0))

    # -------------------- Dashboard (centered, with counters) --------------------
    def show_dashboard(self):
        self.clear_window()
        container = ttk.Frame(self)
        center_container(self, container)

        uname_display = self.current_user["username"].upper()
        ttk.Label(container, text=f"Welcome {uname_display}", font=("Segoe UI", 22, "bold")).pack(pady=(0, 14))

        role = self.current_user["role"]

        # Buttons container
        btn_box = ttk.Frame(container)
        btn_box.pack(pady=8)

        # -------- ADMIN DASHBOARD --------
        if role == "Admin":
            pending_fb = self.db.count_pending_feedback()
            new_logs = self.db.count_new_logs_since(self.current_user["id"])
            unread_msgs = self.db.count_unread_messages(self.current_user["id"])
            unread_notifs = self.db.count_unread_notifications(self.current_user["id"])

            fb_label = f"{self.ic_feedback} Feedback ({pending_fb})" if pending_fb > 0 else f"{self.ic_feedback} Feedback"
            logs_label = f"{self.ic_logs} Logs ({new_logs} new)" if new_logs > 0 else f"{self.ic_logs} Logs"
            msg_label = f"{self.ic_messages} Messages ({unread_msgs})" if unread_msgs > 0 else f"{self.ic_messages} Messages"
            notif_label = f"{self.ic_notifications} Notifications ({unread_notifs})" if unread_notifs > 0 else f"{self.ic_notifications} Notifications"

            ttk.Button(btn_box, text=f"{self.ic_users} Manage Users", width=36, command=self.show_manage_users).pack(pady=6)
            ttk.Button(btn_box, text=logs_label, width=36, command=self.show_logs).pack(pady=6)
            ttk.Button(btn_box, text=fb_label, width=36, command=self.show_feedback).pack(pady=6)
            ttk.Button(btn_box, text=msg_label, width=36, command=self.show_messages).pack(pady=6)
            ttk.Button(btn_box, text=notif_label, width=36, command=self.show_notifications).pack(pady=6)
            new_logs = self.db.count_new_admin_actions_since(self.last_admin_log_opened)
            logs_label = f"{self.ic_logs} Admin Activity Log ({new_logs} new)" if new_logs > 0 else f"{self.ic_logs} Admin Activity Log"
            ttk.Button(btn_box, text=logs_label, width=36, command=self.show_admin_actions).pack(pady=6)



        # -------- SERVICE COORDINATOR DASHBOARD --------
        elif role == "Service Coordinator":
            unread_msgs = self.db.count_unread_messages(self.current_user["id"])
            unread_notifs = self.db.count_unread_notifications(self.current_user["id"])

            msg_label = f"{self.ic_messages} Messages ({unread_msgs})" if unread_msgs > 0 else f"{self.ic_messages} Messages"
            notif_label = f"{self.ic_notifications} Notifications ({unread_notifs})" if unread_notifs > 0 else f"{self.ic_notifications} Notifications"

            ttk.Button(btn_box, text=f"{self.ic_assign} Assign Job", width=36, command=self.show_assign_job).pack(pady=6)
            ttk.Button(btn_box, text=msg_label, width=36, command=self.show_messages).pack(pady=6)
            ttk.Button(btn_box, text=notif_label, width=36, command=self.show_notifications).pack(pady=6)
            ttk.Button(btn_box, text=f"{self.ic_feedback} Feedback", width=36, command=self.show_feedback_submission).pack(pady=6)

        # -------- ENGINEER DASHBOARD --------
        elif role == "Engineer":
            unread_msgs = self.db.count_unread_messages(self.current_user["id"])
            unread_notifs = self.db.count_unread_notifications(self.current_user["id"])
            assigned_jobs = self.count_assigned_jobs(self.current_user["id"])

            jobs_label = f"{self.ic_jobs} My Jobs ({assigned_jobs})" if assigned_jobs > 0 else f"{self.ic_jobs} My Jobs"
            msg_label = f"{self.ic_messages} Messages ({unread_msgs})" if unread_msgs > 0 else f"{self.ic_messages} Messages"
            notif_label = f"{self.ic_notifications} Notifications ({unread_notifs})" if unread_notifs > 0 else f"{self.ic_notifications} Notifications"

            ttk.Button(btn_box, text=jobs_label, width=36, command=self.show_my_jobs).pack(pady=6)
            ttk.Button(btn_box, text=msg_label, width=36, command=self.show_messages).pack(pady=6)
            ttk.Button(btn_box, text=notif_label, width=36, command=self.show_notifications).pack(pady=6)
            ttk.Button(btn_box, text=f"{self.ic_feedback} Feedback", width=36, command=self.show_feedback_submission).pack(pady=6)

        # Logout button
        ttk.Button(container, text="Logout", command=self.logout).pack(pady=(12, 0))

    def logout(self):
        self.current_user = None
        self.show_login()

    # Stubs for methods implemented in later parts
    def show_manage_users(self): raise NotImplementedError
    def show_logs(self): raise NotImplementedError
    def show_feedback(self): raise NotImplementedError
    def show_messages(self): raise NotImplementedError
    def show_notifications(self): raise NotImplementedError
    def count_assigned_jobs(self, engineer_id):
        """Return how many active jobs (Assigned or Accepted) a given engineer currently has."""
        jobs = self.db.get_jobs_for_engineer(engineer_id)
        return sum(1 for j in jobs if j[3] in ("Assigned", "Accepted"))
    def show_feedback_submission(self): raise NotImplementedError
    # -------------------- Manage Users --------------------
    def show_manage_users(self):
        self.clear_window()
        container = ttk.Frame(self)
        center_container(self, container)

        ttk.Label(container, text="Manage Users", font=("Segoe UI", 22, "bold")).pack(pady=(0,14))

        # --- Table of Users ---
        cols = ("ID", "Username", "Role")
        table_frame, tree = make_table_with_hscroll(container, cols, {"ID": 60, "Username": 180, "Role": 140}, height=10)
        table_frame.pack(pady=6)

        def refresh_table():
            for row in tree.get_children():
                tree.delete(row)
            for uid, uname, role in self.db.get_users():
                tree.insert("", "end", values=(uid, uname, role))

        refresh_table()

        # --- Buttons ---
        btn_frame = ttk.Frame(container)
        btn_frame.pack(pady=12)

        def do_add_user():
            add_win = tk.Toplevel(self)
            add_win.title("Add User")
            add_win.geometry("400x320")
            add_win.resizable(False, False)

            frm = ttk.Frame(add_win, padding=14)
            frm.pack(expand=True, fill="both")

            ttk.Label(frm, text="Username:").grid(row=0, column=0, sticky="e", padx=6, pady=6)
            username_e = ttk.Entry(frm, width=28)
            username_e.grid(row=0, column=1, pady=6)

            ttk.Label(frm, text="Password:").grid(row=1, column=0, sticky="e", padx=6, pady=6)
            pw_e = ttk.Entry(frm, width=28, show="*")
            pw_e.grid(row=1, column=1, pady=6)

            ttk.Label(frm, text="Account Type:").grid(row=2, column=0, sticky="e", padx=6, pady=6)
            role_cb = ttk.Combobox(frm, values=["Admin","Service Coordinator","Engineer"], state="readonly", width=25)
            role_cb.grid(row=2, column=1, pady=6)
            role_cb.current(2)

            def submit_user():
                uname = username_e.get().strip()
                pw = pw_e.get().strip()
                role = role_cb.get().strip()
                if not uname or not pw or not role:
                    messagebox.showerror("Missing fields", "All fields are required.")
                    return
                try:
                    self.db.add_user(self.current_user["id"], uname, pw, role)
                    messagebox.showinfo("User Added", f"User '{uname}' added successfully.")
                    add_win.destroy()
                    refresh_table()
                except sqlite3.IntegrityError:
                    messagebox.showerror("Error", "Username already exists.")

            ttk.Button(frm, text="Add User", command=submit_user).grid(row=3, column=0, columnspan=2, pady=12)

        def do_modify_username():
            sel = tree.selection()
            if not sel:
                messagebox.showerror("Select a User", "Please select a user to modify.")
                return
            uid = tree.item(sel[0])["values"][0]
            old_username = tree.item(sel[0])["values"][1]
            new_username = simpledialog.askstring("Modify Username", f"Enter new username for {old_username}:")
            if new_username:
                self.db.modify_user(self.current_user["id"], uid, new_username)
                messagebox.showinfo("Updated", "Username updated successfully.")
                refresh_table()

        def do_modify_password():
            sel = tree.selection()
            if not sel:
                messagebox.showerror("Select a User", "Please select a user to modify.")
                return
            uid, uname, role = tree.item(sel[0])["values"]
            if uid == self.current_user["id"]:
                messagebox.showwarning("Not Allowed", "You cannot change your own password here.")
                return
            new_pw = simpledialog.askstring("Modify Password", f"Enter new password for {uname}:", show="*")
            if new_pw:
                self.db.reset_password(self.current_user["id"], uid, new_pw)
                messagebox.showinfo("Password Changed", f"Password updated successfully for {uname}.")

        def do_remove_user():
            sel = tree.selection()
            if not sel:
                messagebox.showerror("Select a User", "Please select a user to remove.")
                return
            uid, uname, role = tree.item(sel[0])["values"]
            if uid == self.current_user["id"]:
                messagebox.showwarning("Not Allowed", "You cannot remove your own account.")
                return
            if messagebox.askyesno("Confirm", f"Are you sure you want to remove '{uname}'?"):
                self.db.remove_user(self.current_user["id"], uid)
                messagebox.showinfo("Removed", f"User '{uname}' removed successfully.")
                refresh_table()

        ttk.Button(btn_frame, text=f"{self.ic_users} Add User", width=20, command=do_add_user).grid(row=0, column=0, padx=5, pady=5)
        ttk.Button(btn_frame, text=f"✏ Modify Username", width=20, command=do_modify_username).grid(row=0, column=1, padx=5, pady=5)
        ttk.Button(btn_frame, text=f"🔑 Modify Password", width=20, command=do_modify_password).grid(row=0, column=2, padx=5, pady=5)
        ttk.Button(btn_frame, text=f"🗑 Remove User", width=20, command=do_remove_user).grid(row=0, column=3, padx=5, pady=5)

        ttk.Button(container, text=f"{self.ic_back} Back", command=self.show_dashboard).pack(pady=(16,0))

    # -------------------- Logs --------------------
    def show_logs(self):
        self.clear_window()
        container = ttk.Frame(self)
        center_container(self, container)
        ttk.Label(container, text="System Logs", font=("Segoe UI", 22, "bold")).pack(pady=(0,14))

        cols = ("Timestamp", "User", "Job", "Log Entry")
        frame, tree = make_table_with_hscroll(container, cols, {"Timestamp": 160, "User": 140, "Job": 180, "Log Entry": 420}, height=16)
        frame.pack(pady=6)

        logs = self.db.get_all_logs()
        for lid, ts, uname, jobtitle, text in logs:
            tree.insert("", "end", values=(ts, uname or "-", jobtitle or "-", text))

        # Reset the new logs counter
        now_iso = datetime.now(timezone.utc).isoformat()
        self.db.set_last_logs_view(self.current_user["id"], now_iso)

        # Export logs as CSV
        def export_csv():
            path = filedialog.asksaveasfilename(title="Export Logs to CSV", defaultextension=".csv", filetypes=[("CSV Files","*.csv")])
            if not path:
                return
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(cols)
                for row in tree.get_children():
                    writer.writerow(tree.item(row)["values"])
            messagebox.showinfo("Exported", f"Logs exported successfully to {path}")

        ttk.Button(container, text="💾 Export to CSV", width=20, command=export_csv).pack(pady=8)
        ttk.Button(container, text=f"{self.ic_back} Back", command=self.show_dashboard).pack(pady=(10,0))

    # -------------------- Feedback --------------------
    def show_feedback(self):
        self.clear_window()
        container = ttk.Frame(self)
        center_container(self, container)
        ttk.Label(container, text="User Feedback", font=("Segoe UI", 22, "bold")).pack(pady=(0,14))

        cols = ("ID", "User", "Feedback", "Timestamp", "Status")
        frame, tree = make_table_with_hscroll(container, cols, {"ID": 50, "User": 120, "Feedback": 320, "Timestamp": 160, "Status": 100}, height=16)
        frame.pack(pady=6)

        def refresh_feedback():
            for r in tree.get_children():
                tree.delete(r)
            for fid, uname, fb_text, ts, status in self.db.get_feedback():
                tree.insert("", "end", values=(fid, uname, fb_text, ts, status))

        refresh_feedback()

        def mark_addressed():
            sel = tree.selection()
            if not sel:
                messagebox.showerror("Select Feedback", "Please select a feedback to mark as addressed.")
                return
            fid = tree.item(sel[0])["values"][0]
            self.db.mark_feedback_addressed(fid)
            messagebox.showinfo("Feedback", "Feedback marked as addressed.")
            refresh_feedback()

        ttk.Button(container, text="✅ Mark as Addressed", width=25, command=mark_addressed).pack(pady=8)
        ttk.Button(container, text=f"{self.ic_back} Back", command=self.show_dashboard).pack(pady=(10,0))
    # -------------------- Messaging --------------------
    def show_messages(self):
        self.clear_window()
        container = ttk.Frame(self)
        center_container(self, container)
        ttk.Label(container, text="Messages", font=("Segoe UI", 22, "bold")).pack(pady=(0,14))

        cols = ("ID", "Sender", "Message", "Timestamp", "Read")
        frame, tree = make_table_with_hscroll(container, cols, {"ID": 40, "Sender": 140, "Message": 360, "Timestamp": 160, "Read": 80}, height=16)
        frame.pack(pady=6)

        def refresh_messages():
            for r in tree.get_children():
                tree.delete(r)
            for mid, sender, msg, ts, read in self.db.get_messages(self.current_user["id"]):
                # Hide ID column from non-admins
                if self.current_user["role"] != "Admin":
                    mid = "-"
                tree.insert("", "end", values=(mid, sender, msg, ts, "Yes" if read else "No"))

        refresh_messages()

        # Send a new message
        def send_message_window():
            win = tk.Toplevel(self)
            win.title("Send Message")
            win.geometry("420x360")
            win.resizable(False, False)

            frm = ttk.Frame(win, padding=14)
            frm.pack(expand=True, fill="both")

            ttk.Label(frm, text="Recipient:").grid(row=0, column=0, sticky="e", padx=6, pady=6)
            users = self.db.get_all_users_except_self(self.current_user["id"])
            usernames = [u[1] for u in users]
            ids = {u[1]: u[0] for u in users}
            cb = ttk.Combobox(frm, values=usernames, state="readonly", width=30)
            cb.grid(row=0, column=1, pady=6)

            ttk.Label(frm, text="Message:").grid(row=1, column=0, sticky="ne", padx=6, pady=6)
            msg_box = ScrolledText(frm, width=60, height=8, wrap="word")
            msg_box.grid(row=1, column=1, pady=6)

            def do_send():
                sel_user = cb.get().strip()
                message_text = msg_box.get("1.0", "end").strip()
                if not sel_user or not message_text:
                    messagebox.showerror("Error", "Recipient and message required.")
                    return
                self.db.send_message(self.current_user["id"], ids[sel_user], message_text)
                messagebox.showinfo("Message Sent", f"Message sent to {sel_user}.")
                win.destroy()
                refresh_messages()

            ttk.Button(frm, text="📤 Send", width=20, command=do_send).grid(row=2, column=0, columnspan=2, pady=10)

        def mark_selected_message_read():
            selected = tree.selection()
            if not selected:
                messagebox.showerror("No Selection", "Select a message first.")
                return
            msg_id = tree.item(selected[0])["values"][0]  # assuming ID is column 0
            self.db.mark_message_read(msg_id)
            self.show_messages()


        def mark_read():
            sel = tree.selection()
            if not sel:
                messagebox.showerror("Select", "Select a message to mark as read.")
                return
            mid = tree.item(sel[0])["values"][0]
            if mid != "-":
                self.db.mark_message_read(mid)
            refresh_messages()

        def mark_all_read():
            self.db.mark_all_messages_read(self.current_user["id"])
            refresh_messages()

        btn_frame = ttk.Frame(container)
        btn_frame.pack(pady=10)
        ttk.Button(btn_frame, text="📨 New Message", width=18, command=send_message_window).grid(row=0, column=0, padx=6)
        ttk.Button(btn_frame, text="✅ Mark as Read", width=18, command=mark_read).grid(row=0, column=1, padx=6)
        ttk.Button(btn_frame, text="📬 Mark All Read", width=18, command=mark_all_read).grid(row=0, column=2, padx=6)

        ttk.Button(container, text=f"{self.ic_back} Back", command=self.show_dashboard).pack(pady=(12,0))

    # -------------------- Notifications --------------------
    def show_notifications(self):
        self.clear_window()
        container = ttk.Frame(self)
        center_container(self, container)
        ttk.Label(container, text="Notifications", font=("Segoe UI", 22, "bold")).pack(pady=(0,14))

        cols = ("ID", "Message", "Timestamp", "Read")
        frame, tree = make_table_with_hscroll(container, cols, {"ID": 40, "Message": 400, "Timestamp": 160, "Read": 80}, height=16)
        frame.pack(pady=6)

        def refresh_notifs():
            for r in tree.get_children():
                tree.delete(r)
            for nid, msg, ts, read in self.db.get_notifications(self.current_user["id"]):
                if self.current_user["role"] != "Admin":
                    nid = "-"
                tree.insert("", "end", values=(nid, msg, ts, "Yes" if read else "No"))

        refresh_notifs()

        def mark_notif_read():
            sel = tree.selection()
            if not sel:
                messagebox.showerror("Select", "Select a notification to mark as read.")
                return
            nid = tree.item(sel[0])["values"][0]
            if nid != "-":
                self.db.mark_notification_read(nid)
            refresh_notifs()

        def mark_all_notifs_read():
            self.db.mark_all_notifications_read(self.current_user["id"])
            refresh_notifs()

        btn_frame = ttk.Frame(container)
        btn_frame.pack(pady=10)
        ttk.Button(btn_frame, text="✅ Mark as Read", width=20, command=mark_notif_read).grid(row=0, column=0, padx=6)
        ttk.Button(btn_frame, text="📬 Mark All Read", width=20, command=mark_all_notifs_read).grid(row=0, column=1, padx=6)

        ttk.Button(container, text=f"{self.ic_back} Back", command=self.show_dashboard).pack(pady=(12,0))

    # -------------------- Feedback Submission (non-admin) --------------------
    def show_feedback_submission(self):
        self.clear_window()
        container = ttk.Frame(self)
        center_container(self, container)
        ttk.Label(container, text="Submit Feedback", font=("Segoe UI", 22, "bold")).pack(pady=(0,14))

        text_box = ScrolledText(container, width=60, height=12)
        text_box.pack(pady=10)

        def submit_feedback():
            txt = text_box.get("1.0", "end").strip()
            if not txt:
                messagebox.showerror("Empty", "Feedback cannot be empty.")
                return
            self.db.add_feedback(self.current_user["id"], txt)
            messagebox.showinfo("Feedback Submitted", "Your feedback has been submitted.")
            self.show_dashboard()

        ttk.Button(container, text="📤 Submit Feedback", width=28, command=submit_feedback).pack(pady=10)
        ttk.Button(container, text=f"{self.ic_back} Back", command=self.show_dashboard).pack(pady=(10,0))
    # -------------------- Messaging --------------------
    def show_messages(self):
        self.clear_window()
        container = ttk.Frame(self)
        center_container(self, container)
        ttk.Label(container, text="Messages", font=("Segoe UI", 22, "bold")).pack(pady=(0,14))

        cols = ("ID", "Sender", "Message", "Timestamp", "Read")
        frame, tree = make_table_with_hscroll(container, cols, {"ID": 40, "Sender": 140, "Message": 360, "Timestamp": 160, "Read": 80}, height=16)
        frame.pack(pady=6)

        def refresh_messages():
            for r in tree.get_children():
                tree.delete(r)
            for mid, sender, msg, ts, read in self.db.get_messages(self.current_user["id"]):
                # Hide ID column from non-admins
                if self.current_user["role"] != "Admin":
                    mid = "-"
                tree.insert("", "end", values=(mid, sender, msg, ts, "Yes" if read else "No"))

        refresh_messages()

        # Send a new message
        def send_message_window():
            win = tk.Toplevel(self)
            win.title("Send Message")
            win.geometry("420x360")
            win.resizable(False, False)

            frm = ttk.Frame(win, padding=14)
            frm.pack(expand=True, fill="both")

            ttk.Label(frm, text="Recipient:").grid(row=0, column=0, sticky="e", padx=6, pady=6)
            users = self.db.get_all_users_except_self(self.current_user["id"])
            usernames = [u[1] for u in users]
            ids = {u[1]: u[0] for u in users}
            cb = ttk.Combobox(frm, values=usernames, state="readonly", width=30)
            cb.grid(row=0, column=1, pady=6)

            ttk.Label(frm, text="Message:").grid(row=1, column=0, sticky="ne", padx=6, pady=6)
            msg_box = ScrolledText(frm, width=32, height=8)
            msg_box.grid(row=1, column=1, pady=6)

            def do_send():
                sel_user = cb.get().strip()
                message_text = msg_box.get("1.0", "end").strip()
                if not sel_user or not message_text:
                    messagebox.showerror("Error", "Recipient and message required.")
                    return
                self.db.send_message(self.current_user["id"], ids[sel_user], message_text)
                messagebox.showinfo("Message Sent", f"Message sent to {sel_user}.")
                win.destroy()
                refresh_messages()

            ttk.Button(frm, text="📤 Send", width=20, command=do_send).grid(row=2, column=0, columnspan=2, pady=10)

        def mark_read():
            sel = tree.selection()
            if not sel:
                messagebox.showerror("Select", "Select a message to mark as read.")
                return
            mid = tree.item(sel[0])["values"][0]
            if mid != "-":
                self.db.mark_message_read(mid)
            refresh_messages()

        def mark_all_read():
            self.db.mark_all_messages_read(self.current_user["id"])
            refresh_messages()

        btn_frame = ttk.Frame(container)
        btn_frame.pack(pady=10)
        ttk.Button(btn_frame, text="📨 New Message", width=18, command=send_message_window).grid(row=0, column=0, padx=6)
        ttk.Button(btn_frame, text="✅ Mark as Read", width=18, command=mark_read).grid(row=0, column=1, padx=6)
        ttk.Button(btn_frame, text="📬 Mark All Read", width=18, command=mark_all_read).grid(row=0, column=2, padx=6)

        ttk.Button(container, text=f"{self.ic_back} Back", command=self.show_dashboard).pack(pady=(12,0))

    # -------------------- Notifications --------------------
    def show_notifications(self):
        self.clear_window()
        container = ttk.Frame(self)
        center_container(self, container)
        ttk.Label(container, text="Notifications", font=("Segoe UI", 22, "bold")).pack(pady=(0,14))

        cols = ("ID", "Message", "Timestamp", "Read")
        frame, tree = make_table_with_hscroll(container, cols, {"ID": 40, "Message": 400, "Timestamp": 160, "Read": 80}, height=16)
        frame.pack(pady=6)

        def refresh_notifs():
            for r in tree.get_children():
                tree.delete(r)
            for nid, msg, ts, read in self.db.get_notifications(self.current_user["id"]):
                if self.current_user["role"] != "Admin":
                    nid = "-"
                tree.insert("", "end", values=(nid, msg, ts, "Yes" if read else "No"))

        refresh_notifs()

        def mark_notif_read():
            sel = tree.selection()
            if not sel:
                messagebox.showerror("Select", "Select a notification to mark as read.")
                return
            nid = tree.item(sel[0])["values"][0]
            if nid != "-":
                self.db.mark_notification_read(nid)
            refresh_notifs()

        def mark_all_notifs_read():
            self.db.mark_all_notifications_read(self.current_user["id"])
            refresh_notifs()

        btn_frame = ttk.Frame(container)
        btn_frame.pack(pady=10)
        ttk.Button(btn_frame, text="✅ Mark as Read", width=20, command=mark_notif_read).grid(row=0, column=0, padx=6)
        ttk.Button(btn_frame, text="📬 Mark All Read", width=20, command=mark_all_notifs_read).grid(row=0, column=1, padx=6)

        ttk.Button(container, text=f"{self.ic_back} Back", command=self.show_dashboard).pack(pady=(12,0))

    # -------------------- Feedback Submission (non-admin) --------------------
    def show_feedback_submission(self):
        self.clear_window()
        container = ttk.Frame(self)
        center_container(self, container)
        ttk.Label(container, text="Submit Feedback", font=("Segoe UI", 22, "bold")).pack(pady=(0,14))

        text_box = ScrolledText(container, width=60, height=12)
        text_box.pack(pady=10)

        def submit_feedback():
            txt = text_box.get("1.0", "end").strip()
            if not txt:
                messagebox.showerror("Empty", "Feedback cannot be empty.")
                return
            self.db.add_feedback(self.current_user["id"], txt)
            messagebox.showinfo("Feedback Submitted", "Your feedback has been submitted.")
            self.show_dashboard()

        ttk.Button(container, text="📤 Submit Feedback", width=28, command=submit_feedback).pack(pady=10)
        ttk.Button(container, text=f"{self.ic_back} Back", command=self.show_dashboard).pack(pady=(10,0))
    # -------------------- Final Helpers (optional exports, etc.) --------------------

    # In case we want a CSV export of users for admin use:
    def export_users_csv(self):
        path = filedialog.asksaveasfilename(
            title="Export Users to CSV", 
            defaultextension=".csv", 
            filetypes=[("CSV Files", "*.csv")]
        )
        if not path:
            return
        users = self.db.get_users()
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["ID", "Username", "Role"])
            for uid, uname, role in users:
                writer.writerow([uid, uname, role])
        messagebox.showinfo("Exported", f"Users exported to {path}")

    # -------------------- Job Assignment (Service Coordinator) --------------------
    def show_assign_job(self):
        self.clear_window()
        container = ttk.Frame(self)
        center_container(self, container)

        ttk.Label(container, text="Assign Job", font=("Segoe UI", 22, "bold")).pack(pady=(0,14))

        form = ttk.Frame(container)
        form.pack(pady=6)

        # Job title input
        ttk.Label(form, text="Job Title:").grid(row=0, column=0, sticky="e", padx=6, pady=6)
        title_e = ttk.Entry(form, width=50)
        title_e.grid(row=0, column=1, pady=6)

        # Job description input
        ttk.Label(form, text="Job Description:").grid(row=1, column=0, sticky="ne", padx=6, pady=6)
        desc_box = ScrolledText(form, width=50, height=6)
        desc_box.grid(row=1, column=1, pady=6)

        # Engineer dropdown with active job counts
        ttk.Label(form, text="Assign to Engineer:").grid(row=2, column=0, sticky="e", padx=6, pady=6)
        engineers = self.db.get_engineer_availability()  # (id, username, active_jobs)
        engineer_display = [f"{e[1]} ({e[2]} active jobs)" for e in engineers]
        engineer_ids = [e[0] for e in engineers]

        eng_var = tk.StringVar()
        eng_combo = ttk.Combobox(form, textvariable=eng_var, values=engineer_display, state="readonly", width=48)
        eng_combo.grid(row=2, column=1, pady=6)
        if engineer_display:
            eng_combo.current(0)

        # Assign job handler
        # Assign job handler function
        def do_assign():
            title = title_e.get().strip()
            desc = desc_box.get("1.0", "end").strip()
            sel = eng_combo.current()

            if not title or not desc or sel == -1:
                messagebox.showerror("Missing Data", "All fields are required.")
                return

            engineer_id = engineer_ids[sel]
            try:
                self.db.assign_job(title, desc, engineer_id)
            except Exception as e:
                messagebox.showerror("Error", f"Failed to assign job: {e}")
                return

            messagebox.showinfo("Success", f"Job assigned to {engineers[sel][1]} successfully.")
            self.show_assign_job()  # Refresh page
        # Buttons
        btn_frame = ttk.Frame(container)
        btn_frame.pack(pady=10)

        ttk.Button(btn_frame, text=f"{self.ic_assign} Assign Job", width=20, command=do_assign).grid(row=0, column=0, padx=6)
        ttk.Button(btn_frame, text=f"{self.ic_back} Back", width=12, command=self.show_dashboard).grid(row=0, column=1, padx=6)

    def show_my_jobs(self):
        self.clear_window()
        container = ttk.Frame(self)
        center_container(self, container)

        ttk.Label(container, text="My Jobs", font=("Segoe UI", 22, "bold")).pack(pady=(0, 14))

        # Fetch all jobs assigned to this engineer
        jobs = self.db.get_jobs_for_engineer(self.current_user["id"])

        if not jobs:
            ttk.Label(container, text="No jobs assigned.", font=("Segoe UI", 14)).pack(pady=10)
            ttk.Button(container, text=f"{self.ic_back} Back", command=self.show_dashboard).pack(pady=10)
            return

        # Job table
        tree = ttk.Treeview(
            container,
            columns=("id", "title", "desc", "status", "assigned"),
            show="headings",
            height=10
        )
        tree.heading("id", text="ID")  # We'll hide this column but still use it
        tree.heading("title", text="Title")
        tree.heading("desc", text="Description")
        tree.heading("status", text="Status")
        tree.heading("assigned", text="Assigned On")

        tree.column("id", width=0, stretch=False)  # ✅ Hide the ID column
        tree.column("title", width=200)
        tree.column("desc", width=300)
        tree.column("status", width=100)
        tree.column("assigned", width=150)

        for job in jobs:
            job_id = job[0] if len(job) > 0 else "—"
            title = job[1] if len(job) > 1 else "—"
            desc = job[2] if len(job) > 2 else "—"
            status = job[3] if len(job) > 3 else "—"
            assigned_on = job[4] if len(job) > 4 else "—"
            tree.insert("", "end", values=(job_id, title, desc, status, assigned_on))

        tree.pack(pady=8)

        # ✅ Button functions
        def get_selected_job_id():
            selected = tree.selection()
            if not selected:
                messagebox.showerror("No Selection", "Please select a job first.")
                return None
            return tree.item(selected[0])["values"][0]  # ✅ This is job_id now


        def accept_job():
            job_id = get_selected_job_id()
            if job_id:
                try:
                    self.db.update_job_status(job_id, "Accepted")
                    messagebox.showinfo("✅ Success", "Job marked as Accepted!")
                    self.show_my_jobs()
                except ValueError as e:
                    messagebox.showerror("Action Not Allowed", str(e))

        def reject_job():
            job_id = get_selected_job_id()
            if job_id:
                reason = simpledialog.askstring("Reject Job", "Provide a reason for rejecting this job:")
                if reason:
                    try:
                        self.db.reject_job(job_id, reason)
                        messagebox.showinfo("❌ Rejected", "Job has been rejected.")
                        self.show_my_jobs()
                    except ValueError as e:
                        messagebox.showerror("Action Not Allowed", str(e))

        def complete_job():
            job_id = get_selected_job_id()
            if job_id:
                note = simpledialog.askstring("Completion Note", "Add a note for this job (optional):")
                try:
                    self.db.mark_job_completed(job_id, note)
                    messagebox.showinfo("✔️ Completed", "Job marked as Completed!")
                    self.show_my_jobs()
                except ValueError as e:
                    messagebox.showerror("Action Not Allowed", str(e))

        # ✅ Action buttons
        btn_frame = ttk.Frame(container)
        btn_frame.pack(pady=10)

        ttk.Button(btn_frame, text="✅ Accept", width=15, command=accept_job).grid(row=0, column=0, padx=6)
        ttk.Button(btn_frame, text="❌ Reject", width=15, command=reject_job).grid(row=0, column=1, padx=6)
        ttk.Button(btn_frame, text="✔️ Complete", width=15, command=complete_job).grid(row=0, column=2, padx=6)

        # Back button
        ttk.Button(container, text=f"{self.ic_back} Back", command=self.show_dashboard).pack(pady=10)


    # Optional: Refresh dashboard programmatically
    def refresh_dashboard(self):
        self.show_dashboard()

# -------------------- Run the Application --------------------

if __name__ == "__main__":
    app = LoggerApp()
    app.mainloop()
