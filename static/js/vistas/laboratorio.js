// Laboratorio: intervenir en el mundo, guardar estados y lanzar experimentos repetibles.
import { estado, nombreEspecie } from "../estado.js";
import { $, $$, api, post, aviso, escuchar, emitir, esc, fmt, intentar, grafica, SERIE, colorTono, hexATono } from "../util.js";

const PLANTILLAS = {
  aprendizaje: [{ nombre: "Con aprendizaje", ajustes: { aprendizaje: true } }, { nombre: "Sin aprendizaje", ajustes: { aprendizaje: false } }],
  temperatura: [{ nombre: "Templado", ajustes: {} }, { nombre: "Frío (−8 °C)", ajustes: { temperatura_ajuste: -8 } }],
  sequia: [{ nombre: "Normal", ajustes: {} }, { nombre: "Sequía", ajustes: { sequia: true } }],
  mutacion: [
    { nombre: "Mutación 0,08", ajustes: { reproduccion: true, evolucion: true, tasa_mutacion: 0.08 } },
    { nombre: "Mutación 0,25", ajustes: { reproduccion: true, evolucion: true, tasa_mutacion: 0.25 } },
  ],
  ruido: [{ nombre: "Ruido ×1", ajustes: {} }, { nombre: "Ruido ×2", ajustes: { multiplicador_ruido: 2 } }],
};

let mapa, mctx, fondoMapa = null, estatico = null, herramienta = "comida", visible = false;
let experimentos = [], abierto = null, comparar = new Set(), gExp = null;

export async function iniciar() {
  mapa = $("#mapa");
  mctx = mapa.getContext("2d");
  new ResizeObserver(() => { fondoMapa = null; pintarMapa(); }).observe(mapa);
  mapa.addEventListener("click", tocarMapa);
  $$("#mapa-herramientas button").forEach((b) => b.addEventListener("click", () => {
    herramienta = b.dataset.h;
    $$("#mapa-herramientas button").forEach((x) => x.classList.toggle("activa", x === b));
  }));
  escuchar("mundo", () => { if (visible) pintarMapa(); });
  escuchar("reinicio", async () => { estatico = null; fondoMapa = null; await cargarConfig(); listarEstados(); });

  // acciones directas
  $$("[data-lab]").forEach((b) => b.addEventListener("click", () => accionBoton(b.dataset.lab)));
  $("#lab-especie").addEventListener("change", (e) => { estado.especieLab = e.target.value; });
  deslizador("#lab-temp", "#o-temp", (v) => `${v > 0 ? "+" : ""}${v} °C`, (v) => ["temperatura", { ajuste: v }]);
  deslizador("#lab-regen", "#o-regen", (v) => `×${fmt(v, 2)}`, (v) => ["regeneracion", { valor: v }]);
  deslizador("#lab-lluvia", "#o-lluvia", (v) => `×${fmt(v, 2)}`, (v) => ["lluvia", { probabilidad: v }]);
  deslizador("#lab-repro", "#o-repro", (v) => `×${fmt(v, 2)}`, (v) => ["reproduccion", { velocidad: v }]);
  deslizador("#lab-mut", "#o-mut", (v) => fmt(v, 3), (v) => ["mutacion", { tasa: v }]);
  deslizador("#lab-eta", "#o-eta", (v) => `×${fmt(v, 2)}`, (v) => ["neuronal", { multiplicador_aprendizaje: v }]);
  deslizador("#lab-ruido", "#o-ruido", (v) => `×${fmt(v, 2)}`, (v) => ["neuronal", { multiplicador_ruido: v }]);
  interruptor("#lab-sequia", (a) => ["sequia", { activa: a }], (a) => (a ? "Sequía provocada" : "Fin de la sequía provocada"));
  interruptor("#lab-evolucion", (a) => ["evolucion", { activa: a }], (a) => (a ? "Evolución activada" : "Evolución desactivada: las crías nacen con el genoma de su especie"));
  interruptor("#lab-reproduccion", (a) => ["reproduccion", { activa: a }], (a) => (a ? "Reproducción activada" : "Reproducción desactivada"));
  interruptor("#lab-inmigracion", (a) => ["inmigracion", { activa: a }], (a) => (a ? "Inmigración activada" : "Inmigración desactivada"));
  interruptor("#lab-aprendizaje", (a) => ["aprendizaje", { activo: a }], (a) => (a ? "Aprendizaje activado en todos los cerebros" : "Aprendizaje desactivado: los pesos quedan congelados"));
  $$("[data-origen]").forEach((b) => b.addEventListener("click", async () => {
    const r = await intentar(post("/api/lab/origen", { grupo: b.dataset.origen }), "Valores de origen restaurados");
    if (r !== null) await cargarConfig();
  }));

  $("#guardar-estado").addEventListener("click", guardarEstado);
  $("#lista-estados").addEventListener("click", accionEstado);
  $("#nuevo-eco").addEventListener("click", nuevoEcosistema);
  $("#form-exp").addEventListener("submit", lanzarExperimento);
  $("#lista-exp").addEventListener("click", tocarExperimento);
  escuchar("experimento", progresoExperimento);
  await cargarConfig();
}

