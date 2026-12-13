// Panel principal: seis cifras del ecosistema, gráficas en tiempo real y, plegadas debajo, todas
// las estadísticas (se cargan solo al desplegarlas).
import { estado, nombreEspecie } from "../estado.js";
import { $, escuchar, esc, fmt, icono, grafica, SERIE, colorTono, hexATono, ejeTiempo, tituloTiempo, tiempoMundo } from "../util.js";
import { abrir } from "../inspector.js";

const MAX_PUNTOS = 360;
// Temperatura, velocidad y tiempo ya están en la barra de arriba: aquí solo lo que no se ve allí
const FICHAS = [
  { k: "vivas", n: "Criaturas vivas", i: "cria", c: "oklch(90% 0.06 168)", cf: "var(--ok)" },
  { k: "nacimientos", n: "Nacimientos", i: "corazon", c: "oklch(91% 0.06 350)", cf: "var(--rosa)" },
  { k: "generacion", n: "Generación", i: "arbol", c: "oklch(91% 0.06 295)" },
  { k: "recursos", n: "Comida disponible", i: "hoja", c: "oklch(91% 0.07 140)", cf: "var(--menta)" },
  { k: "actividad", n: "Actividad neuronal", i: "cerebro", c: "oklch(91% 0.06 295)" },
  { k: "diversidad", n: "Variedad genética", i: "especie", c: "oklch(91% 0.05 250)", cf: "var(--cielo)",
    t: "Dispersión media de los genes de las criaturas vivas (0 = todas iguales)" },
];
const ICONOS_EVENTO = { nacimiento: "cria", muerte: "calavera", laboratorio: "lab", "inmigración": "mas", "depredación": "depredador" };

let g = {};
let previos = {};
let stats = null, statsAbiertas = false, visible = false;
const CLAVE_STATS = "neurolife.estadisticas";

export function iniciar() {
  $("#fichas").innerHTML = FICHAS.map((f) => `<div class="ficha" style="--c:${f.c};${f.cf ? `--c-fuerte:${f.cf}` : ""}" data-f="${f.k}"${f.t ? ` title="${esc(f.t)}"` : ""}>
    <span>${icono(f.i)}${f.n}</span><b>—</b><small>&nbsp;</small></div>`).join("");
  crearGraficas();
  escuchar("resumen", pintarFichas);
  escuchar("series", anadirPuntos);
  escuchar("eventos", pintarEventos);
  escuchar("reinicio", () => { Object.values(g).forEach((x) => x.destroy()); crearGraficas(); pintarEventos(); });
  escuchar("tema", () => { Object.values(g).forEach((x) => x.destroy()); crearGraficas(); });
  $("#eventos-panel").addEventListener("click", (e) => {
    const li = e.target.closest("[data-criatura]");
    if (li) abrir(li.dataset.criatura);
  });
  if (estado.resumen) pintarFichas(estado.resumen);
  pintarEventos();

  $("#ver-todo").addEventListener("click", () => desplegar(!statsAbiertas, true));
  // el menú de exportar se cierra al elegir o al tocar fuera
  const menu = $(".menu-exportar");
  document.addEventListener("click", (e) => { if (menu.open && (!menu.contains(e.target) || e.target.closest("a"))) menu.open = false; });
  let recordado = false;
  try { recordado = localStorage.getItem(CLAVE_STATS) === "1"; } catch (e) { /* sin almacenamiento */ }
  if (recordado) desplegar(true, false);
}

export function mostrar() {
  visible = true;
  Object.values(g).forEach((x) => x.resize());
  if (statsAbiertas) stats?.mostrar();
}

export function ocultar() {
  visible = false;
  stats?.ocultar();
}

/** Ruta antigua #estadisticas: despliega las gráficas y baja hasta ellas. */
export async function ir() {
  await desplegar(true, false);
  $("#panel-mas").scrollIntoView({ behavior: "smooth", block: "start" });
}

async function desplegar(abrir, recordar) {
  statsAbiertas = abrir;
  $("#panel-estadisticas").hidden = !abrir;
  $("#ver-todo").setAttribute("aria-expanded", String(abrir));
  $("#ver-todo span").textContent = abrir ? "Ocultar las gráficas detalladas" : "Ver todas las gráficas";
  if (recordar) try { localStorage.setItem(CLAVE_STATS, abrir ? "1" : "0"); } catch (e) { /* sin almacenamiento */ }
  if (!abrir) { stats?.ocultar(); return; }
  if (!stats) {
    stats = await import("./estadisticas.js");
    stats.iniciar();
  }
  if (visible && statsAbiertas) stats.mostrar();
}

function ficha(k, valor, sub) {
  const el = $(`[data-f="${k}"]`);
  if (!el) return;
  const b = el.querySelector("b");
  if (b.textContent !== valor) {
    b.textContent = valor;
    if (previos[k] !== undefined) { b.classList.remove("cambio"); void b.offsetWidth; b.classList.add("cambio"); }
    previos[k] = valor;
  }
  el.querySelector("small").textContent = sub || " ";
}

