1. Start WAMP and run schema.sql in MySQL Workbench (one file, safe to run again).
2. pip install -r requirements.txt
3. Set SECRET_KEY (and DB_USER / DB_PASSWORD if needed).
4. python app.py, then open http://127.0.0.1:5000
Use one time zone for server and device.

Existing databases automatically add the profile and appearance preference fields
the first time an account signs in. Existing profile and wellness records are preserved.
The sidebar can be collapsed on desktop or opened as a drawer on smaller screens.
Calendar and Journal pages are no longer part of the app; their database records remain intact.

Push setup
- Password changes are available to signed-in users from Profile and require the current password.
- Push: create a Firebase project and web app, fill static/firebase-config.js (Web Push key is under Cloud Messaging),
  save the service account key as serviceAccount.json in this folder (keep it private), then run: python push.py
  Use the same SECRET_KEY, DB settings and time zone as app.py. Phones need HTTPS.
  Tap "Turn on reminders" on each device, and again after logging back in.