export function mostrar() {
  visible = true;
  rellenarEspecies();
  listarEstados();
  listarExperimentos();
  pintarMapa();
}
export function ocultar() { visible = false; }

async function cargarConfig() {
  const c = await api("/api/lab/config");
  const poner = (sel, v, out, f) => { $(sel).value = v; $(out).textContent = f(Number(v)); };
  poner("#lab-temp", c.temperatura_ajuste, "#o-temp", (v) => `${v > 0 ? "+" : ""}${v} °C`);
  poner("#lab-regen", c.regeneracion_recursos, "#o-regen", (v) => `×${fmt(v, 2)}`);
  poner("#lab-lluvia", c.lluvia_probabilidad, "#o-lluvia", (v) => `×${fmt(v, 2)}`);
  poner("#lab-repro", c.velocidad_reproduccion, "#o-repro", (v) => `×${fmt(v, 2)}`);
  poner("#lab-mut", c.tasa_mutacion, "#o-mut", (v) => fmt(v, 3));
  poner("#lab-eta", c.multiplicador_aprendizaje ?? 1, "#o-eta", (v) => `×${fmt(v, 2)}`);
  poner("#lab-ruido", c.multiplicador_ruido ?? 1, "#o-ruido", (v) => `×${fmt(v, 2)}`);
  $("#lab-sequia").checked = !!c.sequia;
  $("#lab-evolucion").checked = !!c.evolucion;
  $("#lab-reproduccion").checked = !!c.reproduccion;
  $("#lab-inmigracion").checked = !!c.inmigracion;
  $("#lab-aprendizaje").checked = !!c.aprendizaje;
}

function deslizador(sel, out, formato, accion) {
  const el = $(sel);
  el.addEventListener("input", () => { $(out).textContent = formato(Number(el.value)); });
  el.addEventListener("change", () => {
    const [a, d] = accion(Number(el.value));
    intentar(post(`/api/lab/${a}`, d), `${el.closest("label").querySelector("span").firstChild.textContent.trim()}: ${formato(Number(el.value))}`);
  });
}

function interruptor(sel, accion, texto) {
  const el = $(sel);
  el.addEventListener("change", async () => {
    const [a, d] = accion(el.checked);
    const r = await intentar(post(`/api/lab/${a}`, d), texto(el.checked));
    if (r === null) el.checked = !el.checked;
  });
}

function rellenarEspecies() {
  const sel = $("#lab-especie");
  const actual = sel.value || estado.especieLab || "lumis";
  sel.innerHTML = Object.values(estado.especies).map((e) =>
    `<option value="${esc(e.identificador)}" ${e.identificador === actual ? "selected" : ""}>${esc(e.nombre)} · ${esc(e.dieta)}</option>`).join("");
  estado.especieLab = sel.value;
}

async function accionBoton(accion) {
  const datos = {
    anadir_criatura: { especie: $("#lab-especie").value, cantidad: Number($("#lab-cantidad").value) },
    depredador: { cantidad: 1 },
    anadir_comida: { cantidad: 15, radio: 10 },
    eliminar_recursos: { fraccion: 1 },
  }[accion];
  if (accion === "eliminar_recursos" && !confirm("¿Quitar toda la comida del mundo? Volverá a crecer poco a poco.")) return;
  const textos = {
    anadir_criatura: (r) => `${r.length} ${nombreEspecie(datos.especie)} añadidas`,
    depredador: () => "Depredador introducido",
    anadir_comida: (n) => `${n} frutas en el centro`,
    eliminar_recursos: (n) => `${n} unidades de comida retiradas`,
  };
  await intentar(post(`/api/lab/${accion}`, datos), textos[accion]);
}

