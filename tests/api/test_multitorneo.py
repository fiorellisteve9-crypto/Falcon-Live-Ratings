"""Varios torneos abiertos: selector, límite, jugador duplicado y bloqueo."""
import sys, os, json, threading, urllib.request, urllib.error
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, ROOT)
os.environ.setdefault('SETUP_TOKEN', 'setup123')
from server import store
import api.index as api
from engine import state as st

ok = True
def chk(label, cond, extra=""):
    global ok
    if not cond:
        ok = False
    print(("  OK  " if cond else " FALLA") + f" {label} {extra}")

class FakeStore:
    def __init__(self):
        self.state = st.new_state()
        self.live = {}
        self.version = 1
        self.admin = None
        self.sessions = {}
        self.n = 0
    def get_state_row(self):
        return {"state": self.state, "version": self.version, "updated_at": "now"}
    def save_state_row(self, state, live, version):
        self.state = state
        self.live = live
        self.version = version + 1
        return {"version": self.version}
    def get_live(self): return self.live
    def get_admin(self): return self.admin
    def create_admin(self, pin, name="Admin"):
        self.admin = {"name": name, "pin_hash": store.hash_pin(pin, "sal"), "pin_salt": "sal"}
        return self.admin
    def count_recent_failures(self): return 0
    def add_failed_login(self): pass
    def clear_logins(self): pass
    def new_token(self):
        self.n += 1
        return f"tok{self.n}"
    def create_session(self, token):
        self.sessions[token] = {"token": token, "last_seen": datetime.now(timezone.utc).isoformat()}
    def get_session(self, token): return self.sessions.get(token)
    def touch_session(self, token): pass
    def delete_session(self, token): pass
    def update_admin_pin(self, pin): pass

fake = FakeStore()
for name in ['get_state_row', 'save_state_row', 'get_live', 'get_admin', 'create_admin',
             'count_recent_failures', 'add_failed_login', 'clear_logins', 'new_token',
             'create_session', 'get_session', 'touch_session', 'delete_session', 'update_admin_pin']:
    setattr(store, name, getattr(fake, name))
store.session_is_valid = lambda x: bool(x)

from http.server import HTTPServer
srv = HTTPServer(('127.0.0.1', 0), api.handler)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

def post(action, token=None, **kw):
    body = {"action": action, **kw}
    req = urllib.request.Request(
        f'http://127.0.0.1:{port}/api',
        data=json.dumps(body).encode(),
        headers={'Content-Type': 'application/json', **({'x-token': token} if token else {})},
        method='POST')
    try:
        r = urllib.request.urlopen(req, timeout=25)
        return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())

def get(action, **params):
    qs = "&".join(f"{k}={v}" for k, v in params.items())
    req = urllib.request.Request(f'http://127.0.0.1:{port}/api?action={action}&{qs}')
    try:
        r = urllib.request.urlopen(req, timeout=25)
        return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())

print("== Varios torneos abiertos ==")
post('setup', setup_token='setup123', pin='1234')
_, login = post('login', pin='1234')
tok_a = login['token']
_, login2 = post('login', pin='1234')
tok_b = login2['token']

pids = []
for i in range(10):
    code, r = post('player_create', token=tok_a, name=f"Jugador {i+1}", mun="Falcón")
    chk(f"jugador {i+1}", code == 200 and r.get('player'), r.get('error'))
    pids.append(r['player']['id'])

def crear(nombre, a, b, ritmo="Blitz"):
    return post('tournament_create', token=tok_a, name=nombre, type=1,
                rhythm=ritmo, rounds_total=3, player_ids=[pids[a], pids[b]])

code, r = crear("Abierto A", 0, 1)
chk('crea torneo A', code == 200, r.get('error'))
code, r = crear("Abierto B", 2, 3, "Rapid")
chk('crea torneo B', code == 200, r.get('error'))
dash = r['dashboard']
chk('abiertos en el dashboard', len(dash.get('abiertos') or []) == 2, dash.get('abiertos'))
chk('el más reciente abre por defecto', dash['current']['name'] == "Abierto B")
chk('abiertos ordenados (más reciente primero)',
    [t['name'] for t in dash['abiertos']] == ["Abierto B", "Abierto A"])
