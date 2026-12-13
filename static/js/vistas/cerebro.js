// Visualizador cerebral: estructura, impulsos y pesos reales del tejido de una criatura.
import { estado, seleccionar } from "../estado.js";
import { $, api, post, escuchar, esc, fmt, css, NEURONAS, NOMBRE_ACCION, grafica, SERIE, intentar } from "../util.js";
import { plegar } from "../inspector.js";

const POBLACIONES_LEYENDA = [
  ["sens", "Sensoriales"], ["motor", "Motoras"], ["integ_exc", "Excitadoras"], ["integ_inh", "Inhibidoras"],
  ["mem_exc", "Memoria"], ["nec", "Necesidades"], ["da", "Dopaminérgicas"],
];

let cv, ctx, capa, capaCtx, ancho = 0, alto = 0, dpr = 1;
let estructura = null, posiciones = [], salientes = [], colores = {};
let brillo = new Float32Array(0), potencial = [], umbral = [];
let cola = [];                 // impulsos pendientes de reproducir [neurona, paso]
let pulsos = [];               // transmisiones en vuelo
let cursor = 0, ultimoPaso = 0, ritmo = 0.2, ultimoPaquete = 0;   // ritmo: pasos por ms real
let rasterImp = [];
let visible = false, elegida = null, trazaV = [], gPot, gPesos;
let temporizadorLista, temporizadorEstructura, temporizadorNeurona;
let ultimoFrame = performance.now();
let paquete = null;

export async function iniciar() {
  cv = $("#cerebro-lienzo");
  ctx = cv.getContext("2d");
  capa = document.createElement("canvas");
  capaCtx = capa.getContext("2d");
  new ResizeObserver(redimensionar).observe(cv.parentElement);
  cv.addEventListener("click", alTocar);
  $("#cerebro-criatura").addEventListener("change", (e) => seleccionar(e.target.value || null));
  $("#cerebro-sinapsis").addEventListener("change", pintarCapa);
  $("#cerebro-lentitud").addEventListener("input", (e) => { $("#cerebro-reloj").dataset.lentitud = e.target.value; });
  $("#cerebro-leyenda").innerHTML = POBLACIONES_LEYENDA.map(([k, n]) => `<span><i style="background:var(${NEURONAS[k].var})"></i>${n}</span>`).join("");
  gPot = grafica($("#g-potencial"), {
    type: "line",
    data: { datasets: [
      { label: "Potencial (mV)", data: [], borderColor: SERIE[0], borderWidth: 1.4, tension: 0 },
      { label: "Umbral", data: [], borderColor: SERIE[4], borderDash: [5, 4], borderWidth: 1.2, tension: 0 },
    ] },
    options: { parsing: false, scales: { x: { type: "linear", title: { display: true, text: "ms" }, ticks: { maxTicksLimit: 6 } }, y: { suggestedMin: -75, suggestedMax: -40 } },
      plugins: { legend: { display: true } } },
  });
  gPesos = grafica($("#g-pesos"), {
    type: "line", data: { datasets: [] },
    options: { parsing: false, scales: { x: { type: "linear", title: { display: true, text: "s simulados" }, ticks: { maxTicksLimit: 6, callback: (v) => fmt(v / 1000, 0) } }, y: { title: { display: true, text: "peso (mV)" } } },
      plugins: { legend: { display: true, position: "bottom" } } },
  });
  escuchar("cerebro", recibir);
  escuchar("seleccion", (id) => { if (visible) cargar(id); });
  escuchar("tema", () => { leerColores(); pintarCapa(); });
  leerColores();
}

export function mostrar() {
  visible = true;
  plegar();
  redimensionar();
  rellenarLista();
  temporizadorLista = setInterval(rellenarLista, 5000);
  temporizadorEstructura = setInterval(() => estructura && recargarPesos(), 4000);
  cargar(estado.seleccionada);
  requestAnimationFrame(dibujar);
}

export function ocultar() {
  visible = false;
  clearInterval(temporizadorLista);
  clearInterval(temporizadorEstructura);
  clearInterval(temporizadorNeurona);
}

function leerColores() {
  for (const [k, v] of Object.entries(NEURONAS)) colores[k] = css(v.var);
}

