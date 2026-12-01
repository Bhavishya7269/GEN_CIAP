(() => {
  const root = document.documentElement;
  const theme = document.querySelector('#theme-toggle');
  const menu = document.querySelector('#menu-toggle');
  const nav = document.querySelector('#main-nav');
  const topbar = document.querySelector('.topbar');
  const progress = document.querySelector('#scroll-progress');
  const system = window.matchMedia('(prefers-color-scheme: dark)');
  const reduced = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const dark = () => root.dataset.theme ? root.dataset.theme === 'dark' : system.matches;
  const sync = () => theme.setAttribute('aria-pressed', String(dark()));
  theme.hidden = menu.hidden = false;
  root.classList.add('enhanced');
  theme.onclick = () => {
    if (!reduced()) {
      root.classList.add('theme-transition');
      setTimeout(() => root.classList.remove('theme-transition'), 340);
    }
    root.dataset.theme = dark() ? 'light' : 'dark';
    try { localStorage.setItem('campus-theme', root.dataset.theme) } catch {}
    sync();
  };
  sync();
  system.addEventListener('change', sync);
  function expand(value) {
    menu.setAttribute('aria-expanded', String(value));
    nav.classList.toggle('expanded', value);
  }
  menu.onclick = () => expand(menu.getAttribute('aria-expanded') !== 'true');
  nav.addEventListener('click', e => { if (e.target.closest('a')) expand(false) });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && nav.classList.contains('expanded')) { expand(false); menu.focus() }
  });
  document.querySelectorAll('.dismiss').forEach(b => b.onclick = () => b.closest('.toast').remove());

  // Scroll progress & sticky header elevation
  function updateScroll() {
    const y = window.scrollY || document.documentElement.scrollTop || 0;
    if (topbar) topbar.classList.toggle('scrolled', y > 18);
    if (progress) {
      const max = document.documentElement.scrollHeight - window.innerHeight;
      const ratio = max > 40 ? Math.min(1, Math.max(0, y / max)) : 0;
      progress.style.setProperty('--scroll', ratio.toFixed(4));
      progress.classList.toggle('active', max > 40 && y > 8);
    }
  }
  window.addEventListener('scroll', updateScroll, { passive: true });
  updateScroll();

  // Countdown timers
  document.querySelectorAll('[data-countdown]').forEach(el => {
    const target = new Date(el.dataset.countdown).getTime();
    function tick() {
      const diff = target - Date.now();
      if (diff <= 0) { el.textContent = 'Started'; return; }
      const d = Math.floor(diff / 86400000), h = Math.floor((diff % 86400000) / 3600000), m = Math.floor((diff % 3600000) / 60000);
      el.textContent = d > 0 ? `${d}d ${h}h` : h > 0 ? `${h}h ${m}m` : `${m}m`;
      setTimeout(tick, 30000);
    }
    tick();
  });

  document.querySelectorAll('[data-countdown-full]').forEach(el => {
    const target = new Date(el.dataset.countdownFull).getTime();
    function tickFull() {
      const diff = target - Date.now();
      if (diff <= 0) { el.textContent = 'Live now'; return; }
      const d = Math.floor(diff / 86400000);
      const h = Math.floor((diff % 86400000) / 3600000);
      const m = Math.floor((diff % 3600000) / 60000);
      const s = Math.floor((diff % 60000) / 1000);
      el.textContent = `${d}d ${h}h ${m}m ${s}s`;
      setTimeout(tickFull, 1000);
    }
    tickFull();
  });
})();

