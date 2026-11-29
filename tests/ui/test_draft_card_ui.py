"""Prueba de interfaz: cartel PNG 540×960 para estado de WhatsApp.

Verifica el botón, el tamaño del lienzo, el formato PNG, el nombre del
archivo, el contenido dibujado (sin Rating ni Asistencia), las insignias de
categoría, el pie con el sello y que una lista larga se comprima sin salirse
del lienzo.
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

LARGA = [
    {'id': 100 + i, 'player_id': None, 'name': f'Inscripto {i + 1:02}',
     'cat': ['Sub-8', 'Sub-10', 'Sub-14', 'Absoluta'][i % 4], 'mun': 'Falcón'}
    for i in range(30)
]

class FakeStore:
    def __init__(self):
        self.state = json.load(open(SEED))
        self.state.pop('live', None)
        self.state.setdefault('next_ids', {})
        self.state['tournaments'].append({
            'id': 99, 'draft': True, 'name': '2.° Torneo Anual de Ajedrez Viktor Korchnoi',
            'type': 1, 'rhythm': 'Blitz', 'rounds_total': 5, 'date_start': '2026-12-05',
            'created_at': '2026-11-29 10:00:00',
            'entries': [
                {'id': 1, 'player_id': 1, 'name': 'Michell Chirinos', 'cat': 'Absoluta', 'mun': 'Punto Fijo'},
                {'id': 2, 'player_id': 2, 'name': 'Joaquín Guanipa', 'cat': 'Sub-16', 'mun': 'Coro'},
                {'id': 3, 'player_id': None, 'name': 'Anthony Jaimes', 'cat': 'Sub-14', 'mun': 'Falcón'},
            ],
        })
        self.state['tournaments'].append({
            'id': 98, 'draft': True, 'name': 'Copa Larga', 'type': 1, 'rhythm': 'Rapid',
            'rounds_total': 5, 'date_start': '2026-12-20', 'entries': LARGA,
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
      const C=w.CanvasRenderingContext2D.prototype;
      const oldText=C.fillText, oldFill=C.fill, oldImage=C.drawImage, oldBlob=w.HTMLCanvasElement.prototype.toBlob;
      const oldClick=w.HTMLAnchorElement.prototype.click;
      C.fillText=function(txt,x,y){R.textos.push(String(txt));R.posiciones.push([String(txt),x,y,this.font]);return oldText.apply(this,arguments);};
      C.fill=function(){R.colores.push(String(this.fillStyle));return oldFill.apply(this,arguments);};
      C.drawImage=function(){const a=arguments;R.imagenes.push([a[5],a[6],a[7],a[8]]);return oldImage.apply(this,arguments);};
      w.HTMLCanvasElement.prototype.toBlob=function(cb,type){R.tipo=type;R.ancho=this.width;R.alto=this.height;cb(new w.Blob(['png'],{type:'image/png'}));};
      w.HTMLAnchorElement.prototype.click=function(){R.descarga=this.download;};
      const abrir=async(id)=>{
        R.textos=[];R.posiciones=[];R.colores=[];R.imagenes=[];R.descarga='';
        w.openDraft(id); await sleep(400);
        const b=clickText('Descargar imagen', d.querySelector('#app'));
        if(!b){R.errorBoton=id;return;}
        b.click(); await sleep(700);
      };
      (async()=>{
        try{
          w.setTab('inscripciones'); await sleep(500);
          await abrir(99);
          R.corto={textos:R.textos.slice(),posiciones:R.posiciones.slice(),colores:R.colores.slice(),
                   imagenes:R.imagenes.slice(),tipo:R.tipo,ancho:R.ancho,alto:R.alto,descarga:R.descarga};
          await abrir(98);
          R.largo={textos:R.textos.slice(),posiciones:R.posiciones.slice(),tipo:R.tipo,
                   ancho:R.ancho,alto:R.alto,descarga:R.descarga};
          R.botonImprimir=!!clickText('Imprimir lista', d.querySelector('#app'));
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
        if self.path.startswith('/test_draft_card'):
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
out = RESULT_DIR + '/dom_draft_card.html'
cmd = ['chromium-browser', '--headless=new', '--no-sandbox', '--disable-gpu',
       '--disable-dev-shm-usage', '--window-size=412,915', '--virtual-time-budget=40000',
       f'--user-data-dir={RESULT_DIR}/chrome-card-{int(time.time())}',
       '--dump-dom', f'http://127.0.0.1:{port}/test_draft_card.html']
with open(out, 'w') as fh:
    subprocess.run(cmd, stdout=fh, stderr=subprocess.DEVNULL, timeout=120)
dom = open(out, encoding='utf-8').read()
m = re.search(r'<div id="out">(.*?)</div>', dom, re.S)
try:
    R = json.loads(m.group(1))
except Exception:
    print('NO JSON:', (m.group(1) if m else dom[-400:])[:600]); sys.exit(1)

ok = True
def chk(label, cond, extra=""):
    global ok
    if not cond: ok = False
    print(("  OK  " if cond else " FALLA") + f" {label} {extra}")

c = R.get('corto') or {}
l = R.get('largo') or {}
txt = c.get('textos') or []
print("== CARTEL PNG WHATSAPP ==")
chk('botón Descargar imagen', not R.get('errorBoton'), R.get('errorBoton'))
chk('se mantiene Imprimir lista', R.get('botonImprimir') is True)
chk('lienzo 540×960', (c.get('ancho'), c.get('alto')) == (540, 960), (c.get('ancho'), c.get('alto')))
chk('formato PNG', c.get('tipo') == 'image/png', c.get('tipo'))
chk('nombre de archivo .png', str(c.get('descarga','')).startswith('inscritos-') and c['descarga'].endswith('.png'), c.get('descarga'))
chk('marca y título (en dos líneas)', 'FALCÓN LIVE RATINGS · INSCRIPTOS' in txt
    and '2.° Torneo Anual de Ajedrez Viktor' in txt and 'Korchnoi' in txt, txt[:4])
chk('subtítulo con fecha y ritmo', '05/12/2026 · Blitz' in txt, [t for t in txt if '2026' in t])
for nombre in ('Joaquín Guanipa', 'Anthony Jaimes', 'Michell Chirinos'):
    chk('nombre ' + nombre, nombre in txt)
chk('categorías y municipios', all(x in txt for x in ('Sub-16', 'Sub-14', 'Absoluta', 'Coro', 'Falcón', 'Punto Fijo')))
chk('sin columna Rating', 'Rating' not in txt)
chk('sin columna Asistencia', '☐' not in txt and 'Asistencia' not in txt)
chk('pie discreto', 'Lista provisoria, sujeta a cambios.' in txt)
chk('lista corta centrada verticalmente',
    any(t == '1' and y > 300 for t, _, y, _ in (c.get('posiciones') or [])),
    [p for p in (c.get('posiciones') or []) if p[0] == '1'])
chk('insignias de categoría con color', all(x in (c.get('colores') or []) for x in ('#ffa726', '#ab47bc', '#ffd54f')), sorted(set(c.get('colores') or []))[:12])
chk('emblema dibujado como sello abajo a la derecha',
    any(x >= 470 and y >= 895 and w >= 30 for x, y, w, _ in (c.get('imagenes') or [])), c.get('imagenes'))
pos = l.get('posiciones') or []
chk('30 inscriptos dibujados', all(f'Inscripto {i + 1:02}' in (l.get('textos') or []) for i in range(30)), len(l.get('textos') or []))
chk('todo dentro del lienzo (largo)', all(0 <= y <= 960 for _, _, y, _ in pos), max([y for _, _, y, _ in pos] or [0]))
chk('última fila no tapa el pie', all(y <= 866 for t, _, y, _ in pos if str(t).startswith('Inscripto')),
    max([y for t, _, y, _ in pos if str(t).startswith('Inscripto')] or [0]))
nm = [int(re.search(r'(\d+)px', font).group(1)) for texto, _, _, font in pos if str(texto).startswith('Inscripto')]
chk('letra reducida con lista larga', nm and max(nm) <= 16, max(nm) if nm else None)
chk('mismo tamaño de lienzo con lista larga', (l.get('ancho'), l.get('alto')) == (540, 960))
if R.get('error'): print('  ERROR JS:', R['error'])
srv.shutdown()
print("RESULTADO:", "TODO OK" if ok else "HAY FALLOS")
sys.exit(0 if ok else 1)
