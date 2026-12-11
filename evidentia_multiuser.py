"""Evidentia (curso) · un espacio privado por alumno, sin tocar server.py ni start_course.py.

Se pone delante del servidor del curso. Para cada alumno (cabecera X-VAI-User-Id que envia el gateway)
arranca una instancia propia de start_course.py con su carpeta de datos
(<COURSE_DATA_DIR>/users/<id>) y le reenvia sus peticiones. Datos, subidas e indice quedan separados.

Start Command en Render:  python3 evidentia_multiuser.py
Variables (ademas de las que ya hay: EVIDENTIA_BASIC_AUTH_USER/PASSWORD, COURSE_DATA_DIR, COURSE_ACCESS_END):
  VAI_ORIGIN_SECRET   obligatoria, 32+ caracteres, igual que ORIGIN_SECRET del gateway
  MAX_PROCS           opcional, instancias simultaneas (por defecto 10)
  IDLE_MINUTES        opcional, minutos sin uso antes de apagar la instancia de un alumno (por defecto 20)
"""
import hmac
import http.client
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = Path(os.environ.get('COURSE_DATA_DIR', str(ROOT / 'course-data'))).resolve()
SECRET = os.environ.get('VAI_ORIGIN_SECRET', '')
PORT = int(os.environ.get('PORT', '8898'))
MAX_PROCS = int(os.environ.get('MAX_PROCS', '10'))
IDLE_SECONDS = int(os.environ.get('IDLE_MINUTES', '20')) * 60
START_TIMEOUT = 90
UID_RE = re.compile(r'^[A-Za-z0-9_-]{1,64}$')
HOP = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailers',
       'transfer-encoding', 'upgrade', 'host', 'content-length'}

if MAX_PROCS < 1:
    raise RuntimeError('MAX_PROCS debe ser mayor que cero.')
if len(SECRET) < 32:
    raise RuntimeError('Falta VAI_ORIGIN_SECRET (32 caracteres o mas).')
if ROOT not in BASE.parents:
    raise RuntimeError('COURSE_DATA_DIR debe estar dentro de la carpeta de la aplicacion.')
(BASE / 'users').mkdir(parents=True, exist_ok=True)


class Child:
    def __init__(self, uid):
        self.uid = uid
        self.port = None
        self.proc = None
        self.active = 0
        self.last = time.time()
        self.lock = threading.Lock()   # solo un arranque a la vez por alumno


children = {}
children_lock = threading.Lock()
children_changed = threading.Condition(children_lock)
waiting = 0
MAX_WAITING = 16
QUEUE_TIMEOUT = 20


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def healthy(port):
    try:
        c = http.client.HTTPConnection('127.0.0.1', port, timeout=2)
        c.request('GET', '/api/healthz')
        ok = c.getresponse().status == 200
        c.close()
        return ok
    except OSError:
        return False


def stop(child):
    p = child.proc
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
    child.proc = None


def ensure_running(child):
    with child.lock:
        if child.proc and child.proc.poll() is None:
            return True
        env = os.environ.copy()
        child.port = free_port()
        env.update(COURSE_DATA_DIR=str(BASE / 'users' / child.uid), PORT=str(child.port), COURSE_HOST='127.0.0.1')
        env.pop('VAI_ORIGIN_SECRET', None)
        child.proc = subprocess.Popen([sys.executable, str(ROOT / 'start_course.py')], cwd=str(ROOT), env=env)
        t0 = time.time()
        while time.time() - t0 < START_TIMEOUT:
            if child.proc.poll() is not None:
                return False
            if healthy(child.port):
                return True
            time.sleep(0.15)
        stop(child)
        return False


def acquire(uid):
    """Devuelve la instancia del alumno (arrancandola si hace falta) o None si no hay hueco."""
    global waiting
    deadline = time.monotonic() + QUEUE_TIMEOUT
    queued = False
    with children_changed:
        try:
            while True:
                child = children.get(uid)
                if child:
                    break
                if len(children) < MAX_PROCS:
                    child = Child(uid)
                    children[uid] = child
                    break
                idle = sorted((c for c in children.values() if c.active == 0), key=lambda c: c.last)
                if idle:
                    stop(idle[0])
                    children.pop(idle[0].uid, None)
                    continue
                if not queued:
                    if waiting >= MAX_WAITING:
                        return None
                    waiting += 1
                    queued = True
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                children_changed.wait(remaining)
            child.active += 1
            child.last = time.time()
        finally:
            if queued:
                waiting -= 1
    if not ensure_running(child):
        release(child)
        return False
    return child


def release(child):
    with children_changed:
        child.active -= 1
        child.last = time.time()
        children_changed.notify_all()


def reaper():
    while True:
        time.sleep(60)
        with children_lock:
            for uid, c in list(children.items()):
                if c.active == 0 and time.time() - c.last > IDLE_SECONDS:
                    stop(c)
                    children.pop(uid, None)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'   # una peticion por conexion: simple y sin cuerpos a medias

    def log_message(self, *a):
        pass

    def fail(self, code, msg):
        body = msg.encode()
        self.send_response(code)
        self.send_header('Content-Type', 'text/plain; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def read_body(self):
        if 'chunked' in (self.headers.get('Transfer-Encoding') or '').lower():
            out = b''
            while True:
                size = int(self.rfile.readline().split(b';')[0].strip() or b'0', 16)
                if size == 0:
                    self.rfile.readline()
                    return out
                out += self.rfile.read(size)
                self.rfile.readline()
        n = int(self.headers.get('Content-Length') or 0)
        return self.rfile.read(n) if n else None

    def handle_any(self):
        if self.path.split('?')[0] == '/api/healthz':
            return self.fail(200, 'ok')
        if not hmac.compare_digest(self.headers.get('X-VAI-Origin-Secret', ''), SECRET):
            return self.fail(403, 'Acceso solo desde Vertical AI')
        uid = self.headers.get('X-VAI-User-Id', '')
        if not UID_RE.match(uid):
            return self.fail(403, 'Alumno no identificado')
        child = acquire(uid)
        if child is None:
            return self.fail(503, 'Servicio ocupado, repite la accion en unos segundos')
        if child is False:
            return self.fail(503, 'No se pudo preparar tu espacio, repite la accion')
        try:
            body = self.read_body()
            headers = {k: v for k, v in self.headers.items()
                       if k.lower() not in HOP and not k.lower().startswith('x-vai-')}
            if body is not None:
                headers['Content-Length'] = str(len(body))
            conn = http.client.HTTPConnection('127.0.0.1', child.port, timeout=300)
            conn.request(self.command, self.path, body=body, headers=headers)
            r = conn.getresponse()
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in HOP | {'server', 'date'}:
                    self.send_header(k, v)
            n = r.getheader('Content-Length')
            if n:
                self.send_header('Content-Length', n)
            self.end_headers()
            if self.command != 'HEAD':
                while True:
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            conn.close()
        except (OSError, http.client.HTTPException):
            try:
                self.fail(502, 'Error al hablar con tu espacio, repite la accion')
            except OSError:
                pass
        finally:
            release(child)

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = handle_any


def shutdown(*_):
    with children_lock:
        for c in children.values():
            stop(c)
    os._exit(0)


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    threading.Thread(target=reaper, daemon=True).start()
    print(f'Evidentia multiusuario en :{PORT} (max {MAX_PROCS} instancias)', flush=True)
    ThreadingHTTPServer(('0.0.0.0', PORT), Handler).serve_forever()