chk('el bloqueo no expone el token',
    all('token' not in (t.get('lock') or {}) for t in dash['abiertos']))

_, live = get('live')
chk('web pública: dos torneos activos', len(live.get('torneos_activos') or []) == 2,
    [t.get('nombre') for t in live.get('torneos_activos') or []])
chk('web pública: abre el activo más reciente', (live.get('torneo') or {}).get('nombre') == "Abierto B")
chk('web pública: no publica bloqueos', 'tournament_locks' not in live)
chk('web pública: activos con clasificación',
    all(len(t.get('jugadores') or []) == 2 for t in live.get('torneos_activos') or []))

# Un jugador no puede estar en dos torneos abiertos.
code, r = crear("Duplicado", 0, 4)
chk('rechaza jugador de otro torneo abierto', code == 400 and 'ya compite' in r.get('error', '').lower(),
    r.get('error'))

# Límite de 4 abiertos.
code, r = crear("Abierto C", 4, 5)
chk('crea torneo C', code == 200, r.get('error'))
code, r = crear("Abierto D", 6, 7)
chk('crea torneo D', code == 200, r.get('error'))
code, r = crear("Abierto E", 8, 9)
chk('rechaza el quinto torneo abierto', code == 400 and '4 torneos abiertos' in r.get('error', '').lower(),
    r.get('error'))

_, dash = post('dashboard', token=tok_a)
ids = {t['name']: t['id'] for t in dash['tournaments']}
ta, tb = ids["Abierto A"], ids["Abierto B"]

print("== Bloqueo por torneo ==")
code, r = post('lock_acquire', token=tok_a, tournament_id=ta, label="Admin A")
chk('A toma el torneo A', code == 200 and r['lock']['mine'] is True, r.get('error'))
code, r = post('lock_acquire', token=tok_b, tournament_id=ta, label="Admin B")
chk('B no puede tomar el torneo de A', code == 409, (code, r))
chk('el error dice quién lo tiene', 'admin a' in r.get('error', '').lower(), r.get('error'))
chk('el 409 trae el bloqueo sin token', r.get('lock') and 'token' not in r['lock'])

code, r = post('dashboard', token=tok_b)
lock_a = next(t for t in r['abiertos'] if t['id'] == ta)['lock']
chk('B ve el torneo como ajeno', lock_a and lock_a['mine'] is False and lock_a['name'] == "Admin A")

code, r = post('result_save', token=tok_b, tournament_id=ta, results=[{"game_id": 999, "result": 1}])
chk('B no puede guardar en el torneo de A', code == 409 and 'edición' in r.get('error', '').lower(),
    (code, r.get('error')))

# B puede trabajar en otro torneo a la vez.
code, r = post('lock_acquire', token=tok_b, tournament_id=tb, label="Admin B")
chk('B toma el torneo B', code == 200 and r['lock']['mine'] is True, r.get('error'))
code, r = post('lock_ping', token=tok_b, tournament_id=tb)
chk('B mantiene el latido', code == 200 and r['lock']['mine'] is True, r.get('error'))

code, r = post('lock_release', token=tok_a, tournament_id=ta)
chk('A libera el torneo A', code == 200, r.get('error'))
code, r = post('lock_acquire', token=tok_b, tournament_id=ta, label="Admin B")
chk('B lo toma al quedar libre', code == 200 and r['lock']['mine'] is True, r.get('error'))

# Cerrar un torneo lo saca de los activos.
code, r = post('lock_release', token=tok_b, tournament_id=tb)
_, r = post('tournament_close', token=tok_b, tournament_id=tb)
chk('cierra el torneo B', code == 200, r.get('error'))
abiertos = r['dashboard']['abiertos']
chk('al cerrar sale de abiertos', all(t['id'] != tb for t in abiertos), abiertos)
chk('sigue en la lista general como finalizado',
    next(t for t in r['dashboard']['tournaments'] if t['id'] == tb)['finished'] is True)

_, live = get('live')
chk('la web ya no lo muestra en vivo',
    all(t.get('nombre') != "Abierto B" for t in live.get('torneos_activos') or []))

print()
print("RESULTADO:", "TODO OK" if ok else "HAY FALLOS")
sys.exit(0 if ok else 1)