async function rellenarLista() {
  try {
    const lista = await api("/api/criaturas");
    const sel = $("#cerebro-criatura");
    const actual = estado.seleccionada;
    sel.innerHTML = `<option value="">Elige una criatura…</option>` + lista
      .sort((a, b) => a.nombre.localeCompare(b.nombre))
      .map((c) => `<option value="${esc(c.id)}" ${c.id === actual ? "selected" : ""}>${esc(c.nombre)} · ${esc(estado.especies[c.especie]?.nombre || c.especie)} · gen ${c.generacion}</option>`).join("");
    if (!actual && lista.length) seleccionar(lista[0].id);
  } catch (e) { /* reintenta */ }
}

async function cargar(id) {
  estructura = null; elegida = null; cola = []; pulsos = []; rasterImp = []; trazaV = [];
  pintarNeurona(null);
  if (!id) { pintarCapa(); return; }
  try {
    const e = await api(`/api/criaturas/${id}/cerebro`);
    if (id !== estado.seleccionada) return;
    estructura = e;
    brillo = new Float32Array(e.neuronas.length);
    calcularPosiciones();
    pintarCapa();
    pintarMatriz();
  } catch (err) {
    pintarCapa();
  }
}

async function recargarPesos() {
  const id = estado.seleccionada;
  try {
    const e = await api(`/api/criaturas/${id}/cerebro`);
    if (!estructura || id !== estado.seleccionada) return;
    estructura.sinapsis = e.sinapsis;
    estructura.pesos_por_via = e.pesos_por_via;
    estructura.cambio_sinaptico = e.cambio_sinaptico;
    calcularSalientes();
    pintarCapa();
    pintarMatriz();
  } catch (err) { /* la criatura puede haber muerto */ }
}

// ── Disposición: columnas por función, grupos con su nombre ────────────────────────────
function calcularPosiciones() {
  const ns = estructura.neuronas;
  const por = {};
  ns.forEach((n) => (por[n.poblacion] ||= []).push(n.i));
  posiciones = new Array(ns.length);
  const columna = (lista, x, y0, y1, hueco = 0, grupoDe = null) => {
    const grupos = [];
    lista.forEach((i) => {
      const g = grupoDe ? grupoDe(ns[i]) : "";
      if (!grupos.length || grupos[grupos.length - 1].g !== g) grupos.push({ g, l: [] });
      grupos[grupos.length - 1].l.push(i);
    });
    const total = lista.length + hueco * (grupos.length - 1);
    let k = 0;
    grupos.forEach((gr, gi) => {
      gr.l.forEach((i) => {
        posiciones[i] = { x, y: y0 + ((k + 0.5) / total) * (y1 - y0), grupo: gr.g, primero: i === gr.l[0] };
        k++;
      });
      k += hueco;
    });
  };
  const modalidad = (n) => n.etiqueta.split("·").slice(1, 3).join("·").replace(/·(izq|der|centro)$/, "");
  columna(por.sens || [], 0.1, 0.06, 0.94, 0.8, modalidad);
  columna(por.nec || [], 0.26, 0.6, 0.92, 0.5, (n) => n.etiqueta.split("·")[1]);
  const anillo = (lista, cx, cy, r, r2 = 0) => lista.forEach((i, k) => {
    const a = (k / lista.length) * Math.PI * 2 - Math.PI / 2;
    const rr = r2 && k % 2 ? r2 : r;
    posiciones[i] = { x: cx + Math.cos(a) * rr * 0.62, y: cy + Math.sin(a) * rr };
  });
  anillo(por.integ_exc || [], 0.46, 0.34, 0.22, 0.15);
  anillo(por.integ_inh || [], 0.46, 0.34, 0.07);
  anillo(por.mem_exc || [], 0.62, 0.72, 0.13);
  anillo(por.mem_inh || [], 0.62, 0.72, 0.04);
  (por.da || []).forEach((i, k, l) => { posiciones[i] = { x: 0.4 + (k - (l.length - 1) / 2) * 0.045, y: 0.86 }; });
  columna(por.motor || [], 0.9, 0.06, 0.94, 0.9, (n) => n.etiqueta.split("·").slice(1, -1).join("·"));
  columna(por.motor_inh || [], 0.79, 0.4, 0.6);
  calcularSalientes();
}

