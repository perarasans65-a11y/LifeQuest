import csv, io
from datetime import date, datetime, timedelta
from flask import render_template, request, redirect, url_for, abort, Response, send_from_directory
from flask_login import login_required, current_user
import os
from flask import render_template, request, redirect, url_for, flash, session
from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash
import os, secrets
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import uuid4
import mysql.connector
from flask import Flask, render_template, request, redirect, url_for, flash, abort, send_from_directory, session
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_wtf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024
CSRFProtect(app)
login = LoginManager(app)
login.login_view = "signin"
login.login_message = None

def db(sql, args=()):
    con = mysql.connector.connect(host="localhost", user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""), database="life_quest")
    try:
        cur = con.cursor(dictionary=True)
        cur.execute(sql, args)
        if cur.with_rows:
            return cur.fetchall()
        con.commit()
    finally:
        con.close()

def ensure_account_settings_schema():
    if app.extensions.get("account_settings_schema_ready"):
        return

    for column, definition in {
        "age": "SMALLINT UNSIGNED NULL",
        "weight_kg": "DECIMAL(6,2) NULL",
        "height_cm": "DECIMAL(6,2) NULL",
        "avatar": "VARCHAR(255) NULL",
        "bio": "TEXT NULL",
    }.items():
        if not db("SHOW COLUMNS FROM users LIKE %s", (column,)):
            db(f"ALTER TABLE users ADD COLUMN {column} {definition}")

    for column, definition in {
        "dark_mode": "TINYINT(1) NOT NULL DEFAULT 0",
        "theme": "VARCHAR(16) NOT NULL DEFAULT 'blue'",
        "compact_mode": "TINYINT(1) NOT NULL DEFAULT 0",
    }.items():
        if not db("SHOW COLUMNS FROM settings LIKE %s", (column,)):
            db(f"ALTER TABLE settings ADD COLUMN {column} {definition}")

    app.extensions["account_settings_schema_ready"] = True

@app.before_request
def migrate_account_settings():
    if current_user.is_authenticated:
        ensure_account_settings_schema()

class User(UserMixin):
    def __init__(self, row):
        self.__dict__.update(row)

@login.user_loader
def load_user(uid):
    rows = db("SELECT * FROM users WHERE id=%s", (uid,))
    return User(rows[0]) if rows else None

def my_tasks():
    rows = db("""SELECT id,title,description,priority,category,status,
        DATE_FORMAT(task_date,'%Y-%m-%d') d, TIME_FORMAT(task_time,'%H:%i') t
        FROM tasks WHERE user_id=%s ORDER BY task_date,task_time""", (current_user.id,))
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    for r in rows:
        r["overdue"] = r["status"] != "Completed" and f'{r["d"]} {r["t"]}' < now
    return rows

@app.route("/register", methods=["GET", "POST"])
def register():
    f = request.form
    if request.method == "POST":
        email = f["email"].strip().lower()
        if len(f["password"]) < 8 or f["password"] != f["confirm"]:
            flash("Passwords must match and be at least 8 characters.")
        else:
            try:
                db("INSERT INTO users(name,email,mobile,password_hash) VALUES(%s,%s,%s,%s)",
                   (f["name"].strip(), email, f["mobile"], generate_password_hash(f["password"])))
                flash("Account created. Log in to continue.")
                return redirect(url_for("signin"))
            except mysql.connector.IntegrityError:
                flash("That email is already registered.")
    return render_template("auth.html", register=True)

@app.route("/login", methods=["GET", "POST"])
def signin():
    if request.method == "POST":
        rows = db("SELECT * FROM users WHERE email=%s", (request.form["email"].strip().lower(),))
        if rows and check_password_hash(rows[0]["password_hash"], request.form["password"]):
            login_user(User(rows[0]))
            return redirect(url_for("dashboard"))
        flash("Email or password is incorrect.")
    return render_template("auth.html", register=False)

@app.post("/logout")
@login_required
def signout():
    if session.get("device"):
        db("DELETE FROM device_tokens WHERE token=%s AND user_id=%s", (session.pop("device"), current_user.id))
    logout_user()
    return redirect(url_for("signin"))

