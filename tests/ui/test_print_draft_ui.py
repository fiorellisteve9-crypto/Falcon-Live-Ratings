"""Prueba de interfaz: lista de pre-registro lista para imprimir.

Comprueba el botón dentro del pre-registro y el contenido que queda en
#printArea: cabecera, columnas, orden por rating del ritmo del torneo,
desempate por categoría, inscriptos sin rating al final y pie de página.
"""
import sys, os, json, threading, subprocess, time, re
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
RESULT_DIR = os.environ.get('FALCON_TMP', '/tmp/falcon-tests')
os.makedirs(RESULT_DIR, exist_ok=True)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../lib'))
from seed import seed_path
SEED = seed_path()
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'lib'))
os.chdir(ROOT)
from server import store
import api.index as api

class FakeStore:
    def __init__(self):
        self.state = json.load(open(SEED))
        self.state.pop('live', None)
        self.state.setdefault('next_ids', {})
        # Jimena y Michell empatan a 1500 en Blitz; Jimena es Sub-14 y Michell
        # Absoluta, así que debe aparecer antes aunque se inscribió después.
        for p in self.state['players']:
            if p['id'] == 3:
                p['ratings']['Blitz']['rating'] = 1500.0
        self.state['tournaments'].append({
            'id': 99, 'draft': True, 'name': 'Lista Copa Prueba', 'type': 1,
            'rhythm': 'Blitz', 'rounds_total': 5, 'date_start': '2027-03-15',
            'created_at': '2026-11-29 10:00:00',
            'entries': [
                {'id': 1, 'player_id': 1, 'name': 'Michell Chirinos', 'cat': 'Absoluta', 'mun': 'Punto Fijo'},
                {'id': 2, 'player_id': 2, 'name': 'Joaquín Guanipa', 'cat': 'Sub-18', 'mun': 'Coro'},
                {'id': 3, 'player_id': 3, 'name': 'Jimena Guanipa', 'cat': 'Sub-14', 'mun': 'Coro'},
                {'id': 4, 'player_id': None, 'name': 'Nuevo Inscripto', 'cat': 'Sub-10', 'mun': 'Falcón'},
            ],
        })
        self.live = {}; self.version = 1
        self.admin = {"name": "Test", "pin_hash": store.hash_pin("1234", "sal"), "pin_salt": "sal"}
        self.sessions = {"tok-test": {"token": "tok-test", "last_seen": datetime.now(timezone.utc).isoformat()}}
    def get_state_row(self): return {"state": self.state, "version": self.version, "updated_at": "now"}
    def save_state_row(self, state, live, version):
        self.state = state; self.live = live; self.version = version + 1
        return {"version": self.version}
    def get_live(self): return self.live
    def get_admin(self): return self.admin
    def create_admin(self, pin, name="Admin"): return self.admin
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
          'create_session', 'get_session', 'touch_session', 'delete_session',
          'update_admin_pin']:
    setattr(store, n, getattr(fake, n))
store.MAX_FAILED_LOGINS = 5
store.session_is_valid = lambda s: bool(s)

WRAP = '''<!doctype html><html><head><meta charset="utf-8"></head><body><div id="out">loading</div><script>
localStorage.setItem('falconAdminToken','tok-test');
localStorage.setItem('falconAdminName','Test');
const f=document.createElement('iframe'); f.style.width='100%'; f.style.height='900px'; f.src='/admin.html'; document.body.appendChild(f);
const start=Date.now();
const t=setInterval(()=>{
  try{
    if(f.contentWindow && typeof f.contentWindow.setTab==='function' && f.contentDocument.querySelectorAll('#tabs .tab').length>0){
      clearInterval(t);
      const w=f.contentWindow, d=f.contentDocument, R={};
      const sleep=ms=>new Promise(r=>setTimeout(r,ms));
      const clickText=(txt,scope)=>[...(scope||d).querySelectorAll('button')].find(b=>b.textContent.trim()===txt);
      w.print=()=>{R.llamadaPrint=true;};
      (async()=>{
        try{
          w.setTab('inscripciones'); await sleep(500);
          w.openDraft(99); await sleep(500);
          R.boton=!!clickText('Imprimir lista', d.querySelector('#app'));
          clickText('Imprimir lista', d.querySelector('#app')).click();
          await sleep(300);
          const pa=d.querySelector('#printArea');
          R.cabecera=(pa.querySelector('h1')||{}).textContent||'';
          R.meta=(pa.querySelector('.pmeta')||{}).textContent||'';
          R.columnas=[...pa.querySelectorAll('thead th')].map(x=>x.textContent.trim());
          R.filas=[...pa.querySelectorAll('tbody tr')].map(tr=>[...tr.querySelectorAll('td')].map(td=>td.textContent.trim()));
          R.pie=(pa.querySelector('.pfoot')||{}).textContent||'';
          R.a4=[...d.querySelectorAll('style')].some(s=>s.textContent.includes('@page{size:A4 portrait'));
          R.visible=!!pa.innerHTML;
        }catch(e){ R.error=String(e)+' @'+(e.stack||'').split('\\n')[1]; }
        document.getElementById('out').textContent=JSON.stringify(R);
      })();
    }
  }catch(e){}
  if(Date.now()-start>40000){clearInterval(t);document.getElementById('out').textContent='timeout';}
},200);
</script></body></html>'''