function pintarFichas(r) {
  const especies = Object.entries(r.por_especie || {}).filter(([, n]) => n).map(([e, n]) => `${n} ${nombreEspecie(e)}`).join(" · ");
  ficha("vivas", fmt(r.vivas), especies);
  ficha("nacimientos", fmt(r.nacimientos), `${fmt(r.muertes)} muertes · ${fmt(r.inmigrantes)} inmigrantes`);
  ficha("generacion", fmt(r.generacion_max), `media de las vivas ${fmt(r.generacion_media, 2)}`);
  ficha("recursos", fmt(r.recursos), "bayas y frutas");
  ficha("actividad", r.actividad_neuronal === null || r.actividad_neuronal === undefined ? "—" : `${fmt(r.actividad_neuronal, 1)} Hz`, "impulsos por segundo");
  ficha("diversidad", r.diversidad === null || r.diversidad === undefined ? "—" : fmt(r.diversidad, 3), "cuánto se diferencian sus genes");
}

function colorEspecie(id, i) {
  const e = estado.especies[id];
  if (!e) return SERIE[i % SERIE.length];
  return colorTono(e.genes_base?.tono ?? hexATono(e.color), e.dieta === "carnívora");
}

function crearGraficas() {
  const eje = (pos, titulo, extra = {}) => ({ position: pos, title: { display: !!titulo, text: titulo }, grid: { display: pos === "left" }, ...extra });
  const tpd = () => estado.ticksPorDia;
  const base = (datasets, escalas) => ({
    type: "line", data: { datasets },
    options: { parsing: false, interaction: { mode: "index", intersect: false }, scales: { x: ejeTiempo(tpd), ...escalas },
      plugins: { tooltip: { callbacks: { title: tituloTiempo(tpd) } } } },
  });
  const vacio = { vacio: true };
  g.poblacion = grafica($("#g-poblacion"), base([], { y: eje("left", "criaturas", { beginAtZero: true, stacked: true }) }), vacio);
  g.actividad = grafica($("#g-actividad"), base([
    { label: "Media", data: [], borderColor: SERIE[0], yAxisID: "y" },
    { label: "Motoras", data: [], borderColor: SERIE[2], yAxisID: "y" },
    { label: "Dopamina", data: [], borderColor: SERIE[5], yAxisID: "y2", borderDash: [4, 3] },
  ], { y: eje("left", "Hz", { beginAtZero: true }), y2: eje("right", "dopamina") }), vacio);
  g.recursos = grafica($("#g-recursos"), base([
    { label: "Comida", data: [], borderColor: SERIE[1], backgroundColor: "rgba(63,181,154,.12)", fill: true, yAxisID: "y" },
    { label: "Temperatura", data: [], borderColor: SERIE[2], yAxisID: "y2" },
  ], { y: eje("left", "unidades", { beginAtZero: true }), y2: eje("right", "°C") }), vacio);
  g.plasticidad = grafica($("#g-plasticidad"), base([
    { label: "Lo que han aprendido", data: [], borderColor: SERIE[0], backgroundColor: "rgba(143,116,224,.14)", fill: true, yAxisID: "y" },
    { label: "Variedad genética", data: [], borderColor: SERIE[3], yAxisID: "y2" },
  ], { y: eje("left", "cambio sináptico", { beginAtZero: true }), y2: eje("right", "variedad", { beginAtZero: true }) }), vacio);
  anadirPuntos(estado.series.slice(-MAX_PUNTOS));
}

function empujar(dataset, x, y) {
  dataset.data.push({ x, y: y ?? null });
  if (dataset.data.length > MAX_PUNTOS) dataset.data.shift();
}

function anadirPuntos(nuevas) {
  if (!g.poblacion || !nuevas.length) return;
  const pob = g.poblacion.data.datasets;
  for (const s of nuevas) {
    for (const id of Object.keys(s.por_especie || {})) {
      if (!pob.find((d) => d.id === id)) {
        const c = colorEspecie(id, pob.length);
        pob.push({ id, label: nombreEspecie(id), data: [], borderColor: c, backgroundColor: c.replace(")", " / .45)"), fill: true, borderWidth: 1.5 });
      }
    }
    for (const d of pob) empujar(d, s.tick, s.por_especie?.[d.id] ?? 0);
    const [a, m, dop] = g.actividad.data.datasets;
    empujar(a, s.tick, s.actividad_neuronal); empujar(m, s.tick, s.frecuencia_motora); empujar(dop, s.tick, s.dopamina);
    const [com, tem] = g.recursos.data.datasets;
    empujar(com, s.tick, s.recursos); empujar(tem, s.tick, s.temperatura);
    const [cs, dv] = g.plasticidad.data.datasets;
    empujar(cs, s.tick, s.cambio_sinaptico); empujar(dv, s.tick, s.diversidad);
  }
  Object.values(g).forEach((x) => x.update("none"));
}

let ultimoPintado = null;   // número del último evento ya pintado: solo se animan los nuevos

function pintarEventos() {
  const lista = estado.eventos.slice(-60).reverse();
  const tope = ultimoPintado;
  ultimoPintado = lista.length ? (lista[0].n ?? lista.length) : ultimoPintado;
  $("#cuaderno-n").textContent = `${estado.eventos.length} recientes`;
  $("#eventos-panel").innerHTML = lista.map((e) => `<li data-tipo="${esc(e.tipo)}" ${tope !== null && (e.n ?? 0) > tope ? 'class="nuevo"' : ""} ${e.criatura ? `data-criatura="${esc(e.criatura)}" style="cursor:pointer"` : ""}>
    <span class="e-icono">${icono(ICONOS_EVENTO[e.tipo] || "gota")}</span>
    <span>${esc(e.texto)}<small>${tiempoMundo(e.tick, estado.ticksPorDia)}</small></span></li>`).join("") ||
    `<li><span class="e-icono">${icono("gota")}</span><span>Todavía no ha pasado nada digno de anotar.</span></li>`;
}