// ── Mapa 2D ────────────────────────────────────────────────────────────────────────────
async function pintarMapa() {
  if (!mapa.clientWidth) return;
  if (!estatico) {
    estatico = await api("/api/mundo/estatico");
    fondoMapa = null;
  }
  const dpr = Math.min(2, devicePixelRatio);
  const w = mapa.clientWidth, h = mapa.clientHeight;
  if (mapa.width !== Math.round(w * dpr)) { mapa.width = Math.round(w * dpr); mapa.height = Math.round(h * dpr); fondoMapa = null; }
  const esc_ = w / estatico.lado;
  if (!fondoMapa) {
    fondoMapa = document.createElement("canvas");
    fondoMapa.width = mapa.width; fondoMapa.height = mapa.height;
    const c = fondoMapa.getContext("2d");
    c.scale(dpr, dpr);
    const a = estatico.alturas, r = estatico.resolucion, nivel = estatico.agua;
    for (let i = 0; i < a.length; i++) for (let j = 0; j < a.length; j++) {
      const z = a[i][j];
      c.fillStyle = z < nivel ? "#a9cdf2" : z < nivel + 0.6 ? "#eadcc2" : z < 9 ? `hsl(${110 - z * 2} 38% ${80 - z * 1.2}%)` : z < 16 ? "#c9c1d6" : "#f4f1fa";
      c.fillRect(j * r * esc_, i * r * esc_, r * esc_ + 0.6, r * esc_ + 0.6);
    }
    for (const t of estatico.arboles) { c.fillStyle = "#7fbf8e"; c.beginPath(); c.arc(t.x * esc_, t.y * esc_, t.copa * esc_ * 0.8, 0, 7); c.fill(); }
    for (const roca of estatico.rocas) { c.fillStyle = "#a99fbb"; c.beginPath(); c.arc(roca.x * esc_, roca.y * esc_, roca.radio * esc_, 0, 7); c.fill(); }
    for (const f of estatico.refugios) {
      c.strokeStyle = "#9b7ff0"; c.lineWidth = 2; c.fillStyle = "rgba(240,232,255,.7)";
      c.beginPath(); c.arc(f.x * esc_, f.y * esc_, f.radio * esc_, 0, 7); c.fill(); c.stroke();
    }
  }
  mctx.setTransform(1, 0, 0, 1, 0, 0);
  mctx.clearRect(0, 0, mapa.width, mapa.height);
  mctx.drawImage(fondoMapa, 0, 0);
  mctx.scale(dpr, dpr);
  const rec = estado.recursos;
  if (rec) {
    rec.arbustos.forEach(([x, y], i) => {
      mctx.fillStyle = rec.bayas[i] ? "#e56b8f" : "#9bbf9f";
      mctx.beginPath(); mctx.arc(x * esc_, y * esc_, 1.6 + rec.bayas[i] * 0.5, 0, 7); mctx.fill();
    });
    mctx.fillStyle = "#ffa24f";
    for (const [x, y] of rec.frutas) { mctx.beginPath(); mctx.arc(x * esc_, y * esc_, 2, 0, 7); mctx.fill(); }
  }
  for (const c of estado.mundo?.criaturas || []) {
    const e = estado.especies[c.e];
    const carn = e?.dieta === "carnívora";
    mctx.fillStyle = colorTono(c.tono, carn);
    mctx.strokeStyle = carn ? "#3b2350" : "#fff";
    mctx.lineWidth = 1.5;
    mctx.beginPath(); mctx.arc(c.x * esc_, c.y * esc_, carn ? 5 : 4, 0, 7); mctx.fill(); mctx.stroke();
    mctx.beginPath(); mctx.moveTo(c.x * esc_, c.y * esc_); mctx.lineTo((c.x + Math.cos(c.a) * 3) * esc_, (c.y + Math.sin(c.a) * 3) * esc_); mctx.stroke();
  }
}

