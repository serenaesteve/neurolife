// Todas las gráficas (plegadas bajo el Panel): las series medidas en el motor, la tabla de
// generaciones de la base de datos y el estado del almacenamiento.
import { estado, nombreEspecie } from "../estado.js";
import { $, api, escuchar, esc, fmt, grafica, SERIE, colorTono, hexATono, ejeTiempo, tituloTiempo } from "../util.js";

const SUAVIZADO = 6;
const GRAFICAS = [
  { id: "poblacion", titulo: "Evolución de la población", nota: "total y por especie", ancha: true },
  { id: "natalidad", titulo: "Natalidad y mortalidad", nota: "por día del mundo (media móvil)" },
  { id: "vida", titulo: "Esperanza de vida", nota: "edad media de las últimas 60 muertes" },
  { id: "consumo", titulo: "Consumo de recursos", nota: "unidades comidas por muestra y disponibles" },
  { id: "actividad", titulo: "Actividad neuronal", nota: "frecuencia de impulsos (Hz)" },
  { id: "sinapsis", titulo: "Lo que han aprendido", nota: "cuánto cambian sus sinapsis y dopamina media", t: "Σ|Δw|: suma del cambio absoluto de los pesos sinápticos en cada muestra" },
  { id: "diversidad", titulo: "Variedad genética", nota: "cuánto se diferencian sus genes", t: "Dispersión media de los genes de las criaturas vivas" },
  { id: "mutaciones", titulo: "Mutaciones", nota: "nuevas por muestra y acumuladas" },
  { id: "supervivencia", titulo: "Capacidad de supervivencia", nota: "estado medio de las vivas" },
  { id: "causas", titulo: "Causas de muerte", nota: "desde el inicio", vacio: "Aún no ha muerto ninguna criatura" },
  { id: "aprendizaje", titulo: "¿Comen mejor con la edad?", nota: "comidas por cada 1000 pasos, jóvenes frente a experimentadas", ancha: true },
  { id: "generacion", titulo: "Generaciones", nota: "máxima y media de las vivas" },
];

let g = {}, visible = false, temporizador;

export function iniciar() {
  $("#stats-rejilla").innerHTML = GRAFICAS.map((x) => `<article class="tarjeta ${x.ancha ? "ancha" : ""}">
    <header><h2>${x.titulo}</h2><span class="nota"${x.t ? ` title="${x.t}"` : ""}>${x.nota}</span></header>
    <div class="lienzo"><canvas id="s-${x.id}"></canvas></div>
    ${x.id === "aprendizaje" ? `<p class="ayuda">«Jóvenes» son criaturas con menos de 600 pasos de vida; «experimentadas», las que pasan de esa edad. Si el aprendizaje ayuda a buscar comida, la línea de las experimentadas debería quedar por encima. Esta comparación mezcla aprendizaje, maduración del cuerpo y supervivencia selectiva; la prueba limpia es el experimento «con frente a sin aprendizaje» del laboratorio.</p>` : ""}
  </article>`).join("");
  escuchar("series", () => { if (visible) pintar(); });
  escuchar("reinicio", () => { if (visible) pintar(); });
  escuchar("tema", () => { Object.values(g).forEach((x) => x.destroy()); g = {}; if (visible) pintar(); });
}

export function mostrar() {
  visible = true;
  pintar();
  tablas();
  temporizador = setInterval(tablas, 10000);
}
export function ocultar() { visible = false; clearInterval(temporizador); }

const xy = (campo, s) => s.map((p) => ({ x: p.tick, y: typeof campo === "function" ? campo(p) : p[campo] ?? null }));

function media(puntos, n = SUAVIZADO) {
  return puntos.map((p, i) => {
    const v = puntos.slice(Math.max(0, i - n + 1), i + 1).map((q) => q.y).filter((y) => y !== null);
    return { x: p.x, y: v.length ? v.reduce((a, b) => a + b, 0) / v.length : null };
  });
}

