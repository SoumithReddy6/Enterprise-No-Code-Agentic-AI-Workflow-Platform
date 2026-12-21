"""Start and stop the real API and worker processes for one cell, through scripts.scenarios.lab."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
from cryptography.fernet import Fernet
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
MARKER = 'SCENARIO_LAB_ONLY'
RUN_BUDGET = 200  # AGENT_RUN_BUDGET for every process; loop50 needs more than the default 40 (spec 2.2).
FIXTURE_HOST = 'scenario-provider.invalid'  # Mapped to loopback for the receiver port only (lab.py).


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def check_isolated(directory, database_url):
    """Refuse anything that could be the user's data (spec section 4)."""
    if not (Path(directory) / MARKER).is_file():
        raise RuntimeError('The data directory has no isolation marker; refusing to start.')
    url = make_url(database_url)
    if url.get_backend_name() == 'postgresql' and not (url.database or '').startswith('relay_load_'):
        raise RuntimeError('A PostgreSQL load database name must start with relay_load_.')
    if url.get_backend_name() == 'sqlite' and Path(url.database).resolve().parent != Path(directory).resolve():
        raise RuntimeError('The SQLite load database must be inside the isolated data directory.')


class Stack:
    def __init__(self, directory, database_url, model_url, receiver_port, logs):
        self.directory = Path(directory)
        self.logs = Path(logs)
        self.logs.mkdir(parents=True, exist_ok=True)
        check_isolated(self.directory, database_url)
        self.port = free_port()
        self.url = f'http://127.0.0.1:{self.port}'
        self.env = {**os.environ, 'DATA_DIR': str(self.directory), 'DATABASE_URL': database_url,
                    'CREDENTIAL_ENCRYPTION_KEY': Fernet.generate_key().decode(), 'RELAY_EMBEDDED_WORKER': 'false',
                    'AUTH_REGISTRATION_MODE': 'closed', 'SCENARIO_FIXTURE_PORT': str(receiver_port), 'OLLAMA_BASE_URL': model_url,
                    'AGENT_RUN_BUDGET': str(RUN_BUDGET),
                    'PYTHONPATH': str(ROOT)}
        self.receiver = f'http://{FIXTURE_HOST}:{receiver_port}'
        self.connections = {}
        self.processes = []
        self.handles = []
        self.client = httpx.Client(base_url=self.url, timeout=30, trust_env=False)

    def _start(self, role):
        handle = open(self.logs / f'{role}-{len(self.processes)}.log', 'w')
        self.handles.append(handle)
        process = subprocess.Popen([sys.executable, '-m', 'scripts.scenarios.lab', role, '--port', str(self.port)],
                                   cwd=ROOT, env=self.env, stdout=handle, stderr=subprocess.STDOUT)
        self.processes.append(process)
        return process

    def start_api(self, model):
        self._start('api')
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            try:
                if self.client.get('/api/health').status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        else:
            raise RuntimeError('The API did not start; read its log.')
        response = self.client.post('/api/auth/register', json={'email': 'load@example.test', 'password': 'Load-password-2026!'})
        assert response.status_code == 201, response.text
        response = self.client.post('/api/models', json={'provider': 'ollama', 'model': model})
        assert response.status_code == 201, response.text
        for provider in ('jira', 'http'):
            response = self.client.post('/api/connections', json={'name': f'load-{provider}', 'provider': provider, 'endpoint': self.receiver})
            assert response.status_code == 200, response.text
            self.connections[provider] = response.json()['id']

    def submit(self, workflow, count):
        ids = []
        for _ in range(count):
            response = self.client.post('/api/runs', json={'workflow': workflow, 'message': 'load'})
            assert response.status_code == 201, response.text
            ids.append(response.json()['id'])
        return ids

    def worker_log_counts(self):
        """Worker log lines that name a lock error or a poll failure (spec section 2.5, Failures)."""
        counts = {'database is locked': 0, 'poll_failure': 0}
        for path in sorted(self.logs.glob('worker-*.log')):
            for line in path.read_text(errors='replace').splitlines():
                for key in counts:
                    counts[key] += key in line
        return counts

    def start_workers(self, count):
        return [self._start('worker') for _ in range(count)]

    def close(self):
        for process in reversed(self.processes):
            if process.poll() is None:
                process.terminate()
        for process in self.processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        self.client.close()
        for handle in self.handles:
            handle.close()
