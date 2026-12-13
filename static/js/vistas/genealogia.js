// Árbol genealógico interactivo por generaciones, con ficha de herencia y comparación.
import { estado, seleccionar, nombreEspecie } from "../estado.js";
import { $, $$, api, escuchar, emitir, esc, fmt, colorTono, grafica, SERIE, aviso } from "../util.js";

const SVGNS = "http://www.w3.org/2000/svg";
const COL = 150, FILA = 26;

let datos = null, filtro = "todas", soloVivas = false, elegida = null, comparadas = [];
let vista = { x: -40, y: -40, w: 1200, h: 600 }, arrastre = null, gComp = null;
let posiciones = {}, visible = false, temporizador, tocada = false, limites = null;

export function iniciar() {
  const svg = $("#arbol");
  svg.addEventListener("pointerdown", (e) => {
    if (e.target.closest(".nodo")) return;
    arrastre = { x: e.clientX, y: e.clientY, vx: vista.x, vy: vista.y };
    tocada = true;
    svg.setPointerCapture(e.pointerId);
  });
  svg.addEventListener("pointermove", (e) => {
    if (!arrastre) return;
    const k = vista.w / svg.clientWidth;
    vista.x = arrastre.vx - (e.clientX - arrastre.x) * k;
    vista.y = arrastre.vy - (e.clientY - arrastre.y) * k;
    aplicarVista();
  });
  svg.addEventListener("pointerup", () => { arrastre = null; });
  svg.addEventListener("wheel", (e) => {
    e.preventDefault();
    tocada = true;
    const caja = svg.getBoundingClientRect();
    const px = vista.x + ((e.clientX - caja.left) / caja.width) * vista.w, py = vista.y + ((e.clientY - caja.top) / caja.height) * vista.h;
    const f = Math.exp(e.deltaY * 0.0012);
    vista.w = Math.max(250, Math.min(8000, vista.w * f));
    vista.h = vista.w * (caja.height / caja.width);
    vista.x = px - ((e.clientX - caja.left) / caja.width) * vista.w;
    vista.y = py - ((e.clientY - caja.top) / caja.height) * vista.h;
    aplicarVista();
  }, { passive: false });
  svg.addEventListener("click", (e) => {
    const n = e.target.closest(".nodo");
    if (n) elegir(n.dataset.id);
  });
  $("#arbol-vivas").addEventListener("change", (e) => { soloVivas = e.target.checked; tocada = false; dibujar(); });
  svg.addEventListener("dblclick", () => { tocada = false; ajustar(); });
  $("#arbol-filtro").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    filtro = b.dataset.f;
    tocada = false;
    $$("#arbol-filtro button").forEach((x) => x.classList.toggle("activa", x === b));
    dibujar();
  });
  $("#arbol-ficha").addEventListener("click", (e) => {
    const b = e.target.closest("[data-ir]");
    if (b) elegir(b.dataset.ir, true);
    if (e.target.closest("[data-comparar]")) anadirComparacion(elegida);
    if (e.target.closest("[data-inspector]")) { seleccionar(elegida); emitir("ir", "mundo"); }
  });
  $("#comparacion-limpiar").addEventListener("click", () => { comparadas = []; pintarComparacion(); dibujar(); });
  escuchar("reinicio", () => { elegida = null; comparadas = []; if (visible) cargar(); });
}

export async function mostrar() {
  visible = true;
  await cargar();
  if (estado.verGenealogia) { elegir(estado.verGenealogia, true); estado.verGenealogia = null; }
  temporizador = setInterval(cargar, 8000);
}
export function ocultar() { visible = false; clearInterval(temporizador); }

async function cargar() {
  try { datos = await api("/api/genealogia?limite=800"); } catch (e) { return; }
  const especies = [...new Set(datos.nodos.map((n) => n.especie))];
  $("#arbol-filtro").innerHTML = [["todas", "Todas"], ...especies.map((e) => [e, nombreEspecie(e)])]
    .map(([k, n]) => `<button type="button" data-f="${esc(k)}" class="${k === filtro ? "activa" : ""}">${esc(n)}</button>`).join("");
  dibujar();
}