function calcularSalientes() {
  const s = estructura.sinapsis;
  salientes = estructura.neuronas.map(() => []);
  for (let k = 0; k < s.pre.length; k++) salientes[s.pre[k]].push(k);
  // solo las más fuertes llevan pulso visible
  salientes = salientes.map((l) => l.sort((a, b) => s.peso[b] - s.peso[a]).slice(0, 5));
}

function xy(i) {
  const p = posiciones[i];
  return [p.x * ancho, p.y * alto];
}

function redimensionar() {
  dpr = Math.min(2, devicePixelRatio);
  const caja = cv.parentElement.getBoundingClientRect();
  ancho = caja.width; alto = caja.height - 40;
  for (const c of [cv, capa]) { c.width = ancho * dpr; c.height = caja.height * dpr; }
  cv.style.height = `${caja.height}px`;
  pintarCapa();
  const r = $("#raster");
  r.width = r.clientWidth * dpr; r.height = r.clientHeight * dpr;
}

/** Capa fija: sinapsis con su peso actual y rótulos de los grupos. */
function pintarCapa() {
  const c = capaCtx;
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  c.clearRect(0, 0, ancho, alto + 40);
  if (!estructura) {
    c.fillStyle = "rgba(230,220,255,.7)";
    c.font = "500 14px Poppins";
    c.textAlign = "center";
    c.fillText("Elige una criatura viva para mirar su cerebro", ancho / 2, alto / 2);
    return;
  }
  const s = estructura.sinapsis, ns = estructura.neuronas;
  if ($("#cerebro-sinapsis").checked) {
    c.lineWidth = 0.8;
    for (let k = 0; k < s.pre.length; k++) {
      const a = s.pre[k], b = s.post[k];
      const [x1, y1] = xy(a), [x2, y2] = xy(b);
      const inh = ns[a].signo < 0;
      const w = Math.min(1, s.peso[k] / 6);
      c.strokeStyle = inh ? `rgba(240,127,178,${0.04 + w * 0.22})` : `rgba(190,170,255,${0.03 + w * 0.2})`;
      c.beginPath();
      const mx = (x1 + x2) / 2, my = (y1 + y2) / 2 - Math.abs(x2 - x1) * 0.08;
      c.moveTo(x1, y1);
      c.quadraticCurveTo(mx, my, x2, y2);
      c.stroke();
    }
  }
  c.font = "500 10px Poppins";
  c.fillStyle = "rgba(220,210,250,.62)";
  posiciones.forEach((p, i) => {
    if (!p.primero || !p.grupo) return;
    const pob = ns[i].poblacion;
    c.textAlign = pob === "motor" ? "right" : "left";
    const texto = pob === "motor" ? (NOMBRE_ACCION[p.grupo] || p.grupo) : p.grupo;
    c.fillText(texto, p.x * ancho + (pob === "motor" ? -12 : 12), p.y * alto + 3);
  });
  c.textAlign = "center";
  c.font = "600 11px Poppins";
  c.fillStyle = "rgba(230,220,255,.8)";
  [["SENTIDOS", 0.1, 0.025], ["INTEGRACIÓN", 0.46, 0.06], ["MEMORIA", 0.62, 0.53], ["DOPAMINA", 0.4, 0.82], ["NECESIDADES", 0.26, 0.57], ["ACCIONES", 0.9, 0.025]]
    .forEach(([t, x, y]) => c.fillText(t, x * ancho, y * alto));
}

