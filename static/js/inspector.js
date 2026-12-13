// Inspector: cajón lateral con todo lo de la criatura elegida (datos reales cada segundo).
import { estado, seleccionar, nombreEspecie } from "./estado.js";
import { $, api, post, aviso, emitir, escuchar, esc, fmt, colorTono, css, NEURONAS, NOMBRE_ACCION, intentar } from "./util.js";

let temporizador = null;
let ficha = null;
let estructura = null;      // poblaciones del cerebro (para colorear el ráster)
let impulsos = [];          // [neurona, paso] recientes
let ultimoPaso = 0;

const GRUPOS = { cuerpo: "Cuerpo", sentidos: "Sentidos", ciclo: "Ciclo de vida", cerebro: "Cerebro", aspecto: "Aspecto" };
const ESTADISTICAS = {
  comidas: "Comidas", bebidas: "Bebidas", crias: "Crías", apareamientos: "Apareamientos", distancia: "Distancia (m)",
  danos: "Daño recibido", choques: "Choques", descanso: "Ticks de descanso", compartido: "Comida compartida",
  recibido: "Comida recibida", recompensa_total: "Recompensa total",
};

export function iniciar() {
  $("#ins-cerrar").addEventListener("click", cerrar);
  $("#ins-seguir").addEventListener("click", () => {
    estado.seguir = estado.seleccionada;
    emitir("seguir", estado.seleccionada);
    emitir("ir", "mundo");
  });
  $("#ins-cerebro").addEventListener("click", () => emitir("ir", "cerebro"));
  $("#ins-instantanea").addEventListener("click", async () => {
    const id = estado.seleccionada;
    if (!id) return;
    const r = await intentar(post(`/api/criaturas/${id}/instantanea`));
    if (r) aviso(`Cerebro guardado en la base de datos (instantánea ${r.cerebro_id})`);
  });
  $("#ins-retirar").addEventListener("click", async () => {
    const id = estado.seleccionada;
    if (!id || !confirm(`¿Retirar a ${ficha?.nombre ?? "esta criatura"} del ecosistema? Contará como una muerte.`)) return;
    if (await intentar(post(`/api/criaturas/${id}/retirar`), "Criatura retirada")) cerrar();
  });
  $("#ins-cuerpo").addEventListener("click", (e) => {
    const b = e.target.closest("[data-ir-criatura]");
    if (b) abrir(b.dataset.irCriatura);
    const t = e.target.closest("[data-aprendizaje]");
    if (t) intentar(post(`/api/criaturas/${estado.seleccionada}/aprendizaje`, { activo: t.checked }),
      t.checked ? "Aprendizaje activado para esta criatura" : "Aprendizaje desactivado para esta criatura");
  });
  escuchar("seleccion", (id) => {
    if (!id) ocultar();
    else if (document.body.dataset.vista === "cerebro") plegar();
    else abrirPanel(id);
  });
  escuchar("cerebro", recibirCerebro);
  escuchar("cerebro_fin", (p) => { if (p.id === estado.seleccionada) refrescar(); });
}

export function abrir(id) {
  const vivas = new Set((estado.mundo?.criaturas || []).map((c) => c.id));
  if (!vivas.has(id) && estado.mundo) {
    estado.verGenealogia = id;
    emitir("ver-genealogia", id);
    emitir("ir", "genealogia");
    return;
  }
  seleccionar(id);
}

/** Esconde el cajón sin cambiar la criatura elegida (la vista del cerebro lo necesita libre). */
export function plegar() {
  $("#inspector").hidden = true;
  clearInterval(temporizador);
  temporizador = null;
}

export function cerrar() {
  seleccionar(null);
}

function ocultar() {
  $("#inspector").hidden = true;
  clearInterval(temporizador);
  temporizador = null;
  ficha = null;
}

async function abrirPanel(id) {
  const caja = $("#inspector");
  caja.hidden = false;
  impulsos = [];
  estructura = null;
  $("#ins-cuerpo").innerHTML = `
    <section class="bloque" data-b="chips"></section>
    <section class="bloque" data-b="vitales"></section>
    <section class="bloque"><h3>Qué percibe y qué hace <span class="nota">ahora</span></h3><div data-b="percibe"></div></section>
    <section class="bloque"><h3>Actividad cerebral <span class="nota" data-b="hz"></span></h3>
      <canvas class="mini-raster" id="ins-raster" width="600" height="140"></canvas><div data-b="cerebro"></div></section>
    <section class="bloque" data-b="stats"></section>
    <section class="bloque" data-b="genes"></section>
    <section class="bloque" data-b="familia"></section>
    <section class="bloque" data-b="experiencias"></section>`;
  clearInterval(temporizador);
  await refrescar();
  temporizador = setInterval(refrescar, 1000);
  api(`/api/criaturas/${id}/cerebro`).then((b) => { if (estado.seleccionada === id) estructura = b; }).catch(() => {});
}

