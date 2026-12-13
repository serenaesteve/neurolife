// Arranque de la interfaz: rutas, tiempo real, barra superior, tema y menú.
import { estado, anadirSeries, seleccionar } from "./estado.js";
import { $, $$, api, post, aviso, emitir, escuchar, fmt, estiloGraficas, graficas, ESTACIONES, intentar } from "./util.js";
import * as inspector from "./inspector.js";

const VISTAS = {
  panel: () => import("./vistas/panel.js"),
  mundo: () => import("./vistas/mundo.js"),
  cerebro: () => import("./vistas/cerebro.js"),
  laboratorio: () => import("./vistas/laboratorio.js"),
  especies: () => import("./vistas/especies.js"),
  genealogia: () => import("./vistas/genealogia.js"),
};
// Rutas antiguas que ahora viven dentro de otra vista
const ALIAS = { estadisticas: "panel" };
const cargadas = {};
let actual = null;

// ── Rutas ──────────────────────────────────────────────────────────────────────────────
async function irA(pedido) {
  let nombre = ALIAS[pedido] || pedido;
  if (!VISTAS[nombre]) nombre = "mundo";
  if (actual === nombre) { if (pedido !== nombre) cargadas[nombre]?.ir?.(pedido); return; }
  const anterior = actual;
  actual = nombre;
  document.body.dataset.vista = nombre;
  document.body.classList.remove("menu-abierto");
  $$(".vista").forEach((v) => v.classList.toggle("activa", v.id === `v-${nombre}`));
  $$(".tubo-lista a").forEach((a) => a.classList.toggle("activa", a.dataset.vista === nombre));
  moverGota();
  const sec = $(`#v-${nombre}`);
  $("#titulo-vista").textContent = sec.dataset.titulo;
  $("#subtitulo-vista").textContent = sec.dataset.sub;
  if (anterior && cargadas[anterior]?.ocultar) cargadas[anterior].ocultar();
  try {
    if (!cargadas[nombre]) {
      const m = await VISTAS[nombre]();
      cargadas[nombre] = m;
      await m.iniciar?.();
    }
    if (actual === nombre) {
      cargadas[nombre].mostrar?.();
      if (pedido !== nombre) cargadas[nombre].ir?.(pedido);
    }
  } catch (e) {
    console.error(e);
    aviso(`No se pudo abrir ${sec.dataset.titulo}: ${e.message}`, "error");
  }
}

function moverGota() {
  const a = $(".tubo-lista a.activa");
  const gota = $(".tubo-gota");
  if (!a || !gota) return;
  gota.style.height = `${a.offsetHeight}px`;
  gota.style.transform = `translateY(${a.offsetTop}px)`;
}

window.addEventListener("hashchange", () => irA(location.hash.slice(1)));
window.addEventListener("resize", moverGota);
escuchar("ir", (v) => { location.hash = v; });

// ── Tema ───────────────────────────────────────────────────────────────────────────────
function aplicarTema(t) {
  document.documentElement.dataset.tema = t;
  try { localStorage.setItem("neurolife.tema", t); } catch (e) { /* sin almacenamiento */ }
  estiloGraficas();
  graficas.forEach((g) => { try { g.update("none"); } catch (e) { /* destruida */ } });
  emitir("tema", t);
}
$("#tema").addEventListener("click", () => {
  const oscuro = document.documentElement.dataset.tema === "oscuro";
  aplicarTema(oscuro ? "claro" : "oscuro");
  post("/api/preferencias", { tema: oscuro ? "claro" : "oscuro" }).catch(() => {});
});
if (!document.documentElement.dataset.tema) {
  document.documentElement.dataset.tema = matchMedia("(prefers-color-scheme: dark)").matches ? "oscuro" : "claro";
}