// ── Tiempo real ────────────────────────────────────────────────────────────────────────
function recibir(p) {
  if (!visible || !estructura || p.id !== estado.seleccionada) return;
  paquete = p;
  const ahora = performance.now();
  if (ultimoPaquete && p.paso > ultimoPaso) {
    const r = (p.paso - ultimoPaso) / (ahora - ultimoPaquete);
    ritmo = ritmo * 0.8 + r * 0.2;
  }
  ultimoPaquete = ahora;
  if (!cursor || p.paso - cursor > 2000 || cursor > p.paso) cursor = p.paso - 40;
  ultimoPaso = p.paso;
  cola.push(...p.impulsos);
  rasterImp.push(...p.impulsos);
  const corte = p.paso - 1000;
  let i = 0;
  while (i < rasterImp.length && rasterImp[i][1] < corte) i++;
  if (i) rasterImp.splice(0, i);
  potencial = p.potencial; umbral = p.umbral;
  if (p.traza?.length && elegida !== null && p.neurona === elegida) {
    trazaV.push(...p.traza);
    const c = p.paso - 1000;
    while (trazaV.length && trazaV[0][0] < c) trazaV.shift();
    gPot.data.datasets[0].data = trazaV.map(([x, y]) => ({ x, y }));
    gPot.data.datasets[1].data = trazaV.length ? [{ x: trazaV[0][0], y: p.umbral[elegida] }, { x: trazaV[trazaV.length - 1][0], y: p.umbral[elegida] }] : [];
    gPot.update("none");
  }
  pintarDatos(p);
  pintarRaster();
}

function pintarDatos(p) {
  $("#cerebro-datos").innerHTML = `
    <span class="chip accion">${esc(NOMBRE_ACCION[p.accion] || p.accion)}</span>
    <span class="chip">dopamina ${fmt(p.dopamina, 3)} <small class="nota">base ${fmt(p.dopamina_base, 3)}</small></span>
    <span class="chip">recompensa ${p.recompensa > 0 ? "+" : ""}${fmt(p.recompensa, 2)}</span>
    <span class="chip">${fmt(p.regiones.motor, 1)} Hz motoras</span>
    ${estructura ? `<span class="chip" title="Σ|Δw| = ${fmt(estructura.cambio_sinaptico, 1)}: suma del cambio absoluto de sus pesos sinápticos desde que nació">${estructura.aprendizaje ? "" : "sin aprendizaje · "}lo que ha aprendido ${fmt(estructura.cambio_sinaptico, 1)}</span>` : ""}`;
}

function dibujar(ahora) {
  if (!visible) return;
  requestAnimationFrame(dibujar);
  const dt = Math.min(100, ahora - ultimoFrame);
  ultimoFrame = ahora;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, ancho, alto + 40);
  ctx.drawImage(capa, 0, 0, ancho, alto + 40);
  if (!estructura) return;
  const lentitud = Number($("#cerebro-lentitud").value);
  // avanzar el reloj de reproducción sin adelantar al último paquete
  const objetivo = ultimoPaso - ritmo * 120;
  cursor += ritmo * dt;
  if (cursor > objetivo) cursor += (objetivo - cursor) * 0.2;
  const s = estructura.sinapsis, ns = estructura.neuronas;
  const conPulsos = $("#cerebro-pulsos").checked;
  let k = 0;
  while (k < cola.length && cola[k][1] <= cursor) {
    const [n] = cola[k];
    if (n < brillo.length) {
      brillo[n] = 1;
      if (conPulsos && pulsos.length < 600) {
        for (const j of salientes[n] || []) {
          const dur = Math.max(60, (s.retraso?.[j] ?? 2) / Math.max(ritmo, 0.01) * lentitud);
          pulsos.push({ j, t: 0, dur: Math.min(1500, dur) });
        }
      }
    }
    k++;
  }
  if (k) cola.splice(0, k);
  if (cola.length > 6000) cola.splice(0, cola.length - 6000);
  // pulsos viajando por las sinapsis
  ctx.globalCompositeOperation = "lighter";
  pulsos = pulsos.filter((p) => {
    p.t += dt;
    const f = p.t / p.dur;
    if (f >= 1) return false;
    const a = s.pre[p.j], b = s.post[p.j];
    const [x1, y1] = xy(a), [x2, y2] = xy(b);
    const mx = (x1 + x2) / 2, my = (y1 + y2) / 2 - Math.abs(x2 - x1) * 0.08;
    const u = 1 - f;
    const x = u * u * x1 + 2 * u * f * mx + f * f * x2, y = u * u * y1 + 2 * u * f * my + f * f * y2;
    ctx.fillStyle = ns[a].signo < 0 ? "rgba(255,140,190,.85)" : "rgba(210,195,255,.85)";
    ctx.beginPath(); ctx.arc(x, y, 2.1, 0, Math.PI * 2); ctx.fill();
    return true;
  });
  // neuronas
  const caida = Math.exp(-dt / 140);
  for (let i = 0; i < ns.length; i++) {
    const [x, y] = xy(i);
    const col = colores[ns[i].poblacion] || "#ccc";
    const b = brillo[i];
    if (b > 0.02) {
      const g = ctx.createRadialGradient(x, y, 0, x, y, 18 * b + 6);
      g.addColorStop(0, col);
      g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.globalAlpha = b * 0.9;
      ctx.fillStyle = g;
      ctx.beginPath(); ctx.arc(x, y, 18 * b + 6, 0, Math.PI * 2); ctx.fill();
    }
    brillo[i] = b * caida;
  }
  ctx.globalCompositeOperation = "source-over";
  ctx.globalAlpha = 1;
  for (let i = 0; i < ns.length; i++) {
    const [x, y] = xy(i);
    const col = colores[ns[i].poblacion] || "#ccc";
    const v = potencial[i], u = umbral[i];
    const carga = v !== undefined ? Math.max(0, Math.min(1, (v + 70) / (u + 70))) : 0.3;
    ctx.fillStyle = "rgba(20,14,40,.9)";
    ctx.beginPath(); ctx.arc(x, y, 5.2, 0, Math.PI * 2); ctx.fill();
    ctx.globalAlpha = 0.35 + 0.65 * Math.max(carga, brillo[i]);
    ctx.fillStyle = col;
    ctx.beginPath(); ctx.arc(x, y, 4.2, 0, Math.PI * 2); ctx.fill();
    ctx.globalAlpha = 1;
    if (i === elegida) {
      ctx.strokeStyle = "#fff"; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(x, y, 9, 0, Math.PI * 2); ctx.stroke();
    }
  }
  if (elegida !== null) resaltarConexiones();
  $("#cerebro-reloj").textContent = `t = ${fmt(cursor / 1000, 2)} s simulados · transmisión ralentizada ×${lentitud}`;
}

