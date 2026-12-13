// Editor de especies con vista previa 3D (misma criatura que se verá en el mundo).
import * as THREE from "three";
import { estado } from "../estado.js";
import { $, $$, api, post, escuchar, emitir, esc, fmt, intentar, hexATono } from "../util.js";
import { crearCriatura, animarCriatura, liberar } from "../criaturas3d.js";

const COLORES = ["#b9a6f0", "#9fd8c4", "#f3c6d8", "#ffd3a8", "#a9cdf2", "#f6e3a1", "#d6b3f0", "#c4e6a7"];
const FORMA = [
  ["orejas", "Orejas"], ["cola", "Cola"], ["antenas", "Antenas"], ["manchas", "Manchas"],
];
const CATEGORIAS = {
  cuerpo: ["Cuerpo", "tamaño, velocidad y metabolismo"],
  sentidos: ["Sentidos", "capacidad sensorial"],
  ciclo: ["Ciclo de vida", "esperanza de vida y reproducción"],
  cerebro: ["Cerebro", "número de neuronas, arquitectura inicial y capacidad de aprendizaje"],
};

let r, escena, camara, criatura, reloj, visible = false, forma = { cuerpo: "gota", orejas: 0.5, cola: 0.5, antenas: 0, patas: 4, manchas: 0.3 };
let color = COLORES[0], esperaPreview;

export function iniciar() {
  const f = $("#editor-especie");
  $("#paleta").innerHTML = COLORES.map((c, i) => `<button type="button" role="radio" aria-checked="${i === 0}" aria-label="Color ${c}" style="--c:${c}" data-color="${c}"></button>`).join("") +
    `<input type="color" value="${COLORES[0]}" aria-label="Otro color" id="color-libre">`;
  $("#paleta").addEventListener("click", (e) => { const b = e.target.closest("[data-color]"); if (b) elegirColor(b.dataset.color); });
  $("#color-libre").addEventListener("input", (e) => elegirColor(e.target.value));
  $$("#cuerpos button").forEach((b) => b.addEventListener("click", () => {
    forma.cuerpo = b.dataset.cuerpo;
    $$("#cuerpos button").forEach((x) => x.classList.toggle("activa", x === b));
    reconstruir();
  }));
  $("#forma-deslizadores").innerHTML = FORMA.map(([k, n]) => `<label class="deslizador"><span>${n} <output>${fmt(forma[k], 2)}</output></span><input type="range" min="0" max="1" step="0.05" value="${forma[k]}" data-forma="${k}"></label>`).join("") +
    `<label class="deslizador"><span>Patas <output>${forma.patas}</output></span><input type="range" min="2" max="6" step="2" value="${forma.patas}" data-forma="patas"></label>`;
  $("#forma-deslizadores").addEventListener("input", (e) => {
    const k = e.target.dataset.forma;
    if (!k) return;
    forma[k] = Number(e.target.value);
    e.target.previousElementSibling.querySelector("output").textContent = k === "patas" ? forma[k] : fmt(forma[k], 2);
    reconstruir();
  });
  pintarGenes();
  f.addEventListener("input", (e) => {
    if (e.target.dataset.gen) {
      e.target.previousElementSibling.querySelector("output").textContent = formatoGen(e.target.dataset.gen, Number(e.target.value));
      if (["tamano"].includes(e.target.dataset.gen)) reconstruir();
      clearTimeout(esperaPreview);
      esperaPreview = setTimeout(contarNeuronas, 250);
    }
    if (e.target.name === "dispersion") $("#o-disp").textContent = fmt(Number(e.target.value), 2);
    if (e.target.name === "dieta") reconstruir();
    if (e.target.name === "reflejos") contarNeuronas();
  });
  f.addEventListener("submit", crear);
  $("#lista-especies").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-poblar]");
    if (!b) return;
    await intentar(post("/api/lab/anadir_criatura", { especie: b.dataset.poblar, cantidad: 2 }), "2 ejemplares añadidos");
  });
  iniciarPreview();
  escuchar("reinicio", listar);
}

export function mostrar() {
  visible = true;
  listar();
  redimensionar();
  reloj.getDelta();
  requestAnimationFrame(bucle);
  contarNeuronas();
}
export function ocultar() { visible = false; }

function genes() { return estado.genes || []; }

function formatoGen(nombre, v) {
  const g = genes().find((x) => x.nombre === nombre);
  if (!g) return fmt(v, 2);
  if (g.entero) return fmt(v);
  return fmt(v, g.maximo >= 100 ? 0 : g.maximo >= 10 ? 1 : g.maximo < 0.1 ? 3 : 2);
}

function pintarGenes() {
  const porCat = {};
  for (const g of genes()) if (g.nombre !== "tono") (porCat[g.categoria] ||= []).push(g);
  $("#genes-editor").innerHTML = Object.entries(CATEGORIAS).map(([cat, [titulo, ayuda]]) => `<fieldset class="grupo">
    <legend>${titulo}</legend><p class="ayuda" style="margin:-6px 0 10px">${ayuda}</p><div class="genes-grupo">
    ${(porCat[cat] || []).map((g) => {
      const paso = g.entero ? 1 : (g.maximo - g.minimo) / 100;
      return `<label class="deslizador" title="${esc(g.descripcion)}"><span>${esc(g.descripcion)} <output>${formatoGen(g.nombre, g.defecto)}</output></span>
        <input type="range" data-gen="${g.nombre}" min="${g.minimo}" max="${g.maximo}" step="${paso}" value="${g.defecto}"></label>`;
    }).join("")}</div></fieldset>`).join("");
}