function nodosVisibles() {
  const vivas = new Set(datos.vivas);
  const por = Object.fromEntries(datos.nodos.map((n) => [n.id, n]));
  let lista = datos.nodos.filter((n) => filtro === "todas" || n.especie === filtro);
  if (soloVivas) {
    // linajes vivos: las vivas y todos sus antepasados
    const keep = new Set();
    const subir = (id) => { if (keep.has(id) || !por[id]) return; keep.add(id); por[id].padres.forEach(subir); };
    lista.filter((n) => vivas.has(n.id)).forEach((n) => subir(n.id));
    lista = lista.filter((n) => keep.has(n.id));
  }
  return { lista, por, vivas };
}

function dibujar() {
  if (!datos) return;
  const svg = $("#arbol");
  const { lista, por, vivas } = nodosVisibles();
  const enLista = new Set(lista.map((n) => n.id));
  // columnas por generación; dentro, orden por la posición media de los padres
  const gens = {};
  lista.forEach((n) => (gens[n.generacion] ||= []).push(n));
  posiciones = {};
  const claves = Object.keys(gens).map(Number).sort((a, b) => a - b);
  let maxFilas = 0;
  for (const g of claves) {
    const col = gens[g];
    col.forEach((n) => {
      const ys = n.padres.filter((p) => posiciones[p]).map((p) => posiciones[p].y);
      n._orden = ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : (n.especie.charCodeAt(0) * 1000 + n.nacimiento / 1000);
    });
    col.sort((a, b) => a._orden - b._orden || a.nacimiento - b.nacimiento);
    col.forEach((n, i) => { posiciones[n.id] = { x: g * COL, y: i * FILA }; });
    maxFilas = Math.max(maxFilas, col.length);
  }
  const linaje = linajeDe(elegida, por);
  const partes = [];
  for (const g of claves) partes.push(`<g class="banda"><rect x="${g * COL - 30}" y="-34" width="${COL - 20}" height="${maxFilas * FILA + 46}" rx="18"></rect><text x="${g * COL - 18}" y="-14">Generación ${g} · ${gens[g].length}</text></g>`);
  for (const n of lista) {
    for (const p of n.padres) {
      if (!enLista.has(p)) continue;
      const a = posiciones[p], b = posiciones[n.id];
      const res = linaje.has(n.id) && linaje.has(p);
      partes.push(`<path class="enlace${res ? " resaltado" : ""}" d="M${a.x} ${a.y} C${a.x + COL * 0.5} ${a.y}, ${b.x - COL * 0.5} ${b.y}, ${b.x} ${b.y}"></path>`);
    }
  }
  for (const n of lista) {
    const p = posiciones[n.id];
    const carn = estado.especies[n.especie]?.dieta === "carnívora";
    const clase = ["nodo", n.muerte !== null && !vivas.has(n.id) ? "muerta" : "", n.id === elegida ? "sel" : "", comparadas.includes(n.id) ? "comparada" : ""].join(" ");
    partes.push(`<g class="${clase}" data-id="${esc(n.id)}" transform="translate(${p.x} ${p.y})"><title>${esc(n.nombre)} · ${esc(nombreEspecie(n.especie))} · gen ${n.generacion}${n.causa ? " · " + esc(n.causa) : ""}</title>
      <circle r="${vivas.has(n.id) ? 8 : 6.5}" fill="${colorTono(n.tono, carn)}"></circle>
      <text x="12" y="4">${esc(n.nombre)}${n.mutaciones ? ` · ${n.mutaciones}m` : ""}</text></g>`);
  }
  svg.innerHTML = partes.join("");
  $("#arbol-nota").textContent = `${lista.length} criaturas · ${claves.length} generaciones · ${vivas.size} vivas · arrastra para moverte, rueda para acercar, doble clic para encajar`;
  limites = { x0: (claves[0] ?? 0) * COL - 40, x1: (claves[claves.length - 1] ?? 0) * COL + COL, y0: -44, y1: maxFilas * FILA + 20 };
  if (!tocada) ajustar(); else aplicarVista();
}