const tpd = () => estado.ticksPorDia;
const VACIO = Object.fromEntries(GRAFICAS.map((x) => [x.id, x.vacio || true]));

function linea(id, datasets, escalas = {}) {
  if (g[id]) {
    g[id].data.datasets.forEach((d, i) => { if (datasets[i]) d.data = datasets[i].data; });
    for (let i = g[id].data.datasets.length; i < datasets.length; i++) g[id].data.datasets.push(datasets[i]);
    g[id].update("none");
    return;
  }
  g[id] = grafica($(`#s-${id}`), {
    type: "line", data: { datasets },
    options: { parsing: false, interaction: { mode: "index", intersect: false }, scales: { x: ejeTiempo(tpd, 7), ...escalas },
      plugins: { tooltip: { callbacks: { title: tituloTiempo(tpd) } } } },
  }, { vacio: VACIO[id] });
}

function pintar() {
  const s = estado.series;
  if (!s.length) return;
  const porDia = estado.ticksPorDia / (s.length > 1 ? s[1].tick - s[0].tick : 50);
  const especies = [...new Set(s.flatMap((p) => Object.keys(p.por_especie || {})))];
  linea("poblacion", [
    { label: "Total", data: xy("poblacion", s), borderColor: SERIE[0], borderWidth: 2.4 },
    ...especies.map((e, i) => {
      const esp = estado.especies[e];
      const c = esp ? colorTono(esp.genes_base?.tono ?? hexATono(esp.color), esp.dieta === "carnívora") : SERIE[(i + 1) % SERIE.length];
      return { label: nombreEspecie(e), data: xy((p) => p.por_especie?.[e] ?? 0, s), borderColor: c, borderWidth: 1.6 };
    }),
  ], { y: { beginAtZero: true, title: { display: true, text: "criaturas" } } });
  linea("natalidad", [
    { label: "Nacimientos/día", data: media(xy((p) => p.nacimientos * porDia, s)), borderColor: SERIE[1] },
    { label: "Muertes/día", data: media(xy((p) => p.muertes * porDia, s)), borderColor: SERIE[4] },
  ], { y: { beginAtZero: true } });
  linea("vida", [{ label: "Días", data: xy("esperanza_vida", s), borderColor: SERIE[2], backgroundColor: "rgba(239,138,91,.12)", fill: true }],
    { y: { beginAtZero: true, title: { display: true, text: "días" } } });
  linea("consumo", [
    { label: "Consumidas", data: media(xy("consumo", s), 3), borderColor: SERIE[2], yAxisID: "y" },
    { label: "Disponibles", data: xy("recursos", s), borderColor: SERIE[1], yAxisID: "y2" },
  ], { y: { beginAtZero: true, title: { display: true, text: "por muestra" } }, y2: { position: "right", beginAtZero: true, grid: { display: false } } });
  linea("actividad", [
    { label: "Media del tejido", data: xy("actividad_neuronal", s), borderColor: SERIE[0] },
    { label: "Motoras", data: xy("frecuencia_motora", s), borderColor: SERIE[2] },
  ], { y: { beginAtZero: true, title: { display: true, text: "Hz" } } });
  linea("sinapsis", [
    { label: "Cambio sináptico", data: xy("cambio_sinaptico", s), borderColor: SERIE[0], backgroundColor: "rgba(143,116,224,.14)", fill: true, yAxisID: "y" },
    { label: "Dopamina", data: xy("dopamina", s), borderColor: SERIE[5], borderDash: [4, 3], yAxisID: "y2" },
  ], { y: { beginAtZero: true }, y2: { position: "right", grid: { display: false } } });
  linea("diversidad", [{ label: "Variedad genética", data: xy("diversidad", s), borderColor: SERIE[3] }], { y: { beginAtZero: true } });
  let acumulado = 0;
  linea("mutaciones", [
    { label: "Nuevas", data: xy("mutaciones", s), borderColor: SERIE[4], yAxisID: "y" },
    { label: "Acumuladas", data: s.map((p) => ({ x: p.tick, y: (acumulado += p.mutaciones || 0) })), borderColor: SERIE[0], yAxisID: "y2" },
  ], { y: { beginAtZero: true }, y2: { position: "right", beginAtZero: true, grid: { display: false } } });
  linea("supervivencia", [
    { label: "Salud", data: xy("salud_media", s), borderColor: SERIE[1] },
    { label: "Hambre", data: xy("hambre_media", s), borderColor: SERIE[2] },
    { label: "Sed", data: xy("sed_media", s), borderColor: SERIE[3] },
  ], { y: { min: 0, max: 1 } });
  linea("aprendizaje", [
    { label: "Jóvenes (< 600 pasos)", data: media(xy("forrajeo_jovenes", s)), borderColor: SERIE[2] },
    { label: "Experimentadas", data: media(xy("forrajeo_experimentadas", s)), borderColor: SERIE[0] },
  ], { y: { beginAtZero: true, title: { display: true, text: "comidas / 1000 pasos" } } });
  linea("generacion", [
    { label: "Máxima", data: xy("generacion_max", s), borderColor: SERIE[0], stepped: true, tension: 0 },
    { label: "Media", data: xy("generacion_media", s), borderColor: SERIE[1] },
  ], { y: { beginAtZero: true } });
  const causas = estado.resumen?.causas_muerte || {};
  const etiquetas = Object.keys(causas);
  if (g.causas) {
    g.causas.data.labels = etiquetas;
    g.causas.data.datasets[0].data = etiquetas.map((k) => causas[k]);
    g.causas.update("none");
  } else {
    g.causas = grafica($("#s-causas"), {
      type: "doughnut",
      data: { labels: etiquetas, datasets: [{ data: etiquetas.map((k) => causas[k]), backgroundColor: SERIE, borderWidth: 0 }] },
      options: { cutout: "62%", plugins: { legend: { position: "right" } } },
    }, { vacio: VACIO.causas });
  }
}