function elegirColor(c) {
  color = c;
  $$("#paleta [data-color]").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.color === c)));
  reconstruir();
}

function valoresGenes() {
  const v = {};
  $$("[data-gen]").forEach((el) => { v[el.dataset.gen] = Number(el.value); });
  v.tono = Math.round(hexATono(color));
  return v;
}

async function contarNeuronas() {
  const f = $("#editor-especie");
  try {
    const d = await post("/api/especies/previsualizar", { genes: valoresGenes(), reflejos: f.elements.reflejos.checked });
    const g = valoresGenes();
    $("#preview-datos").innerHTML = `<div><b>${d.neuronas}</b><span>neuronas</span></div><div><b>${fmt(d.sinapsis)}</b><span>sinapsis</span></div>
      <div><b>${fmt(g.esperanza_vida, 1)}</b><span>días de vida</span></div>
      <div><b>${d.poblaciones.integ_exc + d.poblaciones.integ_inh}</b><span>integración</span></div><div><b>${d.poblaciones.mem_exc + d.poblaciones.mem_inh}</b><span>memoria</span></div>
      <div><b>${fmt(g.tasa_aprendizaje, 3)}</b><span>η dopamina</span></div>`;
  } catch (e) { /* se reintenta al tocar otro gen */ }
}

// ── Vista previa 3D ────────────────────────────────────────────────────────────────────
function iniciarPreview() {
  const caja = $("#preview-especie");
  r = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  r.setPixelRatio(Math.min(2, devicePixelRatio));
  r.outputColorSpace = THREE.SRGBColorSpace;
  caja.append(r.domElement);
  escena = new THREE.Scene();
  camara = new THREE.PerspectiveCamera(32, 1, 0.1, 50);
  camara.position.set(2.7, 1.9, 3.9);
  camara.lookAt(0, 0.72, 0);
  escena.add(new THREE.HemisphereLight("#ffffff", "#c9b8f0", 1.6));
  const sol = new THREE.DirectionalLight("#fff5e6", 1.6);
  sol.position.set(3, 5, 4);
  escena.add(sol);
  const suelo = new THREE.Mesh(new THREE.CircleGeometry(1.3, 48), new THREE.MeshBasicMaterial({ color: "#ffffff", transparent: true, opacity: 0.45 }));
  suelo.rotation.x = -Math.PI / 2;
  escena.add(suelo);
  reloj = new THREE.Clock();
  new ResizeObserver(redimensionar).observe(caja);
  reconstruir();
  let arrastre = null;
  r.domElement.addEventListener("pointerdown", (e) => { arrastre = e.clientX; r.domElement.setPointerCapture(e.pointerId); });
  r.domElement.addEventListener("pointermove", (e) => { if (arrastre !== null && criatura) { criatura.rotation.y += (e.clientX - arrastre) * 0.01; arrastre = e.clientX; } });
  r.domElement.addEventListener("pointerup", () => { arrastre = null; });
}

function reconstruir() {
  if (!escena) return;
  const rot = criatura ? criatura.rotation.y : -0.6;
  if (criatura) { escena.remove(criatura); liberar(criatura); }
  const f = $("#editor-especie");
  criatura = crearCriatura(forma, hexATono(color), f.elements.dieta.value === "carnívora");
  const tam = Number($('[data-gen="tamano"]')?.value || 1);
  criatura.scale.setScalar(0.75 + tam * 0.35);
  criatura.rotation.y = rot;
  escena.add(criatura);
}

function bucle() {
  if (!visible) return;
  requestAnimationFrame(bucle);
  const dt = reloj.getDelta();
  const t = reloj.elapsedTime;
  if (criatura) {
    criatura.rotation.y += dt * 0.35;
    const fase = Math.floor(t / 3.2) % 4;
    animarCriatura(criatura, t, ["explorar", "comer", "descansar", "explorar"][fase], fase % 3 === 0 ? 2.5 : 0);
  }
  r.render(escena, camara);
}

function redimensionar() {
  const caja = $("#preview-especie");
  if (!r || !caja.clientWidth) return;
  r.setSize(caja.clientWidth, caja.clientHeight, false);
  camara.aspect = caja.clientWidth / caja.clientHeight;
  camara.updateProjectionMatrix();
}

// ── Crear y listar ─────────────────────────────────────────────────────────────────────
async function crear(e) {
  e.preventDefault();
  const f = e.target.elements;
  const datos = {
    nombre: f.nombre.value.trim(), descripcion: f.descripcion.value.trim(), dieta: f.dieta.value, color,
    forma, genes: valoresGenes(), reflejos: f.reflejos.checked, dispersion: Number(f.dispersion.value), poblar: Number(f.poblar.value),
  };
  const r_ = await intentar(post("/api/especies", datos), (x) => `Especie «${x.nombre}» creada`);
  if (r_) {
    emitir("especies");
    estado.especies[r_.identificador] = r_;
    listar();
    f.nombre.value = "";
  }
}

async function listar() {
  const d = await api("/api/especies");
  estado.especies = Object.fromEntries(d.especies.map((e) => [e.identificador, e]));
  $("#lista-especies").innerHTML = d.especies.map((e) => `<li><i style="--c:${esc(e.color)}"></i>
    <div><b>${esc(e.nombre)}</b> <span class="chip">${esc(e.dieta)}</span>${e.creada_por_usuario ? ' <span class="chip">tuya</span>' : ""}<small>${esc(e.descripcion || "")}</small><small>${e.vivas} vivas</small></div>
    <button class="boton suave" data-poblar="${esc(e.identificador)}" title="Añadir dos ejemplares">+2</button></li>`).join("");
}