async function tocarMapa(e) {
  if (!estatico) return;
  const caja = mapa.getBoundingClientRect();
  const x = ((e.clientX - caja.left) / caja.width) * estatico.lado, y = ((e.clientY - caja.top) / caja.height) * estatico.lado;
  const acciones = {
    comida: ["anadir_comida", { x, y, cantidad: 10, radio: 5 }, (n) => `${n} frutas en (${fmt(x)}, ${fmt(y)})`],
    obstaculo: ["obstaculo", { x, y, radio: 2 }, () => "Obstáculo colocado"],
    criatura: ["anadir_criatura", { x, y, especie: $("#lab-especie").value, cantidad: 1 }, () => `Llega una ${nombreEspecie($("#lab-especie").value)}`],
    depredador: ["depredador", { x, y, cantidad: 1 }, () => "Depredador introducido"],
    borrar: ["eliminar_recursos", { x, y, radio: 10 }, (n) => `${n} unidades de comida retiradas`],
  };
  const [a, d, t] = acciones[herramienta];
  const r = await intentar(post(`/api/lab/${a}`, d), t);
  if (r && herramienta === "obstaculo") { estatico.rocas.push(r); fondoMapa = null; pintarMapa(); }
}

// ── Estados guardados ──────────────────────────────────────────────────────────────────
async function listarEstados() {
  try {
    const lista = await api("/api/estados");
    $("#lista-estados").innerHTML = lista.map((e) => `<li data-id="${e.id}">
      <div><b>${esc(e.nombre)}</b><small>tick ${fmt(e.tick)} · día ${e.resumen?.dia ?? "—"} · ${e.resumen?.vivas ?? "—"} vivas · ${fmt(e.tamano / 1048576, 1)} MB · ${esc(e.creado)}</small></div>
      <div class="botones"><button class="boton suave" data-a="cargar">Cargar</button><button class="boton suave peligro" data-a="borrar" aria-label="Borrar">${"✕"}</button></div></li>`).join("") ||
      `<li><small class="nota">Aún no hay estados guardados. Cada ${fmt(3000)} pasos se guarda uno automático.</small></li>`;
  } catch (e) { /* sin base de datos */ }
}

async function guardarEstado() {
  const nombre = $("#estado-nombre").value.trim() || `Estado del ${new Date().toLocaleString("es-ES")}`;
  $("#guardar-estado").disabled = true;
  const r = await intentar(post("/api/estados", { nombre }), "Estado guardado");
  $("#guardar-estado").disabled = false;
  if (r) { $("#estado-nombre").value = ""; listarEstados(); }
}

async function accionEstado(e) {
  const b = e.target.closest("button");
  if (!b) return;
  const id = b.closest("li").dataset.id;
  if (b.dataset.a === "cargar") {
    if (!confirm("Se cargará ese estado como una rama nueva del ecosistema. ¿Seguir?")) return;
    b.disabled = true;
    const r = await intentar(post(`/api/estados/${id}/cargar`));
    b.disabled = false;
    if (r) aviso(`Cargado: ${r.nombre}`);
  } else if (confirm("¿Borrar este estado guardado?")) {
    await intentar(api(`/api/estados/${id}`, { metodo: "DELETE" }), "Estado borrado");
    listarEstados();
  }
}

async function nuevoEcosistema() {
  if (!confirm("Se empezará un ecosistema nuevo (el actual queda guardado en la base de datos). ¿Seguir?")) return;
  const datos = {
    nombre: $("#eco-nombre").value.trim(), semilla: Number($("#eco-semilla").value),
    ajustes: { poblacion_inicial: Number($("#eco-poblacion").value) },
  };
  await intentar(post("/api/ecosistemas", datos), (r) => `Nuevo ecosistema: ${r.nombre}`);
}

// ── Experimentos ───────────────────────────────────────────────────────────────────────
async function lanzarExperimento(e) {
  e.preventDefault();
  const f = new FormData(e.target);
  const datos = {
    nombre: f.get("nombre"), condiciones: PLANTILLAS[f.get("plantilla")], replicas: Number(f.get("replicas")),
    ticks: Number(f.get("ticks")), semilla_base: Number(f.get("semilla_base")),
    descripcion: $("option:checked", e.target.elements.plantilla).textContent,
  };
  const r = await intentar(post("/api/experimentos", datos), "Experimento en marcha");
  if (r) { abierto = r.id; listarExperimentos(); }
}

function progresoExperimento(p) {
  const caja = $("#exp-progreso");
  caja.hidden = p.estado !== "en curso";
  caja.querySelector("span").style.width = `${(100 * p.hechas) / Math.max(1, p.total)}%`;
  caja.querySelector("b").textContent = `Experimento ${p.id}: ${p.hechas} de ${p.total} simulaciones`;
  if (p.estado !== "en curso") {
    aviso(p.estado === "terminado" ? `Experimento ${p.id} terminado` : `El experimento ${p.id} ha fallado`, p.estado === "terminado" ? "ok" : "error");
    if (visible) listarExperimentos();
  }
}

