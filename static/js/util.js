// Utilidades compartidas: API, avisos, bus de eventos, formato y colores.

export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];

export const bus = new EventTarget();
export const emitir = (nombre, detalle) => bus.dispatchEvent(new CustomEvent(nombre, { detail: detalle }));
export const escuchar = (nombre, f) => bus.addEventListener(nombre, (e) => f(e.detail));

export async function api(ruta, { metodo = "GET", datos } = {}) {
  const opciones = { method: metodo, headers: { Accept: "application/json" }, credentials: "same-origin" };
  if (datos !== undefined) {
    opciones.headers["Content-Type"] = "application/json";
    opciones.body = JSON.stringify(datos);
  }
  let r;
  try {
    r = await fetch(ruta, opciones);
  } catch (e) {
    throw new Error("No hay conexión con el servidor");
  }
  if (r.status === 401) {
    location.href = "/entrar";
    throw new Error("Inicia sesión");
  }
  let j = null;
  try { j = await r.json(); } catch (e) { /* respuesta sin JSON */ }
  if (!r.ok || !j || !j.ok) throw new Error((j && j.error) || `Error ${r.status}`);
  return j.datos;
}

export const post = (ruta, datos = {}) => api(ruta, { metodo: "POST", datos });

export function aviso(texto, tipo = "ok") {
  const caja = $("#avisos");
  const el = document.createElement("div");
  el.className = `aviso ${tipo}`;
  el.innerHTML = `${icono(tipo === "error" ? "cruz" : "gota")}<span></span>`;
  el.querySelector("span").textContent = texto;
  caja.append(el);
  setTimeout(() => { el.classList.add("sale"); setTimeout(() => el.remove(), 350); }, tipo === "error" ? 5200 : 3200);
}

/** Ejecuta una acción mostrando el error si falla; devuelve el resultado o null. */
export async function intentar(promesa, exito) {
  try {
    const r = await promesa;
    if (exito) aviso(typeof exito === "function" ? exito(r) : exito);
    return r;
  } catch (e) {
    aviso(e.message, "error");
    return null;
  }
}

export const icono = (n) => `<svg aria-hidden="true"><use href="#i-${n}"/></svg>`;

const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ESCAPES[c]);

const nf = {};
export function fmt(n, dec = 0) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  nf[dec] ??= new Intl.NumberFormat("es-ES", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  return nf[dec].format(n);
}
export const pct = (v) => `${fmt(100 * (v ?? 0))} %`;

export function css(variable, el = document.documentElement) {
  return getComputedStyle(el).getPropertyValue(variable).trim();
}

export const temaOscuro = () => document.documentElement.dataset.tema === "oscuro";

/** Color pastel de una criatura a partir de su gen de tono (evoluciona con él). */
export function colorTono(tono, carnivora = false) {
  const l = carnivora ? (temaOscuro() ? 62 : 52) : 76;
  const s = carnivora ? 28 : 62;
  return `hsl(${Math.round(tono)} ${s}% ${l}%)`;
}

export function hexATono(hex) {
  const r = parseInt(hex.slice(1, 3), 16) / 255, g = parseInt(hex.slice(3, 5), 16) / 255, b = parseInt(hex.slice(5, 7), 16) / 255;
  const max = Math.max(r, g, b), min = Math.min(r, g, b);
  if (max === min) return 0;
  const d = max - min;
  let h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return h * 60;
}

export const NEURONAS = {
  sens: { nombre: "Sensoriales", var: "--n-sens" },
  nec: { nombre: "Necesidades", var: "--n-nec" },
  integ_exc: { nombre: "Excitadoras", var: "--n-exc" },
  integ_inh: { nombre: "Inhibidoras", var: "--n-inh" },
  mem_exc: { nombre: "Memoria", var: "--n-mem" },
  mem_inh: { nombre: "Inhibidoras", var: "--n-inh" },
  da: { nombre: "Dopamina", var: "--n-da" },
  motor: { nombre: "Motoras", var: "--n-motora" },
  motor_inh: { nombre: "Inhibidoras", var: "--n-inh" },
};

export const NOMBRE_ACCION = {
  "avanzar": "avanzar", "girar·izq": "girar a la izquierda", "girar·der": "girar a la derecha", comer: "comer",
  beber: "beber", descansar: "descansar", aparearse: "aparearse", interactuar: "interactuar",
};

export const ESTACIONES = ["primavera", "verano", "otoño", "invierno"];

