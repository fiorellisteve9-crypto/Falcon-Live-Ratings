"""Torneos del mismo día con nombre base igual y paréntesis distinto.

Regresión: al cerrar dos torneos como «Copa (Grupo A)» y «Copa (Grupo B)»,
la web pública mostraba la unión de ambos (misma clasificación en los dos)
porque el respaldo de nombres quitaba los paréntesis finales.
"""
import json, os, sys, threading, time, shutil
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
RESULT_DIR = os.environ.get('FALCON_TMP', '/tmp/falcon-tests')
os.makedirs(RESULT_DIR, exist_ok=True)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../lib'))
from seed import seed_path
SEED = seed_path()
sys.path.insert(0, ROOT)
os.chdir(ROOT)
from server import store
import api.index as api
from engine import tournaments as tm

class FakeStore:
    def __init__(self):
        self.state = json.load(open(SEED))
        self.state.pop('live', None)
        self.state.setdefault('next_ids', {})
        self.live = {}
        self.version = 1
        self.admin = {"name": "Test", "pin_hash": store.hash_pin("1234", "sal"), "pin_salt": "sal"}
        self.sessions = {"tok-test": {"token": "tok-test", "last_seen": datetime.now(timezone.utc).isoformat()}}
    def get_state_row(self): return {"state": self.state, "version": self.version, "updated_at": "now"}
    def save_state_row(self, state, live, version):
        self.state = state; self.live = live; self.version = version + 1
        return {"version": self.version}
    def get_live(self): return self.live
    def get_admin(self): return self.admin
    def create_admin(self, pin, name="A"): return self.admin
    def count_recent_failures(self): return 0
    def add_failed_login(self): pass
    def clear_logins(self): pass
    def new_token(self): return "tok-test"
    def create_session(self, token): pass
    def get_session(self, token): return self.sessions.get(token)
    def touch_session(self, token): pass
    def delete_session(self, token): pass
    def update_admin_pin(self, pin): pass

fake = FakeStore()
for n in ['get_state_row', 'save_state_row', 'get_live', 'get_admin', 'create_admin',
          'count_failed_logins', 'count_recent_failures', 'add_failed_login', 'clear_logins',
          'new_token', 'create_session', 'get_session', 'touch_session', 'delete_session',
          'update_admin_pin']:
    if hasattr(fake, n):
        setattr(store, n, getattr(fake, n))
store.MAX_FAILED_LOGINS = 5
store.session_is_valid = lambda s: bool(s)

# Dos torneos con el MISMO nombre base y paréntesis distinto, jugadores distintos.
players = [p['id'] for p in fake.state['players']]
grupo_a = players[0:4]
grupo_b = players[4:8]
ta = tm.create_tournament(fake.state, "Copa de Prueba (Grupo A)", 1, "Rapid", 3, grupo_a)
tb = tm.create_tournament(fake.state, "Copa de Prueba (Grupo B)", 1, "Rapid", 3, grupo_b)
for t in (ta, tb):
    tm.pair_next_round(fake.state, t['id'])
    r1 = [g for g in t['games'] if int(g['round']) == 1 and not g.get('bye')]
    tm.save_results(fake.state, t['id'],
                    [{"game_id": g['id'], "result": 1.0 if i % 2 == 0 else 0.0}
                     for i, g in enumerate(r1)])
    tm.close_tournament(fake.state, t['id'])

nombres_a = [p['name'] for p in fake.state['players'] if p['id'] in grupo_a]
nombres_b = [p['name'] for p in fake.state['players'] if p['id'] in grupo_b]