async function refrescar() {
  const id = estado.seleccionada;
  if (!id) return;
  try {
    ficha = await api(`/api/criaturas/${id}`);
  } catch (e) {
    clearInterval(temporizador);
    $("#ins-sub").textContent = "Ya no está viva";
    $('[data-b="chips"]').innerHTML = `<p class="nota">${esc(e.message)}. Su historia sigue en la genealogía.</p>`;
    return;
  }
  if (id !== estado.seleccionada) return;
  pintar(ficha);
}

function bloque(nombre, html) {
  const el = $(`[data-b="${nombre}"]`);
  if (el) el.innerHTML = html;
}

function barra(nombre, v, color, texto) {
  return `<div class="barra-vital"><span>${nombre}</span><i style="--c:${color}"><b style="width:${Math.max(0, Math.min(1, v)) * 100}%"></b></i><em>${texto ?? fmt(100 * v)}</em></div>`;
}

function pintar(f) {
  const carn = f.dieta === "carnívora";
  $("#ins-avatar").style.setProperty("--c", colorTono(f.genes.tono, carn));
  $("#ins-nombre").textContent = f.nombre;
  $("#ins-sub").textContent = `${f.especie} · ${f.sexo} · generación ${f.generacion}`;

  bloque("chips", `<div class="chips">
    <span class="chip vivo">${esc(f.etapa)}</span>
    <span class="chip accion">${esc(NOMBRE_ACCION[f.accion] || f.accion)}</span>
    <span class="chip">${fmt(f.edad_dias, 2)} de ~${fmt(f.esperanza_dias, 1)} días</span>
    <span class="chip">${esc(f.dieta)}</span>
    ${f.refugiada ? '<span class="chip">en refugio</span>' : ""}
    ${f.puede_aparearse ? '<span class="chip">fértil</span>' : ""}
  </div>`);

  bloque("vitales", `<div class="barras">
    ${barra("Salud", f.salud, "var(--ok)")}
    ${barra("Energía", f.energia, "var(--ambar)")}
    ${barra("Hambre", f.hambre, "var(--melocoton)")}
    ${barra("Sed", f.sed, "var(--cielo)")}
    ${barra("Dolor", f.dolor, "var(--peligro)")}
    ${barra("Temperatura", (f.temperatura - 30) / 14, "var(--rosa)", `${fmt(f.temperatura, 1)}°`)}
  </div>`);

  const ganadora = f.musculos.reduce((m, x, i, a) => (x.activacion > a[m].activacion ? i : m), 0);
  bloque("percibe", `
    <div class="estimulos" title="Estímulos sensoriales (0-1)">${f.estimulos.map((e) =>
      `<i style="--v:${Math.min(1, e.valor)}" title="${esc(e.canal)}: ${fmt(e.valor, 2)}"></i>`).join("")}</div>
    <p class="ayuda">Cada celda es uno de los ${f.estimulos.length} canales sensoriales; más color, más estímulo. Pasa el ratón para ver cuál es.</p>
    <div class="musculos" style="margin-top:10px">${f.musculos.map((m, i) =>
      `<div class="musculo ${i === ganadora && m.activacion > 0.05 ? "gana" : ""}"><span>${esc(NOMBRE_ACCION[m.accion] || m.accion)}</span>
        <i><b style="width:${Math.min(1, m.activacion) * 100}%"></b></i><em title="impulsos de sus neuronas motoras">${m.impulsos}</em></div>`).join("")}</div>
    <p class="ayuda">Activación de cada grupo motor (3 neuronas) e impulsos en el último paso. La acción sale del grupo más activo.</p>`);

  const c = f.cerebro;
  $('[data-b="hz"]').textContent = `${fmt(c.frecuencia_media, 1)} Hz medios`;
  bloque("cerebro", `<div class="pares" style="margin-top:10px">
      <div><span>Neuronas</span><b>${c.neuronas}</b></div><div><span>Sinapsis</span><b>${fmt(c.sinapsis)}</b></div>
      <div><span>Dopamina</span><b>${fmt(c.dopamina, 3)}</b></div><div><span>Línea base</span><b>${fmt(c.dopamina_base, 3)}</b></div>
      <div><span>Recompensa</span><b>${fmt(f.recompensa, 2)}</b></div><div><span>Cambio sináptico</span><b>${fmt(c.cambio_sinaptico, 2)}</b></div>
      ${Object.entries(c.regiones).map(([k, v]) => `<div><span>${esc(NEURONAS[k]?.nombre || k)}</span><b>${fmt(v, 1)} Hz</b></div>`).join("")}
    </div>
    <label class="interruptor" style="margin-top:10px"><input type="checkbox" data-aprendizaje ${c.aprendizaje ? "checked" : ""}><span></span>Aprendizaje en este cerebro</label>`);

  const est = f.estadisticas;
  bloque("stats", `<h3>Estadísticas</h3><div class="pares">${Object.entries(ESTADISTICAS).filter(([k]) => k in est)
    .map(([k, n]) => `<div><span>${n}</span><b>${fmt(est[k], typeof est[k] === "number" && !Number.isInteger(est[k]) ? 1 : 0)}</b></div>`).join("")}</div>`);

  const genes = estado.genes || [];
  const porGrupo = {};
  for (const g of genes) (porGrupo[g.categoria] ||= []).push(g);
  bloque("genes", `<h3>Genoma <span class="nota">${f.mutaciones.length} mutaciones</span></h3>${Object.entries(porGrupo).map(([cat, lista]) =>
    `<p class="nota" style="margin:8px 0 4px">${GRUPOS[cat] || cat}</p><div class="pares">${lista.map((g) =>
      `<div title="${esc(g.descripcion)}"><span>${esc(g.descripcion.split(" (")[0])}</span><b>${fmt(f.genes[g.nombre], g.entero ? 0 : g.maximo > 50 ? 0 : 2)}</b></div>`).join("")}</div>`).join("")}`);

  const fam = f.genealogia || {};
  const persona = (x) => `<button type="button" data-ir-criatura="${esc(x.id)}" class="${x.muerte !== null ? "muerta" : ""}">${esc(x.nombre)}</button>`;
  const fila = (t, l) => (l && l.length ? `<p class="nota" style="margin:6px 0 4px">${t}</p><div class="familia">${l.map(persona).join("")}</div>` : "");
  bloque("familia", `<h3>Familia</h3>${fila("Padres", fam.padres)}${fila("Abuelos", fam.abuelos)}${fila("Crías", fam.hijos)}${fila("Nietos", fam.nietos)}
    ${!fam.padres?.length && !fam.hijos?.length ? `<p class="nota">${f.generacion === 0 ? "Fundadora o inmigrante: sin padres registrados." : "Sin familia registrada."}${f.hijos?.length ? "" : " Aún no tiene crías."}</p>` : ""}`);

  bloque("experiencias", `<h3>Experiencias <span class="nota">las últimas ${f.experiencias.length}</span></h3>
    <ul class="experiencias">${[...f.experiencias].reverse().map((x) =>
      `<li><span>${esc(x.texto)} <small class="nota">· paso ${fmt(x.tick)}</small></span><em class="${x.recompensa > 0 ? "pos" : x.recompensa < 0 ? "neg" : ""}">${x.recompensa ? (x.recompensa > 0 ? "+" : "") + fmt(x.recompensa, 2) : ""}</em></li>`).join("")}</ul>`);
}

// ── Mini ráster con los impulsos reales que llegan por el socket ───────────────────────
function recibirCerebro(p) {
  if (p.id !== estado.seleccionada || $("#inspector").hidden) return;
  ultimoPaso = p.paso;
  impulsos.push(...p.impulsos);
  const desde = ultimoPaso - 600;
  let i = 0;
  while (i < impulsos.length && impulsos[i][1] < desde) i++;
  if (i) impulsos.splice(0, i);
  dibujarRaster();
}

function dibujarRaster() {
  const cv = $("#ins-raster");
  if (!cv) return;
  const ctx = cv.getContext("2d");
  const w = cv.width, h = cv.height;
  ctx.clearRect(0, 0, w, h);
  const n = estructura?.neuronas.length || 100;
  const colores = {};
  for (const [k, v] of Object.entries(NEURONAS)) colores[k] = css(v.var);
  for (const [neurona, paso] of impulsos) {
    const x = w - (ultimoPaso - paso);
    const pob = estructura?.neuronas[neurona]?.poblacion;
    ctx.fillStyle = colores[pob] || "#c9b8ff";
    ctx.fillRect(x, (neurona / n) * h, 2, Math.max(1.2, h / n));
  }
}
