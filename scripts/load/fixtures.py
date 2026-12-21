"""HTTP fixtures in the harness process: the model stub and the write receiver (spec section 2.3)."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import httpx

from .workflows import LOOP_ITEMS, MODEL

ANSWER = 'Load stub answer. ' * 12  # About 200 characters of final text.


class _Server:
    """A threaded HTTP server on a free loopback port; `route(handler, method, path)` answers."""
    def __init__(self, latency_ms):
        self.latency = latency_ms / 1000
        self.lock = threading.Lock()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *args):
                pass

            def _answer(self):
                self.rfile.read(int(self.headers.get('Content-Length', 0)))
                status, body = owner.route(self.command, urlsplit(self.path).path)
                data = json.dumps(body).encode()
                try:
                    self.send_response(status)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass  # The caller went away.

            do_GET = do_POST = _answer

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]
        self.url = f'http://127.0.0.1:{self.port}'

    def wait(self):
        if self.latency:
            time.sleep(self.latency)

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class ModelStub(_Server):
    """Ollama-compatible. Only POST /api/chat is a model call; it is counted and waits latency_ms."""
    def __init__(self, latency_ms=0):
        self.calls = 0
        super().__init__(latency_ms)

    def route(self, method, path):
        if method == 'POST' and path == '/api/chat':
            with self.lock:
                self.calls += 1
            self.wait()
            return 200, {'message': {'role': 'assistant', 'content': ANSWER}, 'prompt_eval_count': 100, 'eval_count': 50}
        if method == 'GET' and path == '/api/tags':
            return 200, {'models': [{'name': MODEL, 'size': 0}]}
        if method == 'POST' and path == '/api/show':
            return 200, {'capabilities': ['completion']}
        return 404, {'error': 'not found'}

    def reset(self):
        with self.lock:
            self.calls = 0


class Receiver(_Server):
    """The loop50 target: a Jira search with LOOP_ITEMS issues, and GET /item after latency_ms."""
    def __init__(self, latency_ms=0):
        self.lists = 0
        self.items = 0
        self.other = 0
        super().__init__(latency_ms)

    def route(self, method, path):
        if method == 'GET' and path == '/rest/api/3/search/jql':
            with self.lock:
                self.lists += 1
            return 200, {'issues': [{'key': f'LOAD-{i}', 'fields': {'summary': f'Item {i}'}} for i in range(LOOP_ITEMS)],
                         'isLast': True}
        if method == 'GET' and path == '/item':
            with self.lock:
                self.items += 1
            self.wait()
            return 200, {}
        with self.lock:
            self.other += 1
        return 404, {'error': 'not found'}

    def reset(self):
        with self.lock:
            self.lists = self.items = self.other = 0


def self_test(stub, calls=1000):
    """The stub's own maximum rate, one client and one connection (spec section 8)."""
    started = time.monotonic()
    with httpx.Client(base_url=stub.url, trust_env=False) as client:
        for _ in range(calls):
            client.post('/api/chat', json={'model': MODEL}).raise_for_status()
    seconds = time.monotonic() - started
    return {'calls': calls, 'seconds': round(seconds, 3), 'calls_per_second': round(calls / seconds, 1)}
