// Run before first paint, including when Setup or Memory opens in its own tab.
(() => {
  const key = 'openpalai.theme';
  const themes = [
    'midnight', 'ocean', 'forest', 'ember', 'rose', 'daylight',
    'aurora', 'sunset', 'reef', 'orchid', 'citrus', 'lagoon',
  ];
  const root = document.documentElement;
  const label = name => name[0].toUpperCase() + name.slice(1);

  function apply(name) {
    const selected = themes.includes(name) ? name : 'midnight';
    root.dataset.theme = selected;
    const picker = document.getElementById('theme-picker');
    if (!picker) return;
    picker.querySelector('summary span').textContent = label(selected);
    for (const button of picker.querySelectorAll('button')) {
      button.setAttribute('aria-pressed', String(button.querySelector('i').dataset.theme === selected));
    }
  }

  let saved;
  try { saved = localStorage.getItem(key); } catch { /* Storage may be disabled. */ }
  apply(saved);
  window.addEventListener('storage', event => {
    if (event.key === key || event.key === null) apply(event.newValue);
  });

  document.addEventListener('DOMContentLoaded', () => {
    const picker = document.getElementById('theme-picker');
    if (!picker) return;
    const summary = picker.querySelector('summary');
    const close = () => {
      picker.open = false;
      summary.focus({preventScroll: true});
    };
    for (const name of themes) {
      const button = document.createElement('button');
      button.type = 'button';
      const preview = document.createElement('i');
      preview.dataset.theme = name;
      button.append(preview, label(name));
      button.addEventListener('click', () => {
        apply(name);
        try { localStorage.setItem(key, name); } catch { /* Keep the current page usable. */ }
        close();
      });
      picker.querySelector('.theme-options').append(button);
    }
    apply(root.dataset.theme);
    picker.addEventListener('keydown', event => {
      if (event.key === 'Escape' && picker.open) close();
    });
    document.addEventListener('click', event => {
      if (!picker.contains(event.target)) picker.open = false;
    });
    picker.addEventListener('focusout', event => {
      if (event.relatedTarget && !picker.contains(event.relatedTarget)) picker.open = false;
    });
  });
})();