function resaltarConexiones() {
  const s = estructura.sinapsis;
  ctx.lineWidth = 1.4;
  for (let k = 0; k < s.pre.length; k++) {
    if (s.pre[k] !== elegida && s.post[k] !== elegida) continue;
    const [x1, y1] = xy(s.pre[k]), [x2, y2] = xy(s.post[k]);
    ctx.strokeStyle = s.pre[k] === elegida ? "rgba(255,224,138,.7)" : "rgba(127,183,242,.7)";
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.quadraticCurveTo((x1 + x2) / 2, (y1 + y2) / 2 - Math.abs(x2 - x1) * 0.08, x2, y2);
    ctx.stroke();
  }
}

function pintarRaster() {
  const r = $("#raster");
  const c = r.getContext("2d");
  const w = r.width, h = r.height;
  c.clearRect(0, 0, w, h);
  if (!estructura) return;
  const n = estructura.neuronas.length;
  const fila = h / n;
  for (const [neurona, paso] of rasterImp) {
    const x = w - ((ultimoPaso - paso) / 1000) * w;
    c.fillStyle = colores[estructura.neuronas[neurona]?.poblacion] || "#ccc";
    c.fillRect(x, neurona * fila, Math.max(1.5, dpr), Math.max(1, fila - 0.3));
  }
  if (elegida !== null) {
    c.fillStyle = "rgba(255,255,255,.12)";
    c.fillRect(0, elegida * fila, w, fila);
  }
}

// ── Neurona elegida ────────────────────────────────────────────────────────────────────
function alTocar(e) {
  if (!estructura) return;
  const caja = cv.getBoundingClientRect();
  const x = e.clientX - caja.left, y = e.clientY - caja.top;
  let mejor = null, d = 14;
  posiciones.forEach((p, i) => {
    const dd = Math.hypot(p.x * ancho - x, p.y * alto - y);
    if (dd < d) { d = dd; mejor = i; }
  });
  elegirNeurona(mejor);
}