/** Encaja todo el árbol en la vista (sin pasar de un zoom cómodo para leer los nombres). */
function ajustar() {
  const svg = $("#arbol");
  if (!limites || !svg.clientWidth) return aplicarVista();
  const aspecto = svg.clientHeight / svg.clientWidth;
  const w = limites.x1 - limites.x0, h = limites.y1 - limites.y0;
  vista.w = Math.max(520, w, h / aspecto);
  vista.h = vista.w * aspecto;
  vista.x = limites.x0 - (vista.w - w) / 2;
  vista.y = limites.y0 - Math.max(0, (vista.h - h) / 2) * (h < vista.h * 0.5 ? 0.3 : 1);
  aplicarVista();
}

function aplicarVista() {
  const svg = $("#arbol");
  if (svg.clientWidth) vista.h = vista.w * (svg.clientHeight / svg.clientWidth);
  svg.setAttribute("viewBox", `${vista.x} ${vista.y} ${vista.w} ${vista.h}`);
}

function linajeDe(id, por) {
  const s = new Set();
  if (!id || !por[id]) return s;
  const subir = (x) => { if (s.has(x) || !por[x]) return; s.add(x); por[x].padres.forEach(subir); };
  const bajar = (x) => { if (!por[x]) return; s.add(x); por[x].hijos.forEach(bajar); };
  subir(id); bajar(id);
  return s;
}

async function elegir(id, centrar = false) {
  elegida = id;
  dibujar();
  if (centrar && posiciones[id]) {
    vista.x = posiciones[id].x - vista.w / 2;
    vista.y = posiciones[id].y - vista.h / 2;
    aplicarVista();
  }
  let f;
  try { f = await api(`/api/genealogia/${id}`); } catch (e) { aviso(e.message, "error"); return; }
  const tpd = datos?.ticks_por_dia || 1200;
  const persona = (x) => `<button type="button" data-ir="${esc(x)}">${esc(datos.nodos.find((n) => n.id === x)?.nombre || x)}</button>`;
  const mutados = new Set(f.mutaciones.map((m) => m[0]));
  const genes = estado.genes || [];
  $("#arbol-ficha").innerHTML = `
    <div class="neurona-cabecera"><i style="background:${colorTono(f.tono, estado.especies[f.especie]?.dieta === "carnívora")}"></i><h3>${esc(f.nombre)}</h3></div>
    <div class="chips" style="margin-bottom:10px"><span class="chip ${f.viva ? "vivo" : ""}">${f.viva ? "viva" : "muerta"}</span><span class="chip">${esc(nombreEspecie(f.especie))}</span>
      <span class="chip">generación ${f.generacion}</span><span class="chip">${esc(f.sexo)}</span><span class="chip">${esc(f.origen)}</span></div>
    <div class="pares">
      <div><span>Nacimiento</span><b>día ${fmt(f.nacimiento / tpd, 1)}</b></div><div><span>Edad alcanzada</span><b>${fmt(f.edad / tpd, 2)} d</b></div>
      <div><span>Causa de muerte</span><b>${esc(f.causa || "—")}</b></div><div><span>Crías</span><b>${f.crias}</b></div>
      <div><span>Comidas</span><b>${f.comidas}</b></div><div><span>Mutaciones</span><b>${f.mutaciones.length}</b></div>
    </div>
    ${f.padres.length ? `<p class="nota" style="margin:10px 0 4px">Padres</p><div class="familia">${f.padres.map(persona).join("")}</div>` : ""}
    ${f.hijos.length ? `<p class="nota" style="margin:10px 0 4px">Descendientes directos (${f.hijos.length})</p><div class="familia">${f.hijos.map(persona).join("")}</div>` : ""}
    <div class="botones" style="margin:12px 0"><button class="boton suave" data-comparar>Comparar</button>${f.viva ? '<button class="boton suave" data-inspector>Ver en el mundo</button>' : ""}</div>
    <p class="nota" style="margin:6px 0 4px">Genes · valor propio y media de los padres${mutados.size ? " (en morado, los que mutaron al nacer)" : ""}</p>
    <ul class="genes-heredados">${genes.map((g) => {
      const h = f.heredado[g.nombre];
      if (!h) return "";
      return `<li class="${mutados.has(g.nombre) ? "muta" : ""}" title="${esc(g.descripcion)}"><span>${esc(g.descripcion.split(" (")[0])}</span><b>${fmt(h.valor, g.maximo > 50 ? 0 : 2)}</b><em>${h.media_padres === null ? "—" : fmt(h.media_padres, g.maximo > 50 ? 0 : 2)}</em></li>`;
    }).join("")}</ul>
    ${f.mutaciones.length ? `<p class="nota" style="margin:10px 0 4px">Mutaciones</p><ul class="genes-heredados">${f.mutaciones.map((m) => `<li class="muta"><span>${esc(m[0])}</span><b>${fmt(m[2], 2)}</b><em>antes ${fmt(m[1], 2)}</em></li>`).join("")}</ul>` : ""}`;
}

