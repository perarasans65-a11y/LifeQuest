importScripts('/static/firebase-config.js');
if (self.FIREBASE) {
  importScripts('https://www.gstatic.com/firebasejs/10.12.2/firebase-app-compat.js',
                'https://www.gstatic.com/firebasejs/10.12.2/firebase-messaging-compat.js');
  firebase.initializeApp(self.FIREBASE);
  firebase.messaging().onBackgroundMessage(({data}) =>
    self.registration.showNotification('LIFE QUEST', {body: data.body, tag: data.tag}));
}
self.addEventListener('notificationclick', e => { e.notification.close(); e.waitUntil(clients.openWindow('/')); });