async function elegirNeurona(i) {
  elegida = i;
  trazaV = [];
  gPot.data.datasets.forEach((d) => { d.data = []; });
  gPot.update("none");
  clearInterval(temporizadorNeurona);
  post(`/api/criaturas/${estado.seleccionada}/observar`, { neurona: i }).catch(() => {});
  if (i === null) { pintarNeurona(null); return; }
  $("#traza-nombre").textContent = estructura.neuronas[i].etiqueta;
  await detalleNeurona();
  temporizadorNeurona = setInterval(detalleNeurona, 2000);
}

async function detalleNeurona() {
  if (elegida === null || !estado.seleccionada) return;
  try {
    const d = await api(`/api/criaturas/${estado.seleccionada}/neurona/${elegida}`);
    pintarNeurona(d);
  } catch (e) { clearInterval(temporizadorNeurona); }
}

function pintarNeurona(d) {
  const caja = $("#neurona-panel");
  if (!d) {
    caja.innerHTML = `<div class="vacio"><svg><use href="#i-cerebro"/></svg><p>Toca una neurona para ver su potencial, su umbral, su frecuencia y sus conexiones.</p></div>`;
    gPesos.data.datasets = []; gPesos.update("none");
    $("#traza-nombre").textContent = "elige una neurona";
    return;
  }
  const pob = estructura?.neuronas[d.i]?.poblacion;
  const conexion = (c) => {
    const delta = c.peso - c.peso_inicial;
    return `<li title="${esc(c.via)} · ${esc(c.plasticidad)} · retraso ${c.retraso_ms} ms"><span>${esc(c.etiqueta)}</span><b>${c.efectivo > 0 ? "+" : ""}${fmt(c.efectivo, 2)}</b><em class="${delta > 0.01 ? "sube" : delta < -0.01 ? "baja" : ""}">${Math.abs(delta) > 0.005 ? (delta > 0 ? "+" : "") + fmt(delta, 2) : "="}</em></li>`;
  };
  const ultimos = d.impulsos_ms.filter((t) => t > d.ahora_ms - 1000).length;
  caja.innerHTML = `
    <div class="neurona-cabecera"><i style="background:var(${NEURONAS[pob]?.var || "--acento"})"></i><h3>${esc(d.etiqueta)}</h3></div>
    <div class="chips" style="margin-bottom:10px"><span class="chip">${esc(d.tipo)}</span><span class="chip">${esc(d.signo)}</span><span class="chip">región ${esc(d.region)}</span></div>
    <div class="pares">
      <div><span>Potencial</span><b>${fmt(d.potencial, 1)} mV</b></div><div><span>Umbral</span><b>${fmt(d.umbral, 1)} mV</b></div>
      <div><span>Umbral inicial</span><b>${fmt(d.umbral_inicial, 1)} mV</b></div><div><span>Adaptación</span><b>${fmt(d.adaptacion, 2)} mV</b></div>
      <div><span>Frecuencia</span><b>${fmt(d.frecuencia, 1)} Hz</b></div><div><span>Impulsos (1 s)</span><b>${ultimos}</b></div>
      <div><span>Disparos totales</span><b>${fmt(d.disparos)}</b></div><div><span>τ membrana</span><b>${fmt(d.tau_membrana, 1)} ms</b></div>
      ${d.tasa_objetivo !== null ? `<div><span>Frecuencia objetivo</span><b>${fmt(d.tasa_objetivo, 0)} Hz</b></div>` : ""}
      <div><span>Refractario</span><b>${fmt(d.refractario_ms, 0)} ms</b></div>
    </div>
    <h4 class="nota" style="margin:12px 0 4px">Entrantes (${d.entrantes.length}) · peso efectivo y cambio desde el nacimiento</h4>
    <ul class="conexiones">${d.entrantes.sort((a, b) => Math.abs(b.efectivo) - Math.abs(a.efectivo)).map(conexion).join("") || "<li><span>Ninguna (recibe la corriente de los sentidos)</span></li>"}</ul>
    <h4 class="nota" style="margin:12px 0 4px">Salientes (${d.salientes.length})</h4>
    <ul class="conexiones">${d.salientes.sort((a, b) => Math.abs(b.efectivo) - Math.abs(a.efectivo)).map(conexion).join("") || "<li><span>Ninguna</span></li>"}</ul>
    <div class="estimulo-control">
      <label class="deslizador"><span>Estímulo directo <output id="o-estimulo">${d.corriente_usuario ? fmt(d.corriente_usuario, 0) : "0"} mV</output></span>
        <input type="range" id="estimulo" min="-40" max="60" step="1" value="${d.corriente_usuario || 25}"></label>
      <div class="botones"><button class="boton" id="aplicar-estimulo"><svg><use href="#i-chispa"/></svg>Aplicar</button>
        <button class="boton suave" id="quitar-estimulo" ${d.corriente_usuario ? "" : "disabled"}>Quitar</button></div>
      <p class="ayuda">Inyecta una corriente constante en esta neurona hasta que la quites. Positiva excita; negativa inhibe.</p>
    </div>`;
  $("#estimulo").addEventListener("input", (e) => { $("#o-estimulo").textContent = `${e.target.value} mV`; });
  $("#aplicar-estimulo").addEventListener("click", () => estimular(Number($("#estimulo").value)));
  $("#quitar-estimulo").addEventListener("click", () => estimular(0));
  gPesos.data.datasets = d.historial_pesos.map((h, k) => ({
    label: h.etiqueta.replace(/^sens·|^motora·|^necesidad·/, ""), data: h.puntos.map(([x, y]) => ({ x, y })),
    borderColor: SERIE[k % SERIE.length], borderWidth: 1.6, tension: 0.2,
  }));
  gPesos.update("none");
}

