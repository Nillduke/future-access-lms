/* Only a learner-initiated click sends the selected example to the editor. */
(() => {
  const style = document.createElement('style');
  style.textContent = '.try-python{display:inline-block;margin:0 0 10px;padding:7px 12px;border:1px solid #2b719c;border-radius:4px;background:#fff;color:#205e85;font:600 13px Arial;cursor:pointer}.try-python:hover{background:#eaf4f9}';
  document.head.append(style);
  for (const pre of document.querySelectorAll('section.slide pre')) {
    if (pre.closest('.code')?.querySelector('.codebar')?.textContent.includes('Terminal')) continue;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'try-python';
    button.textContent = 'Try this code';
    button.addEventListener('click', () => {
      try {
        localStorage.setItem('futureaccess_editor_example', pre.textContent);
        const opened = window.open('/editor', '_blank');
        if (!opened) alert('Allow pop-ups to open the Python editor.');
      } catch (_) {
        alert('Could not open the editor. Allow local storage and pop-ups, then try again.');
      }
    });
    pre.insertAdjacentElement('afterend', button);
  }
})();
