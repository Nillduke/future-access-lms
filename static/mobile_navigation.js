(() => {
  const sidebar = document.getElementById('workspaceSidebar');
  const scrim = document.getElementById('mobileScrim');
  const controls = [...document.querySelectorAll('.mobile-menu-button, .mobile-more')];
  document.querySelectorAll('.data-table').forEach(table => {
    const headings = [...table.querySelectorAll('thead th')].map(th => th.textContent.trim());
    table.querySelectorAll('tbody tr').forEach(row => [...row.children].forEach((cell, index) => {
      if (!cell.hasAttribute('colspan') && headings[index]) cell.dataset.label = headings[index];
    }));
  });
  let opener;
  function setOpen(open) {
    if (open) opener = document.activeElement;
    document.body.classList.toggle('mobile-nav-open', open);
    scrim.hidden = !open;
    controls.forEach(button => button.setAttribute('aria-expanded', String(open)));
    if (open) sidebar.querySelector('a')?.focus();
    else if (opener) opener.focus();
  }
  controls.forEach(button => button.addEventListener('click', () => setOpen(!document.body.classList.contains('mobile-nav-open'))));
  scrim.addEventListener('click', () => setOpen(false));
  document.addEventListener('keydown', event => { if (event.key === 'Escape' && document.body.classList.contains('mobile-nav-open')) setOpen(false); });
  window.matchMedia('(min-width: 801px)').addEventListener('change', event => { if (event.matches && document.body.classList.contains('mobile-nav-open')) setOpen(false); });
})();
