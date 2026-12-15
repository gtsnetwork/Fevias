import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta


class Database:
    def __init__(self, path):
        self.path = path
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)

    @contextmanager
    def connect(self):
        con = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA busy_timeout=30000")
        try:
            yield con
        finally:
            con.close()

    async def init(self):
        with self.connect() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS members(
                user_id INTEGER PRIMARY KEY, username TEXT, full_name TEXT NOT NULL,
                current_xp INTEGER NOT NULL DEFAULT 0 CHECK(current_xp >= 0),
                lifetime_xp INTEGER NOT NULL DEFAULT 0 CHECK(lifetime_xp >= 0),
                reputation INTEGER NOT NULL DEFAULT 0 CHECK(reputation >= 0),
                verified_contributions INTEGER NOT NULL DEFAULT 0,
                approved_rank INTEGER NOT NULL DEFAULT 1,
                joined_at TEXT NOT NULL, last_activity TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS xp_transfers(
                id INTEGER PRIMARY KEY AUTOINCREMENT, giver_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL, amount INTEGER NOT NULL CHECK(amount > 0),
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_transfer_giver_time ON xp_transfers(giver_id, created_at);
            CREATE TABLE IF NOT EXISTS reputation_events(
                id INTEGER PRIMARY KEY AUTOINCREMENT, giver_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS xp_events(
                id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id INTEGER NOT NULL,
                target_id INTEGER NOT NULL, amount INTEGER NOT NULL, reason TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_log(
                id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id INTEGER NOT NULL,
                target_id INTEGER, action TEXT NOT NULL, amount INTEGER NOT NULL DEFAULT 0,
                reason TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reports(
                id INTEGER PRIMARY KEY AUTOINCREMENT, reporter_id INTEGER NOT NULL,
                target_id INTEGER NOT NULL, reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL, resolved_by INTEGER, resolution TEXT
            );
            CREATE TABLE IF NOT EXISTS daily_claims(
                user_id INTEGER NOT NULL, claim_date TEXT NOT NULL,
                PRIMARY KEY(user_id, claim_date)
            );
            """)
    
    def register(self, user_id, username, full_name):
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as c:
            c.execute("""INSERT INTO members(user_id,username,full_name,joined_at,last_activity)
                VALUES(?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                username=excluded.username, full_name=excluded.full_name,
                last_activity=excluded.last_activity""",
                (user_id, username, full_name or "Member", now, now))
            return dict(c.execute("SELECT * FROM members WHERE user_id=?", (user_id,)).fetchone())

    def profile(self, user_id):
        with self.connect() as c:
            row = c.execute("SELECT * FROM members WHERE user_id=?", (user_id,)).fetchone()
            return dict(row) if row else None

    def member_by_username(self, username):
        with self.connect() as c:
            row = c.execute("SELECT * FROM members WHERE lower(username)=lower(?)", (username.lstrip("@"),)).fetchone()
            return type("TelegramMember", (), {"id": row["user_id"], "full_name": row["full_name"]}) if row else None

    def member_by_id(self, user_id):
        with self.connect() as c:
            row = c.execute("SELECT * FROM members WHERE user_id=?", (user_id,)).fetchone()
            return type("TelegramMember", (), {"id": row["user_id"], "full_name": row["full_name"]}) if row else None

    def leaderboard(self, limit=10):
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM members ORDER BY current_xp DESC,lifetime_xp DESC LIMIT ?", (limit,))]

    def claim_daily(self, user_id):
        today = datetime.now(timezone.utc).date().isoformat()
        with self.connect() as c:
            try:
                c.execute("BEGIN IMMEDIATE")
                c.execute("INSERT INTO daily_claims VALUES(?,?)", (user_id, today))
                c.execute("UPDATE members SET current_xp=current_xp+10,lifetime_xp=lifetime_xp+10,last_activity=? WHERE user_id=?", (datetime.now(timezone.utc).isoformat(), user_id))
                c.execute("INSERT INTO xp_events(actor_id,target_id,amount,reason,created_at) VALUES(?,?,?,?,?)", (user_id,user_id,10,"Daily participation",datetime.now(timezone.utc).isoformat()))
                c.commit()
                return True
            except sqlite3.IntegrityError:
                c.rollback()
                return False

    def transfer_xp(self, giver_id, receiver_id):
        if giver_id == receiver_id:
            return {"ok": False, "error": "self"}
        now = datetime.now(timezone.utc)
        with self.connect() as c:
            try:
                c.execute("BEGIN IMMEDIATE")
                giver = c.execute("SELECT current_xp FROM members WHERE user_id=?", (giver_id,)).fetchone()
                receiver = c.execute("SELECT user_id FROM members WHERE user_id=?", (receiver_id,)).fetchone()
                if not giver or not receiver:
                    c.rollback(); return {"ok":False,"error":"missing"}
                balance = giver["current_xp"]
                if balance < 20:
                    c.rollback(); return {"ok":False,"error":"low_balance"}
                amount = balance // 20
                if amount < 1:
                    c.rollback(); return {"ok":False,"error":"zero"}
                recent = c.execute("SELECT created_at FROM xp_transfers WHERE giver_id=? ORDER BY id DESC LIMIT 1", (giver_id,)).fetchone()
                if recent:
                    last = datetime.fromisoformat(recent["created_at"])
                    if now - last < timedelta(hours=24):
                        c.rollback(); return {"ok":False,"error":"cooldown"}
                updated = c.execute("UPDATE members SET current_xp=current_xp-?,last_activity=? WHERE user_id=? AND current_xp>=?", (amount,now.isoformat(),giver_id,amount))
                if updated.rowcount != 1:
                    c.rollback(); return {"ok":False,"error":"low_balance"}
                c.execute("UPDATE members SET current_xp=current_xp+?,last_activity=? WHERE user_id=?", (amount,now.isoformat(),receiver_id))
                c.execute("INSERT INTO xp_transfers(giver_id,receiver_id,amount,created_at) VALUES(?,?,?,?)", (giver_id,receiver_id,amount,now.isoformat()))
                c.commit()
                return {"ok":True,"amount":amount,"balance":balance-amount}
            except Exception:
                c.rollback()
                raise

    def give_rep(self, giver_id, receiver_id):
        now = datetime.now(timezone.utc)
        with self.connect() as c:
            try:
                c.execute("BEGIN IMMEDIATE")
                if not c.execute("SELECT 1 FROM members WHERE user_id=?", (receiver_id,)).fetchone():
                    c.rollback(); return False
                recent = c.execute("SELECT created_at FROM reputation_events WHERE giver_id=? AND receiver_id=? ORDER BY id DESC LIMIT 1", (giver_id,receiver_id)).fetchone()
                if recent and now - datetime.fromisoformat(recent["created_at"]) < timedelta(days=7):
                    c.rollback(); return False
                c.execute("INSERT INTO reputation_events(giver_id,receiver_id,created_at) VALUES(?,?,?)", (giver_id,receiver_id,now.isoformat()))
                c.execute("UPDATE members SET reputation=reputation+1 WHERE user_id=?", (receiver_id,))
                c.commit(); return True
            except Exception:
                c.rollback(); raise

    def adjust_xp(self, actor, target, amount, reason):
        with self.connect() as c:
            try:
                c.execute("BEGIN IMMEDIATE")
                row = c.execute("SELECT current_xp FROM members WHERE user_id=?", (target,)).fetchone()
                if not row or row["current_xp"] + amount < 0:
                    c.rollback(); return False
                c.execute("UPDATE members SET current_xp=current_xp+?,lifetime_xp=lifetime_xp+?,last_activity=? WHERE user_id=?", (amount,max(0,amount),datetime.now(timezone.utc).isoformat(),target))
                c.execute("INSERT INTO xp_events(actor_id,target_id,amount,reason,created_at) VALUES(?,?,?,?,?)", (actor,target,amount,reason,datetime.now(timezone.utc).isoformat()))
                c.execute("INSERT INTO audit_log(actor_id,target_id,action,amount,reason,created_at) VALUES(?,?,?,?,?,?)", (actor,target,"xp_adjust",amount,reason,datetime.now(timezone.utc).isoformat()))
                c.commit(); return True
            except Exception:
                c.rollback(); raise

    def adjust_rep(self, actor, target, amount, reason):
        with self.connect() as c:
            row = c.execute("SELECT reputation FROM members WHERE user_id=?", (target,)).fetchone()
            if not row or row["reputation"] + amount < 0: return False
            c.execute("UPDATE members SET reputation=reputation+? WHERE user_id=?", (amount,target))
            c.execute("INSERT INTO audit_log(actor_id,target_id,action,amount,reason,created_at) VALUES(?,?,?,?,?,?)", (actor,target,"rep_adjust",amount,reason,datetime.now(timezone.utc).isoformat()))
            return True

    def verify_contribution(self, actor, target, reason):
        with self.connect() as c:
            if not c.execute("SELECT 1 FROM members WHERE user_id=?", (target,)).fetchone(): return False
            now = datetime.now(timezone.utc).isoformat()
            c.execute("UPDATE members SET verified_contributions=verified_contributions+1,current_xp=current_xp+50,lifetime_xp=lifetime_xp+50,last_activity=? WHERE user_id=?", (now,target))
            c.execute("INSERT INTO xp_events(actor_id,target_id,amount,reason,created_at) VALUES(?,?,?,?,?)", (actor,target,50,"Verified contribution: "+reason,now))
            c.execute("INSERT INTO audit_log(actor_id,target_id,action,amount,reason,created_at) VALUES(?,?,?,?,?,?)", (actor,target,"verified_contribution",50,reason,now))
            return True

    def set_approved_rank(self, actor, target, rank, reason):
        with self.connect() as c:
            c.execute("UPDATE members SET approved_rank=? WHERE user_id=?", (rank,target))
            c.execute("INSERT INTO audit_log(actor_id,target_id,action,amount,reason,created_at) VALUES(?,?,?,?,?,?)", (actor,target,"rank_approval",rank,reason,datetime.now(timezone.utc).isoformat()))

    def audit(self, actor, target, action, amount, reason):
        with self.connect() as c:
            c.execute("INSERT INTO audit_log(actor_id,target_id,action,amount,reason,created_at) VALUES(?,?,?,?,?,?)", (actor,target,action,amount,reason,datetime.now(timezone.utc).isoformat()))

    def create_report(self, reporter, target, reason):
        with self.connect() as c:
            cur = c.execute("INSERT INTO reports(reporter_id,target_id,reason,created_at) VALUES(?,?,?,?)", (reporter,target,reason,datetime.now(timezone.utc).isoformat()))
            return cur.lastrowid

    def open_reports(self):
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM reports WHERE status='open' ORDER BY id DESC LIMIT 20")]

    def resolve_report(self, actor, report_id, resolution):
        with self.connect() as c:
            cur = c.execute("UPDATE reports SET status='resolved',resolved_by=?,resolution=? WHERE id=? AND status='open'", (actor,resolution,report_id))
            if cur.rowcount:
                c.execute("INSERT INTO audit_log(actor_id,action,reason,created_at) VALUES(?,?,?,?)", (actor,"report_resolved",f"Report #{report_id}: {resolution}",datetime.now(timezone.utc).isoformat()))
            return cur.rowcount > 0

    def history(self, user_id, transfers=False):
        with self.connect() as c:
            if transfers:
                rows = c.execute("SELECT * FROM xp_transfers WHERE giver_id=? OR receiver_id=? ORDER BY id DESC LIMIT 10", (user_id,user_id))
                return [f"#{r['id']} {r['giver_id']} → {r['receiver_id']}: {r['amount']} XP · {r['created_at']}" for r in rows]
            rows = c.execute("SELECT * FROM audit_log WHERE target_id=? OR actor_id=? ORDER BY id DESC LIMIT 10", (user_id,user_id))
            return [f"{r['action']} · actor {r['actor_id']} · target {r['target_id']} · {r['amount']} · {r['reason']} · {r['created_at']}" for r in rows]