async function tablas() {
  try {
    const [gens, bd] = await Promise.all([api("/api/generaciones"), api("/api/bd")]);
    $("#tabla-generaciones").innerHTML = `<thead><tr><th>Generación</th><th class="n">Nacidas</th><th class="n">Muertas</th><th class="n">Vida media (d)</th>
      <th class="n">Velocidad</th><th class="n">Visión</th><th class="n">Metabolismo</th><th class="n">η aprendizaje</th><th class="n">Interneuronas</th></tr></thead><tbody>
      ${gens.map((x) => `<tr><td>${x.numero}</td><td class="n">${x.nacidas}</td><td class="n">${x.muertas}</td><td class="n">${fmt(x.vida_media, 2)}</td>
        <td class="n">${fmt(x.genes_medios?.velocidad, 2)}</td><td class="n">${fmt(x.genes_medios?.rango_vision, 1)}</td><td class="n">${fmt(x.genes_medios?.metabolismo, 2)}</td>
        <td class="n">${fmt(x.genes_medios?.tasa_aprendizaje, 4)}</td><td class="n">${fmt(x.genes_medios?.neuronas_integracion, 1)}</td></tr>`).join("") ||
        `<tr><td colspan="9" class="nota">Todavía no se ha volcado ninguna generación (se guarda cada 250 pasos).</td></tr>`}</tbody>`;
    $("#bd-tarjeta").innerHTML = `<header><h2><svg><use href="#i-bd"/></svg>Base de datos</h2><span class="nota">${esc(bd.descripcion)} · ${bd.volcados} volcados por lotes${bd.error ? ` · <b style="color:var(--peligro)">${esc(bd.error)}</b>` : ""}</span></header>
      <div class="pares">${Object.entries(bd.tablas).map(([t, n]) => `<div><span>${esc(t.replace("_", " "))}</span><b>${fmt(n)}</b></div>`).join("")}</div>
      <p class="ayuda">Nunca se escribe en la base por cada impulso: el motor reúne los datos y los guarda por lotes cada 250 pasos, en un hilo aparte.</p>`;
  } catch (e) { /* sin base de datos */ }
}
