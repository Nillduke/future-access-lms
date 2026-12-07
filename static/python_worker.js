/* The Python runtime runs inside a disposable worker in the learner's browser. */
self.onmessage = async function (event) {
  const code = event.data.code;
  const supplied = event.data.input;
  try {
    self.postMessage({type: 'status', text: 'Loading the Python runtime. The first run can take a while.'});
    importScripts('/static/pyodide/pyodide.js');
    const pyodide = await loadPyodide({indexURL: self.location.origin + '/static/pyodide/'});
    const lines = supplied === '' ? [] : supplied.replace(/\r\n/g, '\n').split('\n');
    let position = 0;
    pyodide.setStdin({stdin: () => position < lines.length ? lines[position++] : null});
    pyodide.setStdout({batched: line => self.postMessage({type: 'output', text: line + '\n'})});
    pyodide.setStderr({batched: line => self.postMessage({type: 'output', text: line + '\n'})});
    self.postMessage({type: 'started'});
    await pyodide.runPythonAsync(code);
    self.postMessage({type: 'done'});
  } catch (error) {
    self.postMessage({type: 'error', text: String(error)});
  }
};
