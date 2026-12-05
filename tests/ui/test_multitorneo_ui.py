"""Interfaz: selector de varios torneos abiertos (panel y web pública)."""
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
          'count_recent_failures', 'add_failed_login', 'clear_logins', 'new_token',
          'create_session', 'get_session', 'touch_session', 'delete_session', 'update_admin_pin']:
    setattr(store, n, getattr(fake, n))
store.MAX_FAILED_LOGINS = 5
store.session_is_valid = lambda s: bool(s)

players = [p['id'] for p in fake.state['players']]
t1 = tm.create_tournament(fake.state, "Copa Abierta A", 1, "Rapid", 3, players[0:4])
t2 = tm.create_tournament(fake.state, "Copa Abierta B", 1, "Blitz", 3, players[4:8])
# Un torneo con una ronda jugada para ver la clasificación real.
tm.pair_next_round(fake.state, t1['id'])
r1 = [g for g in t1['games'] if int(g['round']) == 1 and not g.get('bye')]
tm.save_results(fake.state, t1['id'], [{"game_id": g['id'], "result": 1.0 if i % 2 == 0 else 0.0} for i, g in enumerate(r1)])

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

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'lib'))
from cdp import Chrome

ok = True
def chk(label, cond, extra=""):
    global ok
    if not cond: ok = False
    print(("  OK  " if cond else " FALLA") + f" {label} {extra}")

def txt(sel):
    return c.evaluate(f"document.querySelector({json.dumps(sel)})?.innerText || ''")

profile = RESULT_DIR + '/chrome-multi'
shutil.rmtree(profile, ignore_errors=True)
c = Chrome(profile, window='412,915')
try:
    c.cmd('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=2, mobile=True)
    c.navigate(base + '/')
    time.sleep(5)
    c.evaluate("[...document.querySelectorAll('#tabs .tab-btn')].find(b=>b.dataset.v==='torneo')?.click()")
    time.sleep(1.5)

    print("== Web pública ==")
    live = c.evaluate("fetch('/api?action=live').then(r=>r.json()).then(j=>j.torneos_activos.length)")
    chk('la web recibe 2 torneos activos', live == 2, live)
    chk('distintivo 2 EN VIVO', '2 EN VIVO' in txt('.t-live-badge'))
    chk('dos atajos en vivo',
        c.evaluate("document.querySelectorAll('.t-live-chip').length") == 2)
    chk('abre el activo más reciente', 'Copa Abierta B' in txt('#tHeader .tp-name'))
    # Tocar el otro torneo activo cambia la tabla.
    c.evaluate("[...document.querySelectorAll('.t-live-chip')].find(b=>b.innerText.includes('Copa Abierta A'))?.click()")
    time.sleep(1.5)
    chk('el atajo cambia de torneo', 'Copa Abierta A' in txt('#tHeader .tp-name'))
    chk('la tabla usa la clasificación del torneo elegido',
        c.evaluate("document.querySelectorAll('#torneoWrap .trow').length") >= 2)

    print("== Panel ==")
    c.navigate(base + '/admin.html')
    time.sleep(2)
    c.evaluate("localStorage.setItem('falconAdminToken','tok-test');localStorage.setItem('falconAdminName','Admin Test')")
    c.navigate(base + '/admin.html')
    time.sleep(5)
    chk('el selector muestra los 2 abiertos',
        c.evaluate("document.querySelectorAll('#tourSel option').length") == 2,
        c.evaluate("document.querySelector('#tourSel')?.innerText || 'sin selector'"))
    chk('el panel abre el más reciente',
        'Copa Abierta B' in c.evaluate("document.querySelector('#tourSel')?.selectedOptions[0]?.textContent || ''"))
    chk('el panel toma el bloqueo al abrir',
        str(t2['id']) in (fake.state.get('tournament_locks') or {}))
    # Elegir el otro torneo (cambio de selección + bloqueo).
    c.evaluate(f"""(()=>{{const s=document.getElementById('tourSel');s.value='{t1['id']}';s.dispatchEvent(new Event('change'))}})()""")
    time.sleep(2.5)
    chk('cambia el torneo en gestión',
        c.evaluate("document.querySelector('#tourSel')?.value") == str(t1['id']))
    chk('libera el bloqueo anterior',
        str(t2['id']) not in (fake.state.get('tournament_locks') or {}))
    chk('toma el bloqueo del nuevo',
        (fake.state.get('tournament_locks') or {}).get(str(t1['id']), {}).get('token') == 'tok-test')

    # Otro administrador toma el torneo B: el panel debe avisar y no editar.
    now = int(time.time())
    fake.state.setdefault('tournament_locks', {})[str(t2['id'])] = {
        "token": "otro-token", "name": "Admin Beta", "since": now, "seen": now,
    }
    fake.version += 1
    c.evaluate(f"""(()=>{{const s=document.getElementById('tourSel');s.value='{t2['id']}';s.dispatchEvent(new Event('change'))}})()""")
    time.sleep(2.5)
    banner = txt('.lock-banner')
    chk('avisa que otro administrador edita', 'Admin Beta' in banner, banner)
    chk('no se queda con un bloqueo ajeno',
        (fake.state.get('tournament_locks') or {}).get(str(t2['id']), {}).get('token') == 'otro-token')
finally:
    c.close()
    shutil.rmtree(profile, ignore_errors=True)

print()
print("RESULTADO:", "TODO OK" if ok else "HAY FALLOS")
sys.exit(0 if ok else 1)