async function listarExperimentos() {
  try {
    const r = await api("/api/experimentos");
    experimentos = r.experimentos;
    if (r.progreso?.estado === "en curso") progresoExperimento(r.progreso);
  } catch (e) { return; }
  $("#lista-exp").innerHTML = experimentos.map((x) => `<li data-id="${x.id}" class="${x.id === abierto ? "activa" : ""}">
    <input type="checkbox" data-comparar aria-label="Comparar" ${comparar.has(x.id) ? "checked" : ""} ${x.estado !== "terminado" ? "disabled" : ""}>
    <div><b>${esc(x.nombre)}</b><small>${x.configuracion.replicas} réplicas × ${fmt(x.configuracion.ticks)} ticks · semilla ${x.configuracion.semilla_base}</small></div>
    <span class="estado-exp ${x.estado.replace(" ", "-")}">${esc(x.estado)}</span></li>`).join("") ||
    `<li><small class="nota">Aún no hay experimentos. Elige una plantilla y lánzalo.</small></li>`;
  if (comparar.size === 2) pintarComparacion();
  else if (abierto) abrirExperimento(abierto);
}

async function tocarExperimento(e) {
  const li = e.target.closest("li[data-id]");
  if (!li) return;
  const id = Number(li.dataset.id);
  if (e.target.matches("[data-comparar]")) {
    if (e.target.checked) comparar.add(id); else comparar.delete(id);
    if (comparar.size > 2) { const [primero] = comparar; comparar.delete(primero); listarExperimentos(); return; }
    if (comparar.size === 2) pintarComparacion();
    return;
  }
  abierto = id;
  $$("#lista-exp li").forEach((x) => x.classList.toggle("activa", Number(x.dataset.id) === id));
  abrirExperimento(id);
}

function lectura(res) {
  const [a, ...otras] = res.condiciones;
  return otras.map((b) => {
    const f = b.frente_a_primera;
    const dv = b.vida_media.media - a.vida_media.media;
    return `«${esc(b.nombre)}» frente a «${esc(a.nombre)}»: vida media ${dv >= 0 ? "+" : ""}${fmt(dv)} pasos; vive más en ${f.vida_media.gana} de ${f.vida_media.de} réplicas` +
      `${f.vida_media.empata ? ` (${f.vida_media.empata} empates)` : ""}; come más en ${f.comidas.gana} de ${f.comidas.de}.` +
      (f.vida_media.de < 5 ? " Con tan pocas réplicas la diferencia puede ser azar: repítelo con más semillas." : "");
  }).join("<br>");
}