class Combined(api.handler, SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/api'): return api.handler.do_GET(self)
        if self.path.startswith('/test_print_draft'):
            body = WRAP.encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers(); self.wfile.write(body); return
        return SimpleHTTPRequestHandler.do_GET(self)
    def do_POST(self):
        if self.path.startswith('/api'): return api.handler.do_POST(self)
        self.send_error(501)

srv = ThreadingHTTPServer(('127.0.0.1', 0), Combined)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
out = RESULT_DIR + '/dom_print_draft.html'
cmd = ['chromium-browser', '--headless=new', '--no-sandbox', '--disable-gpu',
       '--disable-dev-shm-usage', '--window-size=412,915',
       '--virtual-time-budget=40000',
       f'--user-data-dir={RESULT_DIR}/chrome-print-{int(time.time())}',
       '--dump-dom', f'http://127.0.0.1:{port}/test_print_draft.html']
with open(out, 'w') as fh:
    subprocess.run(cmd, stdout=fh, stderr=subprocess.DEVNULL, timeout=120)
dom = open(out, encoding='utf-8').read()
m = re.search(r'<div id="out">(.*?)</div>', dom, re.S)
try:
    R = json.loads(m.group(1))
except Exception:
    print('NO JSON:', (m.group(1) if m else dom[-400:])[:600]); sys.exit(1)

hoy = datetime.now().strftime('%d/%m/%Y')
ok = True
def chk(label, cond, extra=""):
    global ok
    if not cond: ok = False
    print(("  OK  " if cond else " FALLA") + f" {label} {extra}")

print("== UI IMPRIMIR PRE-REGISTRO ==")
chk('botón Imprimir lista en el detalle', R.get('boton') is True)
chk('abre el diálogo de impresión', R.get('llamadaPrint') is True)
chk('zona de impresión llena', R.get('visible') is True)
chk('cabecera con el nombre', R.get('cabecera') == 'Lista Copa Prueba', R.get('cabecera'))
meta = R.get('meta') or ''
for txt in ('Previsto 15/03/2027', 'Suizo', 'Blitz', '5 rondas', '4 inscritos', f'impreso {hoy}'):
    chk('cabecera: ' + txt, txt in meta, meta)
chk('columnas', R.get('columnas') == ['Nº', 'Nombre', 'Categoría', 'Rating', 'Municipio', 'Asistencia'], R.get('columnas'))
esperado = [
    ['1', 'Joaquín Guanipa', 'Sub-18', '1983', 'Coro', '☐'],
    ['2', 'Jimena Guanipa', 'Sub-14', '1500', 'Coro', '☐'],
    ['3', 'Michell Chirinos', 'Absoluta', '1500', 'Punto Fijo', '☐'],
    ['4', 'Nuevo Inscripto', 'Sub-10', '-', 'Falcón', '☐'],
]
chk(' orden por rating del ritmo, categoría y sin rating al final', R.get('filas') == esperado, R.get('filas'))
chk('pie de página', R.get('pie') == 'Lista provisoria, sujeta a cambios.', R.get('pie'))
chk('papel A4 vertical', R.get('a4') is True)
if R.get('error'): print('  ERROR JS:', R['error'])
srv.shutdown()
print("RESULTADO:", "TODO OK" if ok else "HAY FALLOS")
sys.exit(0 if ok else 1)