@app.route("/")
@login_required
def dashboard():
    tasks, today = my_tasks(), date.today()
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    done = [sum(t["d"] == str(d) and t["status"] == "Completed" for t in tasks) for d in days]
    return render_template("dashboard.html", tasks=tasks, today=str(today),
        completed=sum(t["status"] == "Completed" for t in tasks),
        labels=[d.strftime("%a") for d in days], done=done)

@app.route("/dailywork", methods=["GET", "POST"])
@app.route("/dailywork/<int:tid>", methods=["GET", "POST"])
@login_required
def tasks(tid=None):
    rows = my_tasks()
    edit = next((r for r in rows if r["id"] == tid), None)
    if tid and not edit:
        abort(404)
    if request.method == "POST":
        v = [request.form[k] for k in ("title", "description", "d", "t", "priority", "category", "status")]
        if edit:
            db("""UPDATE tasks SET title=%s,description=%s,task_date=%s,task_time=%s,priority=%s,
               category=%s,status=%s WHERE id=%s AND user_id=%s""", (*v, tid, current_user.id))
        else:
            db("""INSERT INTO tasks(title,description,task_date,task_time,priority,category,status,user_id)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""", (*v, current_user.id))
        return redirect(url_for("tasks"))
    return render_template("tasks.html", tasks=rows, edit=edit, today=str(date.today()))

@app.post("/task/<int:tid>/<action>")
@login_required
def task_action(tid, action):
    if action == "done":
        db("UPDATE tasks SET status='Completed' WHERE id=%s AND user_id=%s", (tid, current_user.id))
    elif action == "delete":
        db("DELETE FROM tasks WHERE id=%s AND user_id=%s", (tid, current_user.id))
    return redirect(url_for("tasks"))