function anadirComparacion(id) {
  if (!id || comparadas.includes(id)) return;
  comparadas.push(id);
  if (comparadas.length > 4) comparadas.shift();
  dibujar();
  pintarComparacion();
}

async function pintarComparacion() {
  const caja = $("#comparacion");
  caja.hidden = comparadas.length < 2;
  if (comparadas.length < 2) { if (comparadas.length === 1) aviso("Elige otra criatura y pulsa «Comparar»"); return; }
  const d = await api(`/api/comparar?ids=${comparadas.join(",")}`);
  const genes = d.genes.filter((g) => g.nombre !== "tono");
  gComp?.destroy();
  gComp = grafica($("#g-comparar"), {
    type: "radar",
    data: { labels: genes.map((g) => g.descripcion.split(" (")[0]),
      datasets: d.criaturas.map((c, i) => ({ label: `${c.nombre} (gen ${c.generacion})`, borderColor: SERIE[i], backgroundColor: SERIE[i] + "22", pointRadius: 2, borderWidth: 1.6,
        data: genes.map((g) => (c.genes[g.nombre] - g.minimo) / (g.maximo - g.minimo)) })) },
    options: { scales: { r: { min: 0, max: 1, ticks: { display: false }, pointLabels: { font: { size: 9 } } } }, plugins: { legend: { position: "bottom" } } },
  });
  const tpd = datos?.ticks_por_dia || 1200;
  $("#tabla-comparar").innerHTML = `<div class="tabla-envoltura"><table class="tabla"><thead><tr><th></th>${d.criaturas.map((c, i) => `<th class="n" style="color:${SERIE[i]}">${esc(c.nombre)}</th>`).join("")}</tr></thead><tbody>
    <tr><td>Generación</td>${d.criaturas.map((c) => `<td class="n">${c.generacion}</td>`).join("")}</tr>
    <tr><td>Edad alcanzada (d)</td>${d.criaturas.map((c) => `<td class="n">${fmt(c.edad / tpd, 2)}</td>`).join("")}</tr>
    <tr><td>Comidas</td>${d.criaturas.map((c) => `<td class="n">${c.comidas}</td>`).join("")}</tr>
    <tr><td>Crías</td>${d.criaturas.map((c) => `<td class="n">${c.crias}</td>`).join("")}</tr>
    <tr><td>Causa de muerte</td>${d.criaturas.map((c) => `<td class="n">${esc(c.causa || "viva")}</td>`).join("")}</tr>
    <tr><td>Mutaciones</td>${d.criaturas.map((c) => `<td class="n">${c.mutaciones.length}</td>`).join("")}</tr>
    ${genes.map((g) => `<tr><td>${esc(g.descripcion.split(" (")[0])}</td>${d.criaturas.map((c) => `<td class="n">${fmt(c.genes[g.nombre], g.maximo > 50 ? 0 : 2)}</td>`).join("")}</tr>`).join("")}
    </tbody></table></div>`;
}
