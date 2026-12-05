"""Desempates por torneo y torneo fijado en la web pública."""
import sys, os, json, threading, urllib.request, urllib.error
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, ROOT)
os.environ.setdefault('SETUP_TOKEN', 'setup123')
from server import store
import api.index as api
from engine import state as st
from engine import tournaments as tm

ok = True
def chk(label, cond, extra=""):
    global ok
    if not cond: ok = False
    print(("  OK  " if cond else " FALLA") + f" {label} {extra}")

class FakeStore:
    def __init__(self):
        self.state = st.new_state()
        self.live = {}
        self.version = 1
        self.admin = None
        self.sessions = {}
        self.n = 0
    def get_state_row(self): return {"state": self.state, "version": self.version, "updated_at": "now"}
    def save_state_row(self, state, live, version):
        self.state = state; self.live = live; self.version = version + 1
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

def get(action):
    req = urllib.request.Request(f'http://127.0.0.1:{port}/api?action={action}')
    try:
        r = urllib.request.urlopen(req, timeout=25)
        return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())

print("== Desempates por torneo y pin público ==")
post('setup', setup_token='setup123', pin='1234')
_, login = post('login', pin='1234')
tok = login['token']

pids = []
for i in range(8):
    _, r = post('player_create', token=tok, name=f"Jugador {i+1}", mun="Falcón")
    pids.append(r['player']['id'])

def crear(nombre, grupo):
    return tm.create_tournament(fake.state, nombre, 1, "Rapid", 3, grupo)

ta = crear("Copa de Prueba (Grupo A)", pids[0:4])
tb = crear("Copa de Prueba (Grupo B)", pids[4:8])
for t in (ta, tb):
    tm.pair_next_round(fake.state, t['id'])
    r1 = [g for g in t['games'] if int(g['round']) == 1 and not g.get('bye')]
    tm.save_results(fake.state, t['id'],
                    [{"game_id": g['id'], "result": 1.0 if i % 2 == 0 else 0.0}
                     for i, g in enumerate(r1)])
    tm.close_tournament(fake.state, t['id'])

codigo, r = post('tournament_tiebreaks', token=tok, tournament_id=ta['id'],
                 tiebreaks=["direct_encounter", "buchholz_cut1", "buchholz_total", "aroc1"])
chk('acepta el orden DE, BH1, BH, AROC1', codigo == 200, r.get('error'))
chk('el panel recibe los criterios en ese orden',
    [c['label'] for c in r['tournament']['criterios']] == ["Pts", "DE", "BH1", "BH", "AROC1"],
    [c['label'] for c in r['tournament']['criterios']])
chk('los desempates quedan guardados', r['tournament'].get('tiebreaks') ==
    ["direct_encounter", "buchholz_cut1", "buchholz_total", "aroc1"])

_, live = get('live')
chk('los criterios del histórico también',
    [c['label'] for c in live['criterios_torneos']['Copa de Prueba (Grupo A)']] ==
    ["Pts", "DE", "BH1", "BH", "AROC1"])
chk('el torneo B conserva los del formato',
    [c['label'] for c in live['criterios_torneos']['Copa de Prueba (Grupo B)']] ==
    ["Pts", "BH1", "BH", "AROC1", "DE"],
    [c['label'] for c in live['criterios_torneos']['Copa de Prueba (Grupo B)']])

codigo, r = post('tournament_tiebreaks', token=tok, tournament_id=tb['id'],
                 tiebreaks=["inventado"])
chk('rechaza un desempate desconocido', codigo == 400 and 'desconocido' in r.get('error', '').lower(),
    r.get('error'))

codigo, r = post('public_pin', token=tok, tournament_id=ta['id'])
chk('fija el torneo A en la web', codigo == 200 and r.get('public_tournament_id') == ta['id'])
_, live = get('live')
chk('la web muestra solo el torneo A', live.get('solo_torneo') == "Copa de Prueba (Grupo A)",
    live.get('solo_torneo'))
chk('el torneo por defecto es el A', live['torneo']['nombre'] == "Copa de Prueba (Grupo A)")
chk('sin torneos activos al estar finalizado', (live.get('torneos_activos') or []) == [])
chk('la web publica el orden del torneo A',
    [c['label'] for c in live['torneo']['criterios']] == ["Pts", "DE", "BH1", "BH", "AROC1"],
    [c['label'] for c in live['torneo']['criterios']])

# La clasificación pública de A va en el orden pedido.
filas = live['torneo']['jugadores']
claves = ['direct_encounter', 'buchholz_cut1', 'buchholz_total', 'aroc1']
esperado = sorted(filas, key=lambda j: tuple(
    [float(j.get('pts') or 0)] + [float((j.get('desempates') or {}).get(k) or 0) for k in claves]
), reverse=True)
chk('la clasificación respeta DE, BH1, BH, AROC1',
    [j['n'] for j in esperado] == [j['n'] for j in filas],
    [j['n'] for j in filas])

codigo, r = post('public_pin', token=tok, tournament_id=None)
chk('quita el pin', codigo == 200 and r.get('public_tournament_id') is None)
_, live = get('live')
chk('vuelve a mostrar todos', live.get('solo_torneo') is None)
chk('el torneo B conserva sus desempates', (live.get('torneo') or {}).get('criterios') and
    tm.tournament_by_id(fake.state, tb['id']).get('tiebreaks') is None)

print()
print("RESULTADO:", "TODO OK" if ok else "HAY FALLOS")
sys.exit(0 if ok else 1)
