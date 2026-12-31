"""The request size limit on a real uvicorn server, with raw sockets, because an HTTP client corrects a false length.

Usage: PYTHONPATH=<tree> python live.py. It uses a temporary directory and a free port on 127.0.0.1.
"""
import json, socket, tempfile, threading, time
from pathlib import Path

import uvicorn
from cryptography.fernet import Fernet

from backend.app.kb.management import Management
from backend.app.kb_gateway import KnowledgeServices
from backend.app.main import create_app

MB = 1024 * 1024


class Local:
    def __init__(self, domain): self.domain = domain
    async def call(self, action, tenant='local', payload=None): return self.domain.call(action, tenant, payload or {})


tmp = Path(tempfile.mkdtemp()); key = Fernet.generate_key()
management = Management(f'sqlite:///{tmp}/m.db', tmp / 'files', key)
app = create_app(f'sqlite:///{tmp}/api.db', key, auth_enabled=False, embedded_worker=False, knowledge_services=KnowledgeServices(Local(management), Local(None)))
kb = management.call('create', 'local', {'name': 'Live', 'config': {'search_defaults': {'mode': 'keyword'}}})['id']
listener = socket.create_server(('127.0.0.1', 0)); port = listener.getsockname()[1]
server = uvicorn.Server(uvicorn.Config(app, log_level='error')); threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True).start()
while not server.started: time.sleep(0.05)


def send(path, size, declared, chunked=False):
    """(status, answer, MB that the client could send before the server closed or answered)"""
    s = socket.create_connection(('127.0.0.1', port), timeout=20)
    head = f'POST {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nConnection: close\r\n'
    head += 'Transfer-Encoding: chunked\r\n' if chunked else ''
    head += f'Content-Length: {declared}\r\n' if declared is not None else ''
    sent = 0
    try:
        s.sendall(head.encode() + b'\r\n')
        while sent < size:
            part = b'x' * min(64 * 1024, size - sent)
            s.sendall(b'%x\r\n%s\r\n' % (len(part), part) if chunked else part); sent += len(part)
        if chunked: s.sendall(b'0\r\n\r\n')
        elif declared and int(declared) > size: s.shutdown(socket.SHUT_WR)
    except OSError as exc:
        note = type(exc).__name__
    else: note = 'all sent'
    data = b''
    try:
        while part := s.recv(65536): data += part
    except OSError as exc: note += ', then ' + type(exc).__name__
    s.close()
    first = data.split(b'\r\n', 1)[0].decode() or 'no answer'
    return first, data.split(b'\r\n\r\n', 1)[-1][:90].decode(errors='replace'), f'{sent / MB:.1f} MB, {note}'


upload = f'/api/knowledge-bases/{kb}/documents?filename=live.txt'
for name, args in {
    '27 MB, true length': ('/api/workflows', 27 * MB, 27 * MB),
    '27 MB, chunked, no length': ('/api/workflows', 27 * MB, None, True),
    '200 MB, chunked, no length': ('/api/workflows', 200 * MB, None, True),
    '27 MB, false length 10': ('/api/workflows', 27 * MB, 10),
    '1 MB, false length 27 MB': ('/api/workflows', MB, 27 * MB),
    '1 MB, false length 2 MB': ('/api/workflows', MB, 2 * MB),
    '27 MB, chunked and false length 10': ('/api/workflows', 27 * MB, 10, True),
    '25 MB upload, true length': (upload, 25 * MB, 25 * MB),
    '25 MB upload, chunked': (upload, 25 * MB, None, True),
    '25 MB + 1 byte upload': (upload, 25 * MB + 1, 25 * MB + 1),
}.items():
    print(f'{name:36}', *send(*args), sep=' | ')
print('stored documents:', [len(management.call('download', 'local', {'kb_id': kb, 'document_id': d['id']})['content_b64']) * 3 // 4 for d in management.call('get', 'local', {'kb_id': kb})['documents']])
print('API still answers:', send('/api/validate', 2, 2)[0])
server.should_exit = True