async function abrirExperimento(id) {
  let x;
  try { x = await api(`/api/experimentos/${id}`); } catch (e) { return; }
  const caja = $("#exp-detalle");
  const conf = x.configuracion;
  if (x.estado !== "terminado") {
    caja.innerHTML = `<h3>${esc(x.nombre)}</h3><p class="nota">${esc(x.estado)}${x.resultados?.error ? `: ${esc(x.resultados.error)}` : ""}</p>
      <p class="nota">${conf.condiciones.map((c) => esc(c.nombre)).join(" frente a ")} · ${conf.replicas} réplicas.</p>
      ${x.estado !== "en curso" ? `<div class="botones"><button class="boton suave" data-relanzar="${x.id}">Lanzar</button></div>` : ""}`;
    caja.querySelector("[data-relanzar]")?.addEventListener("click", async () => { await intentar(post(`/api/experimentos/${x.id}/lanzar`), "Experimento en marcha"); listarExperimentos(); });
    return;
  }
  const res = x.resultados;
  caja.innerHTML = `<h3>${esc(x.nombre)}</h3>
    <p class="nota">${esc(x.descripcion || "")} · ${conf.replicas} réplicas (semillas ${conf.semilla_base}–${conf.semilla_base + conf.replicas - 1}) × ${fmt(conf.ticks)} pasos · ${fmt(res.segundos, 0)} s de cálculo</p>
    <div class="lectura">${lectura(res)}</div>
    <div class="lienzo"><canvas id="g-exp"></canvas></div>
    <div class="tabla-envoltura"><table class="tabla"><thead><tr><th>Condición</th><th class="n">Vida media</th><th class="n">Supervivientes</th><th class="n">Comidas</th><th class="n">Bebidas</th></tr></thead>
    <tbody>${res.condiciones.map((c) => `<tr><td>${esc(c.nombre)}</td>
      <td class="n">${fmt(c.vida_media.media)} ± ${fmt(c.vida_media.desviacion)}</td><td class="n">${fmt(c.supervivientes.media, 1)} ± ${fmt(c.supervivientes.desviacion, 1)}</td>
      <td class="n">${fmt(c.comidas.media, 1)} ± ${fmt(c.comidas.desviacion, 1)}</td><td class="n">${fmt(c.bebidas.media, 1)} ± ${fmt(c.bebidas.desviacion, 1)}</td></tr>`).join("")}</tbody></table></div>
    <div class="botones" style="margin-top:12px">
      <button class="boton suave" data-repetir>Repetir igual</button>
      <button class="boton suave" data-repetir-otras>Repetir con otras semillas</button>
      <a class="pildora" href="/api/exportar/experimento-${x.id}.csv" download>CSV</a>
      <a class="pildora" href="/api/exportar/experimento-${x.id}.json" download>JSON</a>
      <button class="boton suave peligro" data-borrar>Borrar</button></div>`;
  gExp?.destroy();
  gExp = grafica($("#g-exp"), {
    type: "line",
    data: { labels: res.condiciones[0].tasa_consumo.map((_, i) => `${fmt(((i + 1) * res.ventana_ticks) / 1000, 0)}k`),
      datasets: res.condiciones.map((c, i) => ({ label: c.nombre, data: c.tasa_consumo, borderColor: SERIE[i], backgroundColor: SERIE[i], pointRadius: 3 })) },
    options: { scales: { y: { title: { display: true, text: "consumos por criatura y 1000 pasos" }, beginAtZero: true }, x: { title: { display: true, text: "pasos transcurridos" } } } },
  });
  caja.querySelector("[data-repetir]").addEventListener("click", () => repetir(x.id));
  caja.querySelector("[data-repetir-otras]").addEventListener("click", () => repetir(x.id, conf.semilla_base + 1000));
  caja.querySelector("[data-borrar]").addEventListener("click", async () => {
    if (!confirm("¿Borrar este experimento y sus resultados?")) return;
    await intentar(api(`/api/experimentos/${x.id}`, { metodo: "DELETE" }), "Experimento borrado");
    abierto = null; comparar.delete(x.id); listarExperimentos();
    $("#exp-detalle").innerHTML = "";
  });
}

async function repetir(id, semilla) {
  const r = await intentar(post(`/api/experimentos/${id}/repetir`, semilla === undefined ? {} : { semilla_base: semilla }), "Repetición en marcha");
  if (r) { abierto = r.id; listarExperimentos(); }
}

async function pintarComparacion() {
  const [a, b] = await Promise.all([...comparar].map((id) => api(`/api/experimentos/${id}`)));
  const caja = $("#exp-detalle");
  caja.innerHTML = `<h3>Comparación</h3><p class="nota">${esc(a.nombre)} · ${esc(b.nombre)}</p><div class="lienzo"><canvas id="g-exp"></canvas></div>
    <div class="tabla-envoltura"><table class="tabla"><thead><tr><th>Experimento · condición</th><th class="n">Vida media</th><th class="n">Comidas</th><th class="n">Bebidas</th></tr></thead><tbody>
    ${[a, b].flatMap((x) => x.resultados.condiciones.map((c) => `<tr><td>${esc(x.nombre)} · ${esc(c.nombre)}</td><td class="n">${fmt(c.vida_media.media)} ± ${fmt(c.vida_media.desviacion)}</td>
      <td class="n">${fmt(c.comidas.media, 1)}</td><td class="n">${fmt(c.bebidas.media, 1)}</td></tr>`)).join("")}</tbody></table></div>`;
  gExp?.destroy();
  const datasets = [a, b].flatMap((x, k) => x.resultados.condiciones.map((c, i) => ({
    label: `${x.nombre.slice(0, 24)} · ${c.nombre}`, data: c.tasa_consumo.map((y, j) => ({ x: (j + 1) * x.resultados.ventana_ticks, y })),
    borderColor: SERIE[k * 2 + i], borderDash: k ? [6, 4] : [], pointRadius: 3,
  })));
  gExp = grafica($("#g-exp"), { type: "line", data: { datasets },
    options: { parsing: false, scales: { x: { type: "linear", title: { display: true, text: "pasos" } }, y: { beginAtZero: true, title: { display: true, text: "consumos por criatura y 1000 pasos" } } } } });
}

export { emitir, hexATono };
