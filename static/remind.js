const sw = navigator.serviceWorker ? navigator.serviceWorker.register('/sw.js') : null;
const bell = document.getElementById('bell');
const toast = document.getElementById('toast');

if (bell) bell.onclick = async () => {
  if (!('Notification' in window)) return alert('This browser does not support notifications.');
  if (await Notification.requestPermission() === 'granted') {
    bell.textContent = 'Reminders on';
    if (self.FIREBASE && window.firebase) try {
      if (!firebase.apps.length) firebase.initializeApp(self.FIREBASE);
      const reg = await navigator.serviceWorker.ready;
      const token = await firebase.messaging().getToken({ vapidKey: self.FIREBASE.vapidKey, serviceWorkerRegistration: reg });
      await fetch('/device', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': CSRF }, body: JSON.stringify({ token }) });
    } catch (e) { alert('Push setup failed: ' + e.message); }
  }
};
function check() {
  if (!toast) return;
  for (const t of TASKS) {
    const left = new Date(`${t.d}T${t.t}`) - Date.now();
    const key = `r-${t.id}-${t.d}-${t.t}`;
    if (left > 0 && left <= 600000 && !localStorage.getItem(key)) {
      localStorage.setItem(key, 1);
      const body = `Your task ${t.title} starts in ${Math.ceil(left / 60000)} minutes. Get ready!`;
      toast.textContent = body;
      if (sw && window.Notification?.permission === 'granted')
        navigator.serviceWorker.ready.then(r => r.showNotification('LIFE QUEST', { body, tag: String(t.id).startsWith('e') ? String(t.id) : 't' + t.id }));
    }
  }
}
check(); setInterval(check, 15000);
