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

  const pw1 = document.querySelector('input[name=password]');
  const pw2 = document.querySelector('input[name=confirm_password]');
  if (pw1 && pw2) {
    const form = pw1.closest('form');
    const strength = document.createElement('span');
    strength.className = 'strength';
    strength.setAttribute('aria-live', 'polite');
    pw1.closest('p').appendChild(strength);
    pw1.addEventListener('input', () => {
      const length = pw1.value.length;
      strength.textContent = !length ? '' : length < 10 ? 'Use at least 10 characters.' :
        length < 16 ? 'Length meets the minimum. A longer passphrase is stronger.' : 'Long passphrase.';
    });
    const err = document.createElement('span');
    err.className = 'inline-error';
    err.setAttribute('role', 'alert');
    err.hidden = true;
    err.textContent = 'Passwords do not match.';
    pw2.closest('p').appendChild(err);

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
