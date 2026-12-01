(() => {
  const eyeSvg = '<svg class="icon" aria-hidden="true"><use href="#i-eye"/></svg>';
  const eyeOffSvg = '<svg class="icon" aria-hidden="true"><use href="#i-eye-off"/></svg>';

  document.querySelectorAll('.panel input[type="password"]').forEach(input => {
    const wrap = document.createElement('div');
    wrap.className = 'pw-wrap';
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'pw-toggle';
    btn.setAttribute('aria-label', 'Show password');
    btn.setAttribute('aria-pressed', 'false');
    btn.innerHTML = eyeSvg;
    btn.onclick = () => {
      const showing = input.type === 'text';
      input.type = showing ? 'password' : 'text';
      btn.setAttribute('aria-pressed', String(!showing));
      btn.setAttribute('aria-label', showing ? 'Show password' : 'Hide password');
      btn.innerHTML = showing ? eyeSvg : eyeOffSvg;
    };
    wrap.appendChild(btn);
  });

  const stepRoot = document.querySelector('[data-signup-steps]');
  if (stepRoot) {
    const tabs = [...stepRoot.querySelectorAll('[data-step-tab]')];
    const panels = [...stepRoot.querySelectorAll('[data-step-panel]')];
    const nextBtns = [...stepRoot.querySelectorAll('[data-step-next]')];
    const prevBtns = [...stepRoot.querySelectorAll('[data-step-prev]')];
    const actionsWraps = [...stepRoot.querySelectorAll('.auth-step-actions')];
    let current = Number(stepRoot.dataset.initialStep || '1');

    nextBtns.forEach(b => { b.hidden = false; });
    prevBtns.forEach(b => { b.hidden = false; });
    actionsWraps.forEach(w => { w.hidden = false; });

    function showStep(n) {
      current = Math.max(1, Math.min(panels.length, n));
      panels.forEach((p, idx) => p.classList.toggle('is-active', idx + 1 === current));
      tabs.forEach((t, idx) => {
        const active = idx + 1 === current;
        t.classList.toggle('is-active', active);
        t.classList.toggle('is-done', idx + 1 < current);
        t.setAttribute('aria-selected', String(active));
      });
    }

    function validateStep(stepNum) {
      const panel = panels[stepNum - 1];
      if (!panel) return true;
      const inputs = [...panel.querySelectorAll('input, select, textarea')];
      for (const el of inputs) {
        if (!el.checkValidity()) {
          el.reportValidity();
          return false;
        }
      }
      return true;
    }

    nextBtns.forEach(btn => {
      btn.addEventListener('click', () => {
        if (validateStep(current)) showStep(Number(btn.dataset.stepNext));
      });
    });
    prevBtns.forEach(btn => {
      btn.addEventListener('click', () => showStep(Number(btn.dataset.stepPrev)));
    });
    tabs.forEach(tab => {
      tab.addEventListener('click', () => {
        const target = Number(tab.dataset.stepTab);
        if (target <= current || validateStep(current)) showStep(target);
      });
    });

    showStep(current);
  }

  const usernameInput = document.querySelector('input[name="username"]');
  const usernameBadge = document.querySelector('[data-username-check]');
  if (usernameInput && usernameBadge) {
    const syncUsername = () => {
      const ok = /^[a-zA-Z0-9_.-]{3,150}$/.test(usernameInput.value.trim());
      usernameBadge.classList.toggle('is-valid', ok);
    };
    usernameInput.addEventListener('input', syncUsername);
    syncUsername();
  }

  const ageInput = document.querySelector('#signup_age');
  if (ageInput && !ageInput.placeholder) {
    ageInput.placeholder = '12–120';
  }

  const pw1 = document.querySelector('input[name=password]');
  const pw2 = document.querySelector('input[name=confirm_password]');
  if (pw1 && pw2) {
    const form = pw1.closest('form');
    const pw1Container = pw1.closest('.auth-field, p');
    const bar = document.createElement('span');
    bar.className = 'pw-strength-bar';
    const fill = document.createElement('span');
    fill.className = 'pw-strength-fill';
    bar.appendChild(fill);
    const strength = document.createElement('span');
    strength.className = 'strength';
    strength.setAttribute('aria-live', 'polite');
    pw1Container.appendChild(bar);
    pw1Container.appendChild(strength);
    pw1.addEventListener('input', () => {
      const length = pw1.value.length;
      const pct = !length ? 0 : Math.min(100, Math.round((length / 16) * 100));
      fill.style.width = pct + '%';
      fill.style.backgroundColor = length < 10 ? '#e11d48' : length < 16 ? '#8b5cf6' : '#10b981';
      strength.textContent = !length ? '' : length < 10 ? 'Min 10 characters required.' :
        length < 16 ? 'Good password.' : 'Strong passphrase.';
    });
    const err = document.createElement('span');
    err.className = 'inline-error';
    err.setAttribute('role', 'alert');
    err.hidden = true;
    err.textContent = 'Passwords do not match.';
    pw2.closest('.auth-field, p').appendChild(err);

    function checkMatch() {
      const mismatch = pw2.value.length > 0 && pw1.value !== pw2.value;
      err.hidden = !mismatch;
      pw2.setCustomValidity(mismatch ? 'Passwords do not match.' : '');
      return !mismatch;
    }

    pw1.addEventListener('input', checkMatch);
    pw2.addEventListener('input', checkMatch);

    if (form) {
      form.addEventListener('submit', e => {
        if (pw1.value !== pw2.value) {
          e.preventDefault();
          err.hidden = false;
          pw2.setCustomValidity('Passwords do not match.');
          pw2.focus();
        } else {
          pw2.setCustomValidity('');
        }
      });
    }
  }
})();