@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    f = request.form
    if request.method == "POST":
        try:
            age = int(f["age"]) if f.get("age", "").strip() else None
            weight = Decimal(f["weight_kg"]) if f.get("weight_kg", "").strip() else None
            height = Decimal(f["height_cm"]) if f.get("height_cm", "").strip() else None
            if age is not None and not 1 <= age <= 120:
                raise ValueError
            if weight is not None and (not weight.is_finite() or not 1 <= weight <= 500):
                raise ValueError
            if height is not None and (not height.is_finite() or not 30 <= height <= 300):
                raise ValueError
        except (InvalidOperation, ValueError):
            flash("Enter a valid age, weight, and height.")
            return redirect(url_for("profile"))

        old_password = f.get("old", "")
        new_password = f.get("new", "")
        confirm_password = f.get("confirm", "")
        password_hash = None
        if old_password or new_password or confirm_password:
            if (len(new_password) < 8 or new_password != confirm_password
                    or not check_password_hash(current_user.password_hash, old_password)):
                flash("Password not changed. Enter your current password and matching new passwords of 8+ characters.")
                return redirect(url_for("profile"))
            password_hash = generate_password_hash(new_password)

        avatar = request.files.get("avatar")
        avatar_path = current_user.avatar
        saved_avatar = None
        if avatar and avatar.filename:
            filename = secure_filename(avatar.filename)
            extension = os.path.splitext(filename)[1].lower()
            allowed_types = {
                ".jpg": ("image/jpeg", lambda data: data.startswith(b"\xff\xd8\xff")),
                ".jpeg": ("image/jpeg", lambda data: data.startswith(b"\xff\xd8\xff")),
                ".png": ("image/png", lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
                ".webp": ("image/webp", lambda data: len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"),
            }
            image_type = allowed_types.get(extension)
            content = avatar.stream.read(app.config["MAX_CONTENT_LENGTH"] + 1)
            if (not image_type or len(content) > app.config["MAX_CONTENT_LENGTH"]
                    or avatar.mimetype != image_type[0] or not image_type[1](content)):
                flash("Choose a valid JPG, PNG, or WebP image no larger than 4 MB.")
                return redirect(url_for("profile"))

            avatar_name = f"{uuid4().hex}{extension}"
            avatar_path = os.path.join("uploads", "avatars", avatar_name).replace("\\", "/")
            avatar_dir = os.path.join(app.static_folder, "uploads", "avatars")
            os.makedirs(avatar_dir, exist_ok=True)
            saved_avatar = os.path.join(avatar_dir, avatar_name)
            with open(saved_avatar, "wb") as image_file:
                image_file.write(content)

        try:
            db("""UPDATE users SET name=%s,mobile=%s,age=%s,weight_kg=%s,height_cm=%s,
                  bio=%s,avatar=%s,password_hash=COALESCE(%s,password_hash) WHERE id=%s""",
               (f["name"].strip(), f["mobile"].strip(), age, weight, height,
                f.get("bio", "").strip(), avatar_path, password_hash, current_user.id))
        except mysql.connector.Error:
            if saved_avatar and os.path.isfile(saved_avatar):
                os.remove(saved_avatar)
            raise

        old_avatar = current_user.avatar
        if saved_avatar and old_avatar and old_avatar.startswith("uploads/avatars/"):
            old_path = os.path.abspath(os.path.join(app.static_folder, old_avatar))
            avatar_root = os.path.abspath(os.path.join(app.static_folder, "uploads", "avatars"))
            if old_path.startswith(avatar_root + os.sep) and os.path.isfile(old_path):
                os.remove(old_path)
        flash("Profile saved.")
        return redirect(url_for("profile"))
    return render_template("profile.html")

@app.context_processor
def reminders():
    if not current_user.is_authenticated:
        return {}
    return {"reminders": [{k: t[k] for k in ("id", "title", "d", "t")}
                          for t in my_tasks() if t["status"] != "Completed"]}

@app.route("/sw.js")
def sw():
    return send_from_directory("static", "sw.js")

P = ["Personal","Career","Education","Financial","Health"]
C = ["Food","Transport","Shopping","Education","Health","Entertainment","Bills","Others","Salary"]
# key: (page title, date column, fields)   field: (column, type or choices)
M = {
 "habits": ("my habit", None, [("name","text")]),
 "goals": ("My Goal", "start_date", [("title","text"),("description","area"),("category",P),("start_date","date"),("target_date","date"),("progress","number"),("status",["Active","Pending","Completed"])]),
 "expense": ("expense", "entry_date", [("kind",["Expense","Income"]),("entry_date","date"),("amount","number"),("category",C),("description","text"),("method",["Cash","UPI","Card","Bank"])]),
 "walks": ("Walking", "entry_date", [("entry_date","date"),("start_time","time"),("minutes","number"),("km","number"),("steps","number"),("calories","number")]),
 "exercise": ("Exercise", "entry_date", [("name","text"),("category",["Running","Cycling","Gym","Yoga","Stretching","Home Workout","Other"]),("minutes","number"),("entry_date","date"),("notes","area")]),
 "water": ("Water", "entry_date", [("entry_date","date"),("ml","number")]),
 "sleep": ("Sleep", "entry_date", [("entry_date","date"),("bedtime","time"),("wake_time","time")]),
 "events": ("Events", "entry_date", [("title","text"),("description","area"),("entry_date","date"),("event_time","time")]),
}
OPTIONAL = {"description","notes","calories","steps"}

def register_modules(app, db):
    def rows(table, order="id DESC"):
        out = db(f"SELECT * FROM {table} WHERE user_id=%s ORDER BY {order}", (current_user.id,))
        for r in out:
            for k, v in r.items():
                if isinstance(v, timedelta): r[k] = f"{v.seconds//3600:02}:{v.seconds//60%60:02}"
                elif isinstance(v, date): r[k] = str(v)
        return out

    def habit_stats():
        today, out = date.today(), []
        logs = db("SELECT habit_id,log_date FROM habit_logs JOIN habits h ON h.id=habit_id WHERE user_id=%s", (current_user.id,))
        for h in rows("habits"):
            days = {l["log_date"] for l in logs if l["habit_id"] == h["id"]}
            best = run = 0; prev = None
            for d in sorted(days):
                run = run + 1 if prev and (d - prev).days == 1 else 1
                best, prev = max(best, run), d
            d = today if today in days else today - timedelta(1)
            cur = 0
            while d in days: cur, d = cur + 1, d - timedelta(1)
            h.update(done=today in days, current=cur, best=best,
                     week=sum(0 <= (today-x).days < 7 for x in days),
                     month=sum(0 <= (today-x).days < 30 for x in days))
            out.append(h)
        return out

    def summary(start, end):
        a, b = str(start), str(end)
        def pick(t, col="entry_date"):
            return [r for r in rows(t) if a <= r[col] <= b]
        money = pick("expense")
        spent = [r for r in money if r["kind"] == "Expense"]
        tasks = pick("tasks", "task_date")
        n = (end - start).days + 1
        habits = rows("habits")
        logs = db("SELECT COUNT(*) n FROM habit_logs JOIN habits h ON h.id=habit_id WHERE user_id=%s AND log_date BETWEEN %s AND %s", (current_user.id, a, b))[0]["n"]
        sleep = [((datetime.strptime(r["wake_time"],"%H:%M") - datetime.strptime(r["bedtime"],"%H:%M")).seconds/3600) for r in pick("sleep")]
        days = [str(start + timedelta(i)) for i in range(n)]
        cats = {}
        for r in spent: cats[r["category"]] = cats.get(r["category"], 0) + float(r["amount"])
        income = sum(float(r["amount"]) for r in money if r["kind"] == "Income")
        out = sum(cats.values())
        return {"stats": {"Tasks": len(tasks), "Completed tasks": sum(t["status"]=="Completed" for t in tasks),
            "Habit completion %": round(100*logs/(n*len(habits))) if habits else 0,
            "Income": income, "Expenses": out, "Savings": income-out,
            "Walking km": float(sum(r["km"] for r in pick("walks"))),
            "Exercise min": int(sum(r["minutes"] for r in pick("exercise"))),
            "Water ml": int(sum(r["ml"] for r in pick("water"))),
            "Average sleep h": round(sum(sleep)/len(sleep),1) if sleep else 0},
          "cats": cats, "days": days,
          "done": [sum(t["status"]=="Completed" and t["task_date"]==d for t in tasks) for d in days],
          "km": [float(sum(r["km"] for r in rows("walks") if r["entry_date"]==d)) for d in days],
          "daily": [sum(float(r["amount"]) for r in spent if r["entry_date"]==d) for d in days],
          "goals": {g["title"]: g["progress"] for g in rows("goals")}}

    def user_settings():
        r = db("SELECT water_goal,dark_mode,theme,compact_mode FROM settings WHERE user_id=%s", (current_user.id,))
        return r[0] if r else {"water_goal": 2000, "dark_mode": 0, "theme": "blue", "compact_mode": 0}

    def water_goal():
        return user_settings()["water_goal"]

    @app.route("/m/<key>", methods=["GET","POST"])
    @app.route("/m/<key>/<int:rid>", methods=["GET","POST"])
    @login_required
    def module(key, rid=None):
        if key not in M: abort(404)
        title, col, fields = M[key]
        data = habit_stats() if key == "habits" else rows(key, f"{col} DESC,id DESC")
        edit = next((r for r in data if r["id"] == rid), None)
        if rid and not edit: abort(404)
        if request.method == "POST":
            names = [f for f,_ in fields]
            vals = [request.form.get(f) or None for f in names]
            if edit:
                db(f"UPDATE {key} SET {','.join(f+'=%s' for f in names)} WHERE id=%s AND user_id=%s", (*vals, rid, current_user.id))
            else:
                db(f"INSERT INTO {key}({','.join(names)},user_id) VALUES({'%s,'*len(names)}%s)", (*vals, current_user.id))
            return redirect(url_for("module", key=key))
        return render_template("module.html", key=key, title=title, fields=fields, data=data, edit=edit,
            today=str(date.today()), optional=OPTIONAL, info=summary(date.today(), date.today())["stats"], goal=water_goal(),
            money={k: sum(r["amount"] for r in data if r.get("kind")==k) for k in ("Income","Expense")})

    @app.post("/m/<key>/<int:rid>/delete")
    @login_required
    def remove(key, rid):
        if key not in M: abort(404)
        db(f"DELETE FROM {key} WHERE id=%s AND user_id=%s", (rid, current_user.id))
        return redirect(url_for("module", key=key))

    @app.post("/habit/<int:hid>/toggle")
    @login_required
    def toggle(hid):
        if not db("SELECT id FROM habits WHERE id=%s AND user_id=%s", (hid, current_user.id)): abort(404)
        args = (hid, date.today())
        if db("SELECT 1 FROM habit_logs WHERE habit_id=%s AND log_date=%s", args):
            db("DELETE FROM habit_logs WHERE habit_id=%s AND log_date=%s", args)
        else:
            db("INSERT INTO habit_logs VALUES(%s,%s)", args)
        return redirect(url_for("module", key="habits"))

    @app.route("/reports")
    @login_required
    def reports():
        period = request.args.get("period", "week")
        end = date.fromisoformat(request.args.get("d") or str(date.today()))
        start = end if period == "day" else end - timedelta(6) if period == "week" else end.replace(day=1)
        s = summary(start, end)
        if request.args.get("export"):
            buf = io.StringIO()
            csv.writer(buf).writerows([("From",start),("To",end), *s["stats"].items()])
            return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition":"attachment; filename=report.csv"})
        return render_template("reports.html", s=s, period=period, end=end)

    @app.route("/settings", methods=["GET","POST"])
    @login_required
    def settings():
        if request.method == "POST":
            try:
                goal = int(request.form["water_goal"])
            except (KeyError, ValueError):
                flash("Enter a valid daily water goal.")
                return redirect(url_for("settings"))
            theme = request.form.get("theme", "blue")
            if not 250 <= goal <= 10000 or theme not in {"blue", "green", "violet"}:
                flash("Choose a water goal from 250 to 10,000 ml and a valid theme.")
                return redirect(url_for("settings"))
            db("""INSERT INTO settings(user_id,water_goal,dark_mode,theme,compact_mode)
                  VALUES(%s,%s,%s,%s,%s)
                  ON DUPLICATE KEY UPDATE water_goal=VALUES(water_goal),
                  dark_mode=VALUES(dark_mode),theme=VALUES(theme),compact_mode=VALUES(compact_mode)""",
               (current_user.id, goal, int(request.form.get("dark_mode") == "on"),
                theme, int(request.form.get("compact_mode") == "on")))
            return redirect(url_for("settings"))
        return render_template("settings.html", preferences=user_settings())

    @app.route("/search")
    @login_required
    def search():
        q = request.args.get("q", "").strip().lower()
        hits = [(k, r) for k in ["tasks", *M] for r in rows(k)
                if q and q in " ".join(str(v) for c,v in r.items() if c not in ("id","user_id")).lower()]
        return render_template("search.html", hits=hits, q=q, M=M)

    @app.route("/<any('manifest.json','icon-192.png','icon-512.png'):name>")
    def pwa(name):
        return send_from_directory("static", name)

    @app.context_processor
    def extra():
        if not current_user.is_authenticated: return {}
        today = date.today()
        preferences = db("SELECT dark_mode,theme,compact_mode FROM settings WHERE user_id=%s",
                         (current_user.id,))
        preferences = preferences[0] if preferences else {"dark_mode": 0, "theme": "blue", "compact_mode": 0}
        return {"now": today.strftime("%a, %d %b %Y"), "week": lambda: summary(today-timedelta(6), today),
                "month": lambda: summary(today.replace(day=1), today),
                "day": lambda: summary(today, today),
                "event_reminders": [{"id":f'e{e["id"]}',"title":e["title"],"d":e["entry_date"],"t":e["event_time"]} for e in rows("events")],
                "dark_mode": bool(preferences["dark_mode"]), "theme": preferences["theme"],
                "compact_mode": bool(preferences["compact_mode"])}




def register_services(app, db):
    @app.post("/device")
    @login_required
    def device():
        token = request.get_json()["token"][:512]
        db("REPLACE INTO device_tokens VALUES(%s,%s)", (token, current_user.id))
        session["device"] = token
        return "", 204


def register_password_reset_routes(app, db):
    @app.route("/forgot", methods=["GET", "POST"])
    def forgot():
        if current_user.is_authenticated:
            return redirect(url_for("reset_password"))
        flash("To change your password, sign in and confirm your current password.")
        return redirect(url_for("signin"))

    @app.route("/reset-password", methods=["GET", "POST"])
    @login_required
    def reset_password():
        if request.method == "POST":
            current_password = request.form.get("current_password", "")
            password = request.form.get("password", "")
            confirm = request.form.get("confirm", "")
            if not check_password_hash(current_user.password_hash, current_password):
                flash("Your current password is incorrect.")
                return redirect(url_for("reset_password"))
            if len(password) < 8 or password != confirm:
                flash("New passwords must match and be at least 8 characters.")
                return redirect(url_for("reset_password"))
            db("UPDATE users SET password_hash=%s WHERE id=%s",
               (generate_password_hash(password), current_user.id))
            flash("Password changed successfully.")
            return redirect(url_for("profile"))
        return render_template("reset.html")


register_modules(app, db)
register_password_reset_routes(app, db)
register_services(app, db)

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1")