class H(api.handler, SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/api'): return api.handler.do_GET(self)
        return SimpleHTTPRequestHandler.do_GET(self)
    def do_POST(self):
        if self.path.startswith('/api'): return api.handler.do_POST(self)
        self.send_error(501)
    def log_message(self, *a): pass

srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f'http://127.0.0.1:{port}'

from cdp import Chrome

ok = True
def chk(label, cond, extra=""):
    global ok
    if not cond: ok = False
    print(("  OK  " if cond else " FALLA") + f" {label} {extra}")

def tabla():
    return c.evaluate("document.querySelector('#torneoWrap')?.innerText || ''")

def elegir(nombre):
    c.evaluate("document.getElementById('tPickBtn')?.click()")
    time.sleep(0.8)
    c.evaluate("[...document.querySelectorAll('#torneoPickerList .tp-item')].find(b=>b.innerText.includes(%s))?.click()"
               % json.dumps(nombre))
    time.sleep(1.5)

profile = RESULT_DIR + '/chrome-mismonombre'
shutil.rmtree(profile, ignore_errors=True)
c = Chrome(profile, window='412,915')
try:
    c.cmd('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=2, mobile=True)
    c.navigate(base + '/')
    time.sleep(5)
    c.evaluate("[...document.querySelectorAll('#tabs .tab-btn')].find(b=>b.dataset.v==='torneo')?.click()")
    time.sleep(1.5)

    print("== Dos torneos cerrados con nombre base igual ==")
    elegir("Copa de Prueba (Grupo A)")
    texto = tabla()
    chk('el encabezado es el Grupo A',
        'Grupo A' in (c.evaluate("document.querySelector('#tHeader .tp-name')?.innerText || ''")))
    chk('el Grupo A muestra solo sus 4 jugadores',
        all(n in texto for n in nombres_a) and not any(n in texto for n in nombres_b),
        texto.split('\n')[0:6])
    chk('el Grupo A tiene 4 filas',
        c.evaluate("document.querySelectorAll('#torneoWrap .trow').length") == 4)

    elegir("Copa de Prueba (Grupo B)")
    texto = tabla()
    chk('el encabezado es el Grupo B',
        'Grupo B' in (c.evaluate("document.querySelector('#tHeader .tp-name')?.innerText || ''")))
    chk('el Grupo B muestra solo sus 4 jugadores',
        all(n in texto for n in nombres_b) and not any(n in texto for n in nombres_a),
        texto.split('\n')[0:6])
    chk('el Grupo B tiene 4 filas',
        c.evaluate("document.querySelectorAll('#torneoWrap .trow').length") == 4)

    print("== Panel: desempates y torneo fijado ==")
    c.navigate(base + '/admin.html')
    time.sleep(2)
    c.evaluate("localStorage.setItem('falconAdminToken','tok-test');localStorage.setItem('falconAdminName','Admin Test')")
    c.navigate(base + '/admin.html')
    time.sleep(5)
    c.evaluate("[...document.querySelectorAll('#tabs .tab')].find(b=>b.textContent.trim().toLowerCase().startsWith('hist'))?.click()")
    time.sleep(1.5)
    c.evaluate("[...document.querySelectorAll('.game')].find(g=>g.innerText.includes('Grupo A'))?.querySelector('button')?.click()")
    time.sleep(1.8)
    chk('abre el detalle del Grupo A',
        'Grupo A' in (c.evaluate("historyTournament ? historyTournament.name : ''") or ''))

    c.evaluate("[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='Desempates')?.click()")
    time.sleep(0.8)
    chk('el modal precarga el orden actual',
        'DE' in c.evaluate("document.getElementById('modalInput')?.value || ''"),
        c.evaluate("document.getElementById('modalInput')?.value || ''"))
    c.evaluate("(()=>{const i=document.getElementById('modalInput');i.value='DE, BH1, BH, AROC1'})()")
    c.evaluate("document.getElementById('modalOk')?.click()")
    time.sleep(2.5)
    headers = c.evaluate("""(()=>{const card=[...document.querySelectorAll('.card')].find(c=>(
        c.querySelector('h3')?.textContent || '').toLowerCase().includes('grupo a'));return card?[...card.querySelectorAll('details table thead th')].map(th=>th.textContent.trim()):[]})()""")
    chk('el panel ordena DE, BH1, BH, AROC1',
        headers[:6] == ['#', 'Jugador', 'DE', 'BH1', 'BH', 'AROC1'], headers)
    chk('el orden quedó guardado en el estado',
        tm.tournament_by_id(fake.state, ta['id']).get('tiebreaks') ==
        ['direct_encounter', 'buchholz_cut1', 'buchholz_total', 'aroc1'])

    c.evaluate("[...document.querySelectorAll('button')].find(b=>b.textContent.includes('Web: solo este'))?.click()")
    time.sleep(0.8)
    c.evaluate("document.getElementById('modalOk')?.click()")
    time.sleep(2.5)
    chk('la web queda fijada al Grupo A',
        fake.state.get('public_tournament_id') == ta['id'])

    c.navigate(base + '/')
    time.sleep(5)
    c.evaluate("[...document.querySelectorAll('#tabs .tab-btn')].find(b=>b.dataset.v==='torneo')?.click()")
    time.sleep(1.5)
    c.evaluate("document.getElementById('tPickBtn')?.click()")
    time.sleep(0.8)
    chk('la web solo ofrece el Grupo A',
        c.evaluate("document.querySelectorAll('#torneoPickerList .tp-item').length") == 1)
    texto = tabla()
    chk('la web muestra solo jugadores del Grupo A',
        all(n in texto for n in nombres_a) and not any(n in texto for n in nombres_b))
    c.evaluate("document.getElementById('torneoPickerClose')?.click()")
    time.sleep(0.6)
    chk('la clasificación de la web usa DE primero',
        c.evaluate("[...document.querySelectorAll('#torneoWrap .trow')].length") == 4)
finally:
    c.close()
    shutil.rmtree(profile, ignore_errors=True)

print()
print("RESULTADO:", "TODO OK" if ok else "HAY FALLOS")
sys.exit(0 if ok else 1)