(() => {
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const spotlight = document.querySelector('.spotlight');
  const items = [...document.querySelectorAll('.feature')];
  const controls = document.querySelector('.slider-controls');

  if (controls && items.length > 1) {
    let index = 0;
    let paused = false;
    const output = controls.querySelector('output');
    const dots = [...controls.querySelectorAll('[data-slide]')];
    controls.hidden = false;

    function go(nextIndex) {
      const target = (nextIndex + items.length) % items.length;
      if (target === index) return;
      items[index].hidden = true;
      items[index].classList.remove('is-entering');
      index = target;
      items[index].hidden = false;
      if (!reduced) {
        items[index].classList.add('is-entering');
        setTimeout(() => items[index] && items[index].classList.remove('is-entering'), 540);
      }
      if (output) output.textContent = (index + 1) + ' / ' + items.length;
      dots.forEach((d, i) => d.setAttribute('aria-current', String(i === index)));
    }

    controls.addEventListener('click', event => {
      const stepBtn = event.target.closest('button[data-step]');
      if (stepBtn) { go(index + Number(stepBtn.dataset.step)); return; }
      const dotBtn = event.target.closest('button[data-slide]');
      if (dotBtn) go(Number(dotBtn.dataset.slide));
    });

    if (spotlight && !reduced) {
      spotlight.addEventListener('mouseenter', () => { paused = true; });
      spotlight.addEventListener('mouseleave', () => { paused = false; });
      spotlight.addEventListener('focusin', () => { paused = true; });
      spotlight.addEventListener('focusout', () => { paused = false; });
      setInterval(() => {
        if (!paused && !document.hidden) go(index + 1);
      }, 6000);
    }
  }

  // Pointer 3D tilt on hero spotlight + ambient glow across interactive cards
  if (!reduced && window.matchMedia('(pointer: fine)').matches) {
    if (spotlight) {
      spotlight.addEventListener('pointermove', e => {
        const rect = spotlight.getBoundingClientRect();
        const nx = ((e.clientX - rect.left) / rect.width) * 2 - 1;
        const ny = ((e.clientY - rect.top) / rect.height) * 2 - 1;
        spotlight.style.setProperty('--px', (nx * 4.5).toFixed(2) + 'deg');
        spotlight.style.setProperty('--py', (-ny * 4.5).toFixed(2) + 'deg');
        spotlight.style.setProperty('--tx', (nx * 8).toFixed(1) + 'px');
        spotlight.style.setProperty('--ty', (ny * 8).toFixed(1) + 'px');
      });
      spotlight.addEventListener('pointerleave', () => {
        spotlight.style.setProperty('--px', '0deg');
        spotlight.style.setProperty('--py', '0deg');
        spotlight.style.setProperty('--tx', '0px');
        spotlight.style.setProperty('--ty', '0px');
      });
    }

    document.querySelectorAll('.event-card, .stat-card, .panel').forEach(card => {
      card.setAttribute('data-glow', '');
      card.addEventListener('pointermove', e => {
        const rect = card.getBoundingClientRect();
        card.style.setProperty('--mx', (e.clientX - rect.left).toFixed(1) + 'px');
        card.style.setProperty('--my', (e.clientY - rect.top).toFixed(1) + 'px');
      });
      card.addEventListener('pointerleave', () => {
        card.style.removeProperty('--mx');
        card.style.removeProperty('--my');
      });
    });
  }

  document.addEventListener('submit', event => {
    if (!event.defaultPrevented) event.target.classList.add('loading-form');
  });

  if (reduced || !('IntersectionObserver' in window)) return;

  // Staggered scroll-triggered entrance for below-fold cards
  const revealTargets = [...document.querySelectorAll('.event-card, .stat-card, .feed-item, .meta-item')];
  const revealer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add('revealed');
      revealer.unobserve(entry.target);
    }
  }, { rootMargin: '0px 0px -24px 0px', threshold: 0.05 });

  let wave = 0;
  for (const el of revealTargets) {
    const top = el.getBoundingClientRect().top;
    if (top > window.innerHeight * 0.94) {
      el.classList.add('will-reveal');
      el.style.setProperty('--stagger', ((wave % 6) * 55) + 'ms');
      wave++;
      revealer.observe(el);
    }
  }

  // Ease-out counter animation
  const counter = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      counter.unobserve(entry.target);
      const label = entry.target.textContent;
      const end = parseInt(label, 10);
      if (!Number.isFinite(end) || end < 2) continue;
      const start = performance.now();
      function draw(now) {
        const t = Math.min(1, (now - start) / 620);
        entry.target.textContent = label.replace(/^\d+/, String(Math.round(end * (1 - (1 - t) ** 3))));
        if (t < 1) requestAnimationFrame(draw);
      }
      requestAnimationFrame(draw);
    }
  });
  document.querySelectorAll('[data-count]').forEach(el => counter.observe(el));
})();
