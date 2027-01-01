(() => {
  const toggle = document.getElementById('sidebar-toggle');
  const backdrop = document.getElementById('sidebar-backdrop');
  const navigation = document.getElementById('main-navigation');
  if (!toggle || !backdrop || !navigation) return;

  const body = document.body;
  const mobile = window.matchMedia('(max-width: 1099px)');
  const setExpanded = (expanded) => toggle.setAttribute('aria-expanded', String(expanded));
  const closeDrawer = () => {
    body.classList.remove('sidebar-open');
    setExpanded(false);
  };

  if (!mobile.matches && localStorage.getItem('life-quest-sidebar-collapsed') === 'true') {
    body.classList.add('sidebar-collapsed');
    setExpanded(false);
  }

  toggle.addEventListener('click', () => {
    if (mobile.matches) {
      const opened = body.classList.toggle('sidebar-open');
      setExpanded(opened);
    } else {
      const collapsed = body.classList.toggle('sidebar-collapsed');
      localStorage.setItem('life-quest-sidebar-collapsed', String(collapsed));
      setExpanded(!collapsed);
    }
  });

  backdrop.addEventListener('click', closeDrawer);
  navigation.querySelectorAll('a').forEach((link) => link.addEventListener('click', () => {
    if (mobile.matches) closeDrawer();
  }));
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') closeDrawer();
  });
  mobile.addEventListener('change', () => {
    closeDrawer();
    body.classList.toggle('sidebar-collapsed', !mobile.matches &&
      localStorage.getItem('life-quest-sidebar-collapsed') === 'true');
  });
})();