async function estimular(corriente) {
  const r = await intentar(post(`/api/criaturas/${estado.seleccionada}/estimular`, { neurona: elegida, corriente }),
    corriente ? `Estímulo de ${corriente > 0 ? "+" : ""}${corriente} mV aplicado` : "Estímulo retirado");
  if (r) detalleNeurona();
}

// ── Matriz sentido → acción: lo que ha cambiado por aprendizaje ────────────────────────
function pintarMatriz() {
  if (!estructura) { $("#matriz").innerHTML = ""; return; }
  const { canales, acciones, neuronas, sinapsis: s } = estructura;
  const motoras = neuronas.filter((n) => n.poblacion === "motor").map((n) => n.i);
  const inicioMotor = Math.min(...motoras);
  const porAccion = motoras.length / acciones.length;
  const suma = canales.map(() => acciones.map(() => [0, 0]));
  for (let k = 0; k < s.pre.length; k++) {
    if (s.via[k] !== "sensorial→motora") continue;
    const c = s.pre[k], a = Math.floor((s.post[k] - inicioMotor) / porAccion);
    if (!suma[c] || !suma[c][a]) continue;
    suma[c][a][0] += s.peso[k] - s.peso_inicial[k];
    suma[c][a][1] += 1;
  }
  let max = 0.05;
  suma.forEach((f) => f.forEach(([d, n]) => { if (n) max = Math.max(max, Math.abs(d / n)); }));
  const celda = (d, n, c, a) => {
    if (!n) return `<span class="c"></span>`;
    const v = d / n, f = Math.min(1, Math.abs(v) / max);
    const color = v >= 0 ? `color-mix(in oklch, var(--menta) ${f * 100}%, var(--linea-fina))` : `color-mix(in oklch, var(--rosa) ${f * 100}%, var(--linea-fina))`;
    return `<span class="c" style="background:${color}" title="${esc(canales[c])} → ${esc(NOMBRE_ACCION[acciones[a]] || acciones[a])}: ${v > 0 ? "+" : ""}${fmt(v, 3)} mV"></span>`;
  };
  $("#matriz").style.gridTemplateColumns = `minmax(110px, auto) repeat(${acciones.length}, minmax(18px, 1fr))`;
  $("#matriz").innerHTML = `<span></span>${acciones.map((a) => `<span class="etq etq-acc">${esc(NOMBRE_ACCION[a] || a)}</span>`).join("")}` +
    canales.map((c, ci) => `<span class="etq" title="${esc(c)}">${esc(c.replace(/^vista·|^olfato·|^tacto·/, (m) => m[0] + "·"))}</span>${acciones.map((_, ai) => celda(...suma[ci][ai], ci, ai)).join("")}`).join("") +
    `<p class="ayuda" style="grid-column:1/-1">Verde: la conexión se ha reforzado; rosa: se ha debilitado. Escala ±${fmt(max, 2)} mV.</p>`;
}
