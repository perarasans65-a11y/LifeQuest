"""Run beside app.py: sends reminders 10 minutes before tasks and events."""
import time
import firebase_admin
from firebase_admin import credentials, messaging
from app import db

firebase_admin.initialize_app(credentials.Certificate("serviceAccount.json"))
DUE = """SELECT CONCAT(%s,id,'-',{d},'-',{t}) k, id, user_id, title FROM {table}
 WHERE TIMESTAMP({d},{t}) > NOW() AND TIMESTAMP({d},{t}) <= NOW() + INTERVAL 10 MINUTE {extra}"""

while True:
    try:
        for kind, table, d, t, extra in [("t","tasks","task_date","task_time","AND status<>'Completed'"),
                                          ("e","events","entry_date","event_time","")]:
            for r in db(DUE.format(table=table, d=d, t=t, extra=extra), (kind,)):
                if db("SELECT 1 FROM sent_reminders WHERE k=%s", (r["k"],)):
                    continue
                devices = db("SELECT token FROM device_tokens WHERE user_id=%s", (r["user_id"],))
                sent = False
                for x in devices:
                    try:
                        messaging.send(messaging.Message(token=x["token"], data={
                            "tag": f"{kind}{r['id']}", "body": f"{r['title']} starts within 10 minutes. Get ready!"},
                            webpush=messaging.WebpushConfig(headers={"Urgency": "high", "TTL": "600"})))
                        sent = True
                    except messaging.UnregisteredError:
                        db("DELETE FROM device_tokens WHERE token=%s", (x["token"],))
                    except Exception as err:
                        print("Send failed:", err)
                if sent:
                    db("INSERT INTO sent_reminders VALUES(%s)", (r["k"],))
    except Exception as err:
        print("Reminder check failed:", err)
    time.sleep(30)
