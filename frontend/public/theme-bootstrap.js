(function () {
  try {
    var t2 = localStorage.getItem('theme_v2');
    if (!t2) {
      var legacy = localStorage.getItem('theme');
      if (legacy === 'dark' || legacy === 'light' || legacy === 'system') {
        t2 = legacy;
        localStorage.setItem('theme_v2', legacy);
      }
    }
    var resolved =
      t2 === 'dark'
        ? 'dark'
        : t2 === 'system' && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches
          ? 'dark'
          : 'light';
    document.documentElement.classList.remove('light', 'dark');
    document.documentElement.classList.add(resolved);
    document.documentElement.setAttribute('data-theme', resolved);
    document.documentElement.style.colorScheme = resolved;
    var metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) metaTheme.setAttribute('content', resolved === 'dark' ? '#171917' : '#F7F7F4');
  } catch (e) {
    document.documentElement.classList.remove('dark');
    document.documentElement.classList.add('light');
    document.documentElement.setAttribute('data-theme', 'light');
    document.documentElement.style.colorScheme = 'light';
  }
})();
