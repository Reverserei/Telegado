# TeleGado - banco de dados (SQLite) + painel web
# Usa apenas a biblioteca padrao do Python.
# Para rodar:  python telegado_painel.py
# Painel no computador:  http://localhost:8000

import csv
import io
import json
import math
import socket
import sqlite3
from contextlib import closing
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PORTA = 8000
BANCO = Path(__file__).resolve().parent / "telegado.db"


# ================= BANCO DE DADOS =================
def conectar():
    con = sqlite3.connect(BANCO, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def criar_banco():
    with closing(conectar()) as con, con:
        con.execute("""CREATE TABLE IF NOT EXISTS animais (
            coleira TEXT PRIMARY KEY,
            nome    TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS leituras (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            coleira     TEXT NOT NULL REFERENCES animais(coleira),
            data        TEXT NOT NULL,
            hora        TEXT NOT NULL,
            temperatura REAL NOT NULL,
            temp_min    REAL NOT NULL,
            temp_max    REAL NOT NULL,
            alerta      INTEGER NOT NULL,
            latitude    REAL,
            longitude   REAL)""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_leituras ON leituras (coleira, data)")


def numero(valor, minimo, maximo):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError("valor numerico invalido")
    if not math.isfinite(valor) or not minimo <= valor <= maximo:
        raise ValueError("valor fora do limite")
    return float(valor)


def salvar_leitura(d):
    coleira = str(d["coleira"]).strip()[:40]
    if not coleira:
        raise ValueError("coleira vazia")
    temperatura = numero(d["temperatura"], -40, 100)
    temp_min = numero(d["temp_min"], -40, 100)
    temp_max = numero(d["temp_max"], -40, 100)
    lat = lng = None
    if d.get("latitude") is not None and d.get("longitude") is not None:
        lat = numero(d["latitude"], -90, 90)
        lng = numero(d["longitude"], -180, 180)
    agora = datetime.now()   # data e hora do computador
    with closing(conectar()) as con, con:
        total = con.execute("SELECT COUNT(*) FROM animais").fetchone()[0]
        con.execute("INSERT OR IGNORE INTO animais VALUES (?, ?)", (coleira, f"Animal {total + 1}"))
        con.execute("""INSERT INTO leituras (coleira, data, hora, temperatura, temp_min,
                       temp_max, alerta, latitude, longitude) VALUES (?,?,?,?,?,?,?,?,?)""",
                    (coleira, agora.strftime("%Y-%m-%d"), agora.strftime("%H:%M:%S"), temperatura,
                     temp_min, temp_max, 1 if d.get("alerta") else 0, lat, lng))
    local = f"{lat:.6f}, {lng:.6f}" if lat is not None else "sem GPS"
    print(f"[{agora:%H:%M:%S}] salvo: {coleira} | {temperatura:.1f} C | "
          f"{'ALERTA' if d.get('alerta') else 'Normal'} | {local}")


def consultar(sql, args=()):
    with closing(conectar()) as con:
        return [dict(r) for r in con.execute(sql, args)]


def lista_animais():
    animais = consultar("SELECT coleira, nome FROM animais ORDER BY rowid")
    for a in animais:
        ultima = consultar("SELECT * FROM leituras WHERE coleira=? ORDER BY id DESC LIMIT 1", (a["coleira"],))
        a["ultima"] = ultima[0] if ultima else None
        a["segundos"] = None
        a["gps"] = None
        if ultima:
            quando = datetime.strptime(ultima[0]["data"] + " " + ultima[0]["hora"], "%Y-%m-%d %H:%M:%S")
            a["segundos"] = int((datetime.now() - quando).total_seconds())
    return animais


def exportar_csv(coleira):
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";")
    escritor.writerow(["Animal", "Coleira", "Data", "Hora", "Temperatura (C)", "Minima (C)",
                       "Maxima (C)", "Status", "Latitude", "Longitude"])
    linhas = consultar("""SELECT a.nome, l.* FROM leituras l JOIN animais a USING (coleira)
                          WHERE l.coleira=? ORDER BY l.id""", (coleira,))

    def texto(t):   # evita que o Excel interprete um nome como formula
        return "'" + t if t.startswith(("=", "+", "-", "@")) else t

    def dec(v, casas):
        return "" if v is None else f"{v:.{casas}f}".replace(".", ",")

    for l in linhas:
        data = datetime.strptime(l["data"], "%Y-%m-%d").strftime("%d/%m/%Y")
        escritor.writerow([texto(l["nome"]), texto(l["coleira"]), data, l["hora"], dec(l["temperatura"], 1),
                           dec(l["temp_min"], 1), dec(l["temp_max"], 1),
                           "Alerta" if l["alerta"] else "Normal",
                           dec(l["latitude"], 6), dec(l["longitude"], 6)])
    return saida.getvalue().encode("utf-8-sig")


# ================= PAGINA DO PAINEL =================
PAGINA = r"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TeleGado</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
*{box-sizing:border-box}body{margin:0;font-family:Segoe UI,Arial,sans-serif;background:#f4f7f3;color:#1d2a1f}
header{background:#2e7d32;color:#fff;padding:16px 24px;font-size:26px;font-weight:700}
main{max-width:1050px;margin:auto;padding:16px}
.cartoes{display:flex;flex-wrap:wrap;gap:12px}
.cartao{border:2px solid #cfdccc;background:#fff;border-radius:14px;padding:14px 18px;min-width:210px;text-align:left;cursor:pointer;font:inherit}
.cartao.sel{border-color:#2e7d32}.cartao.alerta{background:#ffe3e3}
.cartao b{font-size:19px;display:block;margin-bottom:4px}
.caixa{background:#fff;border-radius:14px;padding:16px;margin-top:16px;border:1px solid #dde7da}
h2{margin:0 0 12px;font-size:20px}
.grade{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.dado{background:#eef4ec;border-radius:12px;padding:12px}.dado small{display:block;color:#556}
.dado span{font-size:23px;font-weight:700}
button.acao,a.acao{background:#2e7d32;color:#fff;border:0;border-radius:8px;padding:9px 14px;font:inherit;cursor:pointer;text-decoration:none;display:inline-block}
select{font:inherit;padding:8px;border-radius:8px}
.barra{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:12px}
.rolagem{max-height:300px;overflow:auto}
table{width:100%;border-collapse:collapse;font-size:15px}th,td{padding:7px 8px;border-bottom:1px solid #e2e8e0;text-align:left;white-space:nowrap}
th{position:sticky;top:0;background:#eef4ec}tr.alerta td{color:#c62828;font-weight:700}
canvas{width:100%;height:auto}#mapa{height:360px;border-radius:10px}
.oculto{display:none}
</style></head><body>
<header>TELEGADO</header>
<main>
 <div id="vazio" class="caixa">Nenhuma leitura recebida ainda. Ligue o ESP32 e aguarde.</div>
 <div id="cartoes" class="cartoes"></div>
 <div id="detalhe" class="oculto">
  <section class="caixa">
   <div class="barra"><h2 id="nome" style="margin:0"></h2><button class="acao" id="renomear">Renomear</button></div>
   <div class="grade">
    <div class="dado"><small>Temperatura</small><span id="temp"></span></div>
    <div class="dado"><small>Status</small><span id="status"></span></div>
    <div class="dado"><small>Faixa segura</small><span id="faixa"></span></div>
    <div class="dado"><small>Última localização</small><a id="local" target="_blank" rel="noopener"></a></div>
   </div>
   <p id="atualizado"></p>
  </section>
  <section class="caixa">
   <h2>Histórico</h2>
   <div class="barra"><label>Dia: <select id="dia"></select></label><a class="acao" id="exportar">Exportar para Excel (CSV)</a></div>
   <div class="rolagem"><table><thead><tr><th>Hora</th><th>Temperatura</th><th>Faixa</th><th>Status</th><th>Latitude</th><th>Longitude</th></tr></thead><tbody id="linhas"></tbody></table></div>
  </section>
  <section class="caixa"><h2>Temperatura ao longo do dia (°C)</h2><canvas id="grafico" width="1000" height="320"></canvas></section>
  <section class="caixa"><h2>Trajeto do animal</h2><p id="semgps"></p><div id="mapa"></div><canvas id="desenho" class="oculto" width="1000" height="360"></canvas></section>
 </div>
</main>
<script>
const $ = id => document.getElementById(id);
let animais = [], atual = null, mapa = null, camada = null, chaveMapa = "";
const br = d => d.split("-").reverse().join("/");
const api = async url => { const r = await fetch(url, {cache:"no-store"}); if (!r.ok) throw new Error(r.status); return r.json(); };
const recente = a => a.segundos !== null && a.segundos <= 40;

function cartoes(){
  const area = $("cartoes"); area.replaceChildren();
  animais.forEach(a => {
    const b = document.createElement("button"), t = document.createElement("b"), i = document.createElement("div");
    b.className = "cartao" + (a.coleira === atual ? " sel" : "") + (a.ultima && a.ultima.alerta ? " alerta" : "");
    t.textContent = a.nome;
    i.textContent = (recente(a) ? "● Recebendo dados" : "○ Sem dados recentes") + " | " + (a.ultima.alerta ? "Alerta" : "Normal");
    b.append(t, i); b.onclick = () => { atual = a.coleira; $("dia").replaceChildren(); atualizar(); };
    area.append(b);
  });
}

function grafico(dados){
  const c = $("grafico"), x = c.getContext("2d"); x.clearRect(0,0,c.width,c.height);
  if (!dados.length) return;
  const seg = h => h.split(":").reduce((s,v) => s*60 + Number(v), 0);
  const t = dados.map(d => d.temperatura), lo = Math.min(...t) - 1, hi = Math.max(...t) + 1;
  const t0 = seg(dados[0].hora), dt = Math.max(1, seg(dados[dados.length-1].hora) - t0);
  const px = d => 60 + (seg(d.hora) - t0) / dt * 900, py = v => 270 - (v - lo) / (hi - lo) * 240;
  x.font = "15px Arial"; x.strokeStyle = "#ccd6c9"; x.fillStyle = "#334";
  for (let k=0;k<=4;k++){ const v = lo + (hi-lo)*k/4, y = py(v); x.beginPath(); x.moveTo(60,y); x.lineTo(960,y); x.stroke(); x.fillText(v.toFixed(1), 12, y+5); }
  x.fillText(dados[0].hora, 60, 298); x.fillText(dados[dados.length-1].hora, 898, 298); x.fillText("Hora", 490, 314);
  x.strokeStyle = "#1565c0"; x.lineWidth = 2; x.beginPath();
  dados.forEach((d,i) => i ? x.lineTo(px(d), py(d.temperatura)) : x.moveTo(px(d), py(d.temperatura))); x.stroke(); x.lineWidth = 1;
  const passo = Math.ceil(dados.length / 8);
  dados.forEach((d,i) => { x.fillStyle = d.alerta ? "#c62828" : "#1565c0"; x.beginPath(); x.arc(px(d), py(d.temperatura), d.alerta?5:3, 0, 7); x.fill();
    if (i % passo === 0) x.fillText(d.temperatura.toFixed(1), px(d)-12, py(d.temperatura)-10); });
}

function trajeto(dados){
  const p = dados.filter(d => d.latitude !== null).map(d => [d.latitude, d.longitude, d.hora]);
  $("semgps").textContent = p.length ? "Passe o mouse no ponto final para ver o horário." : "Sem pontos de GPS neste dia.";
  const online = typeof L !== "undefined";
  $("mapa").classList.toggle("oculto", !online || !p.length);
  $("desenho").classList.toggle("oculto", online || !p.length);
  const chave = atual + $("dia").value + p.length;
  if (!p.length || chave === chaveMapa) return;
  chaveMapa = chave;
  if (online){
    if (!mapa){ mapa = L.map("mapa"); L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:19,attribution:"&copy; OpenStreetMap"}).addTo(mapa); }
    if (camada) camada.remove();
    mapa.invalidateSize();
    const pts = p.map(v => [v[0], v[1]]), fim = p[p.length-1];
    camada = L.layerGroup([L.polyline(pts,{color:"#1565c0"}), L.circleMarker(pts[pts.length-1],{radius:8,color:"#c62828"}).bindTooltip("Último ponto: " + fim[2])]).addTo(mapa);
    mapa.fitBounds(pts, {maxZoom:18, padding:[30,30]});
  } else {
    const c = $("desenho"), x = c.getContext("2d"); x.clearRect(0,0,c.width,c.height);
    const la = p.map(v=>v[0]), lo = p.map(v=>v[1]), a = Math.min(...la), o = Math.min(...lo);
    const e = Math.max(Math.max(...la)-a, Math.max(...lo)-o, 0.0001);
    const pos = v => [350 + (v[1]-o)/e*300, 330 - (v[0]-a)/e*300];
    x.strokeStyle = "#1565c0"; x.beginPath(); p.forEach((v,i) => i ? x.lineTo(...pos(v)) : x.moveTo(...pos(v))); x.stroke();
    x.fillStyle = "#c62828"; x.beginPath(); x.arc(...pos(p[p.length-1]), 6, 0, 7); x.fill();
    $("semgps").textContent = "Mapa indisponível sem internet. Abaixo, apenas o desenho do trajeto.";
  }
}

let ocupado = false;
async function atualizar(){
  if (ocupado) return; ocupado = true;
  try {
    animais = await api("/api/animais");
    $("vazio").textContent = "Nenhuma leitura recebida ainda. Ligue o ESP32 e aguarde.";
    $("vazio").classList.toggle("oculto", animais.length > 0);
    if (!animais.length) return;
    if (!atual) atual = animais[0].coleira;
    cartoes();
    const a = animais.find(v => v.coleira === atual), u = a.ultima, q = encodeURIComponent(atual);
    $("detalhe").classList.remove("oculto");
    $("nome").textContent = a.nome;
    $("temp").textContent = u.temperatura.toFixed(1) + " °C";
    $("status").textContent = u.alerta ? "ALERTA" : "Normal";
    $("status").style.color = u.alerta ? "#c62828" : "#2e7d32";
    $("faixa").textContent = u.temp_min + " a " + u.temp_max + " °C";
    $("atualizado").textContent = "Coleira " + a.coleira + " | Última leitura: " + br(u.data) + " às " + u.hora + (recente(a) ? "" : " (sem dados recentes)");
    $("exportar").href = "/exportar.csv?coleira=" + q;
    const gps = await api("/api/ultimogps?coleira=" + q), link = $("local");
    if (gps){ link.textContent = gps.latitude.toFixed(6) + ", " + gps.longitude.toFixed(6) + " (" + br(gps.data) + " " + gps.hora + ")"; link.href = "https://maps.google.com/?q=" + gps.latitude + "," + gps.longitude; }
    else { link.textContent = "Sem GPS até agora"; link.removeAttribute("href"); }
    const dias = await api("/api/dias?coleira=" + q), sel = $("dia"), antes = sel.value, seguindo = !antes || sel.selectedIndex === 0;
    sel.replaceChildren(...dias.map(d => new Option(br(d), d)));
    sel.value = seguindo ? dias[0] : antes;
    const dados = await api("/api/leituras?coleira=" + q + "&data=" + sel.value);
    $("linhas").replaceChildren(...dados.slice().reverse().map(d => {
      const tr = document.createElement("tr"); if (d.alerta) tr.className = "alerta";
      [d.hora, d.temperatura.toFixed(1) + " °C", d.temp_min + " a " + d.temp_max, d.alerta ? "⚠ Alerta" : "Normal",
       d.latitude === null ? "—" : d.latitude.toFixed(6), d.longitude === null ? "—" : d.longitude.toFixed(6)]
       .forEach(v => { const td = document.createElement("td"); td.textContent = v; tr.append(td); });
      return tr; }));
    grafico(dados); trajeto(dados);
  } catch (e) {
    console.error(e);
    $("vazio").textContent = "Não foi possível atualizar. Confira se o programa em Python está aberto.";
    $("vazio").classList.remove("oculto");
  } finally { ocupado = false; }
}
$("dia").onchange = atualizar;
$("renomear").onclick = async () => {
  const nome = prompt("Novo nome do animal:", $("nome").textContent);
  if (!nome || !nome.trim()) return;
  await fetch("/api/renomear", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({coleira:atual, nome:nome})});
  atualizar();
};
atualizar(); setInterval(atualizar, 5000);
</script></body></html>"""


# ================= SERVIDOR =================
class Servidor(BaseHTTPRequestHandler):
    def responder(self, codigo, corpo, tipo="application/json; charset=utf-8", extra=None):
        if not isinstance(corpo, bytes):
            corpo = (corpo if isinstance(corpo, str) else json.dumps(corpo)).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        for nome, valor in (extra or {}).items():
            self.send_header(nome, valor)
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        coleira = q.get("coleira", "")
        if url.path == "/":
            self.responder(200, PAGINA, "text/html; charset=utf-8")
        elif url.path == "/api/animais":
            self.responder(200, lista_animais())
        elif url.path == "/api/dias":
            linhas = consultar("SELECT DISTINCT data FROM leituras WHERE coleira=? ORDER BY data DESC", (coleira,))
            self.responder(200, [l["data"] for l in linhas])
        elif url.path == "/api/leituras":
            self.responder(200, consultar("SELECT * FROM leituras WHERE coleira=? AND data=? ORDER BY id",
                                          (coleira, q.get("data", ""))))
        elif url.path == "/api/ultimogps":
            linhas = consultar("""SELECT data, hora, latitude, longitude FROM leituras
                                  WHERE coleira=? AND latitude IS NOT NULL ORDER BY id DESC LIMIT 1""", (coleira,))
            self.responder(200, linhas[0] if linhas else None)
        elif url.path == "/exportar.csv":
            self.responder(200, exportar_csv(coleira), "text/csv; charset=utf-8",
                           {"Content-Disposition": 'attachment; filename="telegado_historico.csv"'})
        else:
            self.responder(404, {"erro": "nao encontrado"})

    def do_POST(self):
        try:
            tamanho = int(self.headers.get("Content-Length", 0))
            if not 0 < tamanho <= 2000 or "application/json" not in self.headers.get("Content-Type", ""):
                raise ValueError("requisicao invalida")
            dados = json.loads(self.rfile.read(tamanho))
            if self.path == "/api/leituras":
                salvar_leitura(dados)
                self.responder(201, {"ok": True})
            elif self.path == "/api/renomear":
                nome = str(dados["nome"]).strip()[:40]
                if not nome:
                    raise ValueError("nome vazio")
                with closing(conectar()) as con, con:
                    con.execute("UPDATE animais SET nome=? WHERE coleira=?", (nome, str(dados["coleira"])))
                self.responder(200, {"ok": True})
            else:
                self.responder(404, {"erro": "nao encontrado"})
        except (ValueError, KeyError, TypeError) as erro:
            print("Dados recusados:", erro)
            self.responder(400, {"erro": str(erro)})
        except sqlite3.Error as erro:
            print("Erro no banco:", erro)
            self.responder(500, {"erro": "erro no banco"})

    def log_message(self, *args):
        pass   # deixa o terminal limpo


def meus_ips():
    try:
        return [ip for ip in socket.gethostbyname_ex(socket.gethostname())[2] if not ip.startswith("127.")]
    except OSError:
        return []


if __name__ == "__main__":
    criar_banco()
    servidor = ThreadingHTTPServer(("0.0.0.0", PORTA), Servidor)
    print("=== TeleGado ===")
    print("Banco de dados:", BANCO)
    print(f"Abra o painel em:  http://localhost:{PORTA}")
    print("IPs deste computador (use o da rede Wi-Fi no codigo do ESP32):", ", ".join(meus_ips()) or "veja com ipconfig")
    print("Deixe esta janela aberta. Para encerrar: Ctrl+C\n")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nPrograma encerrado.")
