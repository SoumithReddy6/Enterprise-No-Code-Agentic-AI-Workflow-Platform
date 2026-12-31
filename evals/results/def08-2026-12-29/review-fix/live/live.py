"""The review cases R4 and R5 on a real uvicorn server, with raw sockets and both HTTP parsers.

Usage: PYTHONPATH=<tree> python live.py. It uses a temporary directory and free ports on 127.0.0.1.
"""
import io, json, logging, socket, tempfile, threading, time
from pathlib import Path

import uvicorn
from cryptography.fernet import Fernet

from backend.app.main import create_app

MB = 1024 * 1024
WORKFLOW = {'version': 1, 'name': 'Live', 'nodes': [
    {'id': 'input', 'type': 'chat_input'}, {'id': 'out', 'type': 'response', 'inputs': {'text': 'input.message'}}],
    'edges': [{'id': 'a', 'source': 'input', 'target': 'out'}]}


def talk(port, head, body, wait_for=b'', chunked=False):
    """(first line of the answer, how the connection ended, MB sent). The body goes out after `wait_for` arrived."""
    s = socket.create_connection(('127.0.0.1', port), timeout=5)
    s.sendall((head + '\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n' + ('Transfer-Encoding: chunked\r\n' if chunked else '')).encode() + b'\r\n')
    data, sent, note = b'', 0, 'closed by the server'
    try:
        while wait_for not in data: data += s.recv(65536)
        while sent < len(body):
            part = body[sent:sent + 65536]
            s.sendall(b'%x\r\n%s\r\n' % (len(part), part) if chunked else part); sent += len(part)
        if chunked: s.sendall(b'0\r\n\r\n')
    except OSError as exc: note = type(exc).__name__ + ' while it sent'
    try:
        while part := s.recv(65536): data += part
    except TimeoutError: note = 'still open after 5 s'
    except OSError as exc: note += ', ' + type(exc).__name__
    s.close()
    return data.split(b'\r\n', 1)[0].decode() or 'no answer', note, f'{sent / MB:.1f} MB'


for parser in ('h11', 'httptools'):
    tmp = Path(tempfile.mkdtemp())
    app = create_app(f'sqlite:///{tmp}/api.db', Fernet.generate_key(), auth_enabled=False, embedded_worker=False)
    log = io.StringIO(); logging.getLogger('uvicorn.error').handlers = [logging.StreamHandler(log)]; logging.getLogger('uvicorn.error').propagate = False
    listener = socket.create_server(('127.0.0.1', 0)); port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, http=parser, log_config=None, log_level='error'))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True); thread.start()
    while not server.started: time.sleep(0.05)
    store = app.state.store
    new = lambda: store.create_run(WORKFLOW, 'live')['id']
    body = json.dumps(WORKFLOW).encode()

    def show(name, answer, extra=''):
        time.sleep(0.2)
        lines = [line for line in log.getvalue().splitlines() if line and not line.startswith((' ', 'Traceback', '+', '|'))]
        print(f'{parser:9} | {name:44} | {" | ".join(answer)} | {extra}server log: {lines[-1][:110] if lines else "empty"}', flush=True)
        log.seek(0); log.truncate()

    show('save, length with 19 digits', talk(port, f'POST /api/workflows HTTP/1.1\r\nConnection: close\r\nContent-Length: {len(body):019}', body))
    show('save, 27 MB with a length of 40 digits', talk(port, f'POST /api/workflows HTTP/1.1\r\nConnection: close\r\nContent-Length: {27 * MB:040}', b''))
    show('events, 27 MB in chunks after the heartbeat', talk(port, f'GET /api/runs/{new()}/events HTTP/1.1', b'x' * 27 * MB, b': heartbeat', True))
    show('events, 27 MB in chunks at once', talk(port, f'GET /api/runs/{new()}/events HTTP/1.1', b'x' * 27 * MB, b'', True))
    show('events, 27 MB with its true length', talk(port, f'GET /api/runs/{new()}/events HTTP/1.1\r\nConnection: close\r\nContent-Length: {27 * MB}', b''))
    id = new(); show('cancel, 27 MB in chunks', talk(port, f'POST /api/runs/{id}/cancel HTTP/1.1\r\nConnection: close', b'x' * 27 * MB, b'', True), f'run {store.run_status(id)}, ')
    id = new(); show('cancel, 27 MB with its true length', talk(port, f'POST /api/runs/{id}/cancel HTTP/1.1\r\nConnection: close\r\nContent-Length: {27 * MB}', b''), f'run {store.run_status(id)}, ')
    server.should_exit = True; thread.join(10)