// ── Barra superior ─────────────────────────────────────────────────────────────────────
let ultimoErrorBd = null;
function pintarResumen(r) {
  estado.resumen = r;
  const c = r.clima || {};
  $("#pausa").classList.toggle("pausado", !!r.pausado);
  $("#pausa").setAttribute("aria-label", r.pausado ? "Reanudar" : "Pausar");
  $("#un-paso").disabled = !r.pausado;
  $$(".velocidades button").forEach((b) => b.setAttribute("aria-checked", String(Number(b.dataset.v) === r.velocidad)));
  $("#tps").textContent = fmt(r.ticks_por_segundo, r.ticks_por_segundo < 10 ? 1 : 0);
  if (c.hora !== undefined) {
    $("#reloj-aguja").style.transform = `rotate(${c.hora * 360 + 180}deg)`;
    $("#reloj").classList.toggle("noche", (c.luz ?? 1) < 0.35);
    $("#reloj-dia").textContent = `Día ${c.dia}`;
    $("#reloj-estacion").textContent = `${ESTACIONES[c.estacion] ?? c.estacion} · ${String(Math.floor(c.hora * 24)).padStart(2, "0")}:${String(Math.floor((c.hora * 24 % 1) * 60)).padStart(2, "0")}`;
    $("#clima-temp").textContent = `${fmt(c.temperatura, 1)} °C`;
    $("#clima").classList.toggle("lluvia", !!c.lluvia);
    $("#clima").classList.toggle("sequia", !!c.sequia);
    $("#clima").title = c.sequia ? "Sequía" : c.lluvia ? "Llueve" : "Tiempo estable";
  }
  // El estado de la base se detalla en Panel › todas las gráficas; aquí solo se avisa si falla
  const errorBd = r.bd?.error || null;
  if (errorBd && errorBd !== ultimoErrorBd) aviso(`Base de datos: ${errorBd}`, "error");
  ultimoErrorBd = errorBd;
  emitir("resumen", r);
}

$("#pausa").addEventListener("click", () =>
  intentar(post("/api/control", { pausado: !estado.resumen?.pausado })).then((r) => r && pintarResumen(r)));
$("#un-paso").addEventListener("click", () => intentar(post("/api/control", { paso: 1 })).then((r) => r && pintarResumen(r)));
document.addEventListener("click", (e) => {
  const b = e.target.closest(".velocidades button");
  if (b) intentar(post("/api/control", { velocidad: Number(b.dataset.v) })).then((r) => r && pintarResumen(r));
});
$("#menu-movil").addEventListener("click", () => document.body.classList.toggle("menu-abierto"));
$("#salir")?.addEventListener("click", async () => { await post("/api/salir").catch(() => {}); location.href = "/entrar"; });
document.addEventListener("keydown", (e) => {
  if (e.target.closest("input, select, textarea")) return;
  if (e.code === "Space" && actual !== "genealogia") { e.preventDefault(); $("#pausa").click(); }
  if (e.key === "Escape") { inspector.cerrar(); document.body.classList.remove("menu-abierto"); }
});

// ── Tiempo real ────────────────────────────────────────────────────────────────────────
function conectar() {
  const s = window.io({ transports: ["websocket", "polling"] });
  estado.socket = s;
  s.on("connect", () => { if (estado.seleccionada) s.emit("observar", { id: estado.seleccionada }); });
  s.on("disconnect", () => aviso("Se ha perdido la conexión; reintentando…", "error"));
  s.on("resumen", pintarResumen);
  s.on("mundo", (m) => {
    estado.mundo = m;
    if (m.recursos) estado.recursos = m.recursos;
    emitir("mundo", m);
  });
  s.on("series", anadirSeries);
  s.on("eventos", (lista) => {
    estado.eventos.push(...lista);
    if (estado.eventos.length > 300) estado.eventos.splice(0, estado.eventos.length - 300);
    emitir("eventos", lista);
  });
  s.on("cerebro", (p) => emitir("cerebro", p));
  s.on("cerebro_fin", (p) => { emitir("cerebro_fin", p); if (p.id === estado.seleccionada) aviso("La criatura observada ha muerto"); });
  s.on("aviso", (a) => aviso(a.texto, "error"));
  s.on("experimento", (p) => emitir("experimento", p));
  s.on("reinicio", async (r) => {
    aviso(`Ecosistema: ${r.nombre}`);
    seleccionar(null);
    inspector.cerrar();
    await cargarBase();
    emitir("reinicio", r);
  });
}

async function cargarBase() {
  const [resumen, series, especies, eventos] = await Promise.all([
    api("/api/estado"), api("/api/series"), api("/api/especies"), api("/api/eventos"),
  ]);
  estado.series = [];
  estado.especies = Object.fromEntries(especies.especies.map((e) => [e.identificador, e]));
  estado.genes = especies.genes;
  estado.canales = especies.canales;
  estado.acciones = especies.acciones;
  estado.eventos = eventos;
  pintarResumen(resumen);
  anadirSeries(series);
}
escuchar("especies", async () => {
  const especies = await api("/api/especies");
  estado.especies = Object.fromEntries(especies.especies.map((e) => [e.identificador, e]));
});

async function arrancar() {
  estiloGraficas();
  inspector.iniciar();
  try {
    await cargarBase();
  } catch (e) {
    aviso(`No se pudo cargar el estado: ${e.message}`, "error");
  }
  conectar();
  irA(location.hash.slice(1) || "mundo");
  requestAnimationFrame(moverGota);
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", arrancar);
else arrancar();
