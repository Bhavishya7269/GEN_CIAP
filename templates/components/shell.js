(() => {
  const root = document.documentElement;
  const theme = document.querySelector('#theme-toggle');
  const menu = document.querySelector('#menu-toggle');
  const nav = document.querySelector('#main-nav');
  const system = window.matchMedia('(prefers-color-scheme: dark)');
  const dark = () => root.dataset.theme ? root.dataset.theme === 'dark' : system.matches;
  const sync = () => theme.setAttribute('aria-pressed', String(dark()));
  theme.hidden = menu.hidden = false;
  root.classList.add('enhanced');
  theme.onclick = () => {
    root.dataset.theme = dark() ? 'light' : 'dark';
    try { localStorage.setItem('campus-theme',root.dataset.theme) } catch {}
    sync();
  };
  sync();
  system.addEventListener('change',sync);
  function expand(value) {
    menu.setAttribute('aria-expanded',String(value));
    nav.classList.toggle('expanded',value);
  }
  menu.onclick = () => expand(menu.getAttribute('aria-expanded') !== 'true');
  nav.addEventListener('click',e => { if (e.target.closest('a')) expand(false) });
  document.addEventListener('keydown',e => {
    if (e.key === 'Escape' && nav.classList.contains('expanded')) { expand(false); menu.focus() }
  });
  document.querySelectorAll('.dismiss').forEach(b => b.onclick = () => b.closest('.toast').remove());
  // Countdown timers
  document.querySelectorAll('[data-countdown]').forEach(el => {
    const target = new Date(el.dataset.countdown).getTime();
    function tick() {
      const diff = target - Date.now();
      if (diff <= 0) { el.textContent = 'Started'; return; }
      const d = Math.floor(diff/86400000), h = Math.floor((diff%86400000)/3600000), m = Math.floor((diff%3600000)/60000);
      el.textContent = d>0?`${d}d ${h}h`:h>0?`${h}h ${m}m`:`${m}m`;
      setTimeout(tick, 30000);
    }
    tick();
  });
})();