/** Configuración común de Chart.js con los colores del tema. */
export function estiloGraficas() {
  if (!window.Chart) return;
  const C = window.Chart;
  C.defaults.font.family = "Poppins, system-ui, sans-serif";
  C.defaults.font.size = 11;
  C.defaults.color = css("--tinta-3");
  C.defaults.borderColor = css("--linea-fina");
  C.defaults.animation = false;
  C.defaults.maintainAspectRatio = false;
  C.defaults.plugins.legend.labels.boxWidth = 10;
  C.defaults.plugins.legend.labels.boxHeight = 10;
  C.defaults.plugins.legend.labels.usePointStyle = true;
  C.defaults.plugins.tooltip.backgroundColor = temaOscuro() ? "rgba(40,30,60,.95)" : "rgba(255,255,255,.96)";
  C.defaults.plugins.tooltip.titleColor = css("--tinta");
  C.defaults.plugins.tooltip.bodyColor = css("--tinta-2");
  C.defaults.plugins.tooltip.borderColor = css("--linea");
  C.defaults.plugins.tooltip.borderWidth = 1;
  C.defaults.plugins.tooltip.padding = 10;
  C.defaults.plugins.tooltip.cornerRadius = 12;
  C.defaults.elements.line.tension = 0.35;
  C.defaults.elements.line.borderWidth = 2;
  C.defaults.elements.point.radius = 0;
  C.defaults.elements.point.hoverRadius = 4;
}

/** Paleta de series (validada para leerse en claro y oscuro). */
export const SERIE = ["#8f74e0", "#3fb59a", "#ef8a5b", "#5b9be0", "#e0679f", "#d4a72c", "#7a8699"];

/** Crea una gráfica. Con `vacio`, mientras no haya al menos dos puntos reales se oculta y deja
 *  ese texto en su lugar (en vez de unos ejes 0–1 sin nada). */
export function grafica(canvas, config, { vacio } = {}) {
  if (vacio) {
    const caja = canvas.parentElement;
    caja.dataset.vacio = vacio === true ? "Aún no hay datos: vuelve en unos minutos" : vacio;
    config.plugins = [...(config.plugins || []), { id: "sinDatos", afterUpdate: (ch) => caja.classList.toggle("sin-datos", sinDatos(ch)) }];
  }
  const g = new window.Chart(canvas, config);
  graficas.add(g);
  return g;
}
export const graficas = new Set();

function sinDatos(ch) {
  const ds = ch.data.datasets || [];
  if (ch.config.type === "doughnut" || ch.config.type === "pie") return !ds.some((d) => d.data.some((v) => v > 0));
  return !ds.some((d) => d.data.reduce((n, p) => n + (p && p.y !== null && p.y !== undefined ? 1 : 0), 0) >= 2);
}

// ── Eje de tiempo del mundo ───────────────────────────────────────────────────────────────
// Elige un paso redondo (1 h, 2 h, 3 h, 6 h, 12 h, 1 día, 2 días…) según lo que se vea: el
// primer día se lee en horas y después en días, sin etiquetas repetidas.
const PASOS_HORAS = [1, 2, 3, 6, 12, 24, 48, 72, 120, 240, 480, 960, 2400];

export function ejeTiempo(tpd = () => 1200, maxEtiquetas = 6) {
  let paso = 1;
  return {
    type: "linear", bounds: "data", grid: { display: false },
    ticks: {
      autoSkip: false, maxRotation: 0,
      callback(v) {
        const t = tpd(), dia = Math.floor(v / t + 1e-9), resto = v - dia * t;
        if (paso >= t || Math.abs(resto) < 1e-6) return `día ${dia}`;
        const h = (resto / t) * 24;
        return `${String(Math.floor(h + 1e-9)).padStart(2, "0")}:${String(Math.round((h % 1) * 60) % 60).padStart(2, "0")}`;
      },
    },
    afterBuildTicks(escala) {
      const t = tpd(), rango = escala.max - escala.min;
      if (!(rango > 0)) return;
      const hora = t / 24;
      paso = (PASOS_HORAS.find((h) => rango / (h * hora) <= maxEtiquetas) ?? Math.ceil(rango / (maxEtiquetas * t)) * 24) * hora;
      const marcas = [];
      for (let v = Math.ceil(escala.min / paso - 1e-9) * paso; v <= escala.max + 1e-9; v += paso) marcas.push({ value: v });
      escala.ticks = marcas;
    },
  };
}

/** Título de la ayuda emergente de una gráfica con eje de tiempo. */
export const tituloTiempo = (tpd = () => 1200) => (it) => (it[0] ? tiempoMundo(it[0].parsed.x, tpd()) : "");

export function recortar(lista, n) {
  if (lista.length > n) lista.splice(0, lista.length - n);
  return lista;
}

export function tiempoMundo(tick, tpd = 1200) {
  const dia = Math.floor(tick / tpd);
  const hora = ((tick % tpd) / tpd) * 24;
  return `día ${dia}, ${String(Math.floor(hora)).padStart(2, "0")}:${String(Math.floor((hora % 1) * 60)).padStart(2, "0")}`;
}
