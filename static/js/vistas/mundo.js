// Mundo 3D con Three.js: terreno, agua, vegetación, clima, criaturas y herramientas del laboratorio.
import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js";
import { estado, seleccionar, nombreEspecie } from "../estado.js";
import { $, $$, api, post, aviso, escuchar, esc, fmt, intentar, NOMBRE_ACCION, ESTACIONES } from "../util.js";
import { crearCriatura, animarCriatura, liberar, toon } from "../criaturas3d.js";

const ESCALA_CRIATURA = 3.2;          // las criaturas miden ~0,5 m: se agrandan para verlas en 120 m
const COLOR_ESTACION = [
  [new THREE.Color("#a8dca0"), new THREE.Color("#c6e7a4")],    // primavera
  [new THREE.Color("#c7dc8e"), new THREE.Color("#e0dc98")],    // verano
  [new THREE.Color("#d9c08a"), new THREE.Color("#e8b88a")],    // otoño
  [new THREE.Color("#d6dccf"), new THREE.Color("#eef0ec")],    // invierno
];
const COPA_ESTACION = ["#8fd19e", "#9ccc7c", "#efb27a", "#dfe7e4"];

let r, escena, camara, controles, reloj, contenedor, etiquetas;
let alturas = null, lado = 120, res = 2, n = 0;
let terreno, agua, sol, hemi, estrellas, lluvia;
let arbustos = [], bayas, frutas, copas = [];
const criaturas = new Map();          // id → { g, objetivo, etiqueta, especie }
let nombres = {};
let visible = false, siguiendo = null, herramienta = "mirar", mostrarNombres = true;
let estacionActual = -1, nivelAgua = 2, luz = 1, llueve = false;
const raycaster = new THREE.Raycaster();
const puntero = new THREE.Vector2();
let anillo;

const CLAVE_BIENVENIDA = "neurolife.bienvenida";

/** Tarjeta de tres pasos para quien entra por primera vez; se recuerda al cerrarla. */
function bienvenida() {
  let vista = false;
  try { vista = localStorage.getItem(CLAVE_BIENVENIDA) === "vista"; } catch (e) { /* sin almacenamiento */ }
  if (vista) return;
  const caja = $("#bienvenida");
  caja.hidden = false;
  $("#bienvenida-cerrar").addEventListener("click", () => {
    caja.classList.add("sale");
    setTimeout(() => { caja.hidden = true; }, 300);
    try { localStorage.setItem(CLAVE_BIENVENIDA, "vista"); } catch (e) { /* sin almacenamiento */ }
  });
}

export async function iniciar() {
  bienvenida();
  contenedor = $("#escena");
  r = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  r.setPixelRatio(Math.min(2, devicePixelRatio));
  r.shadowMap.enabled = true;
  r.shadowMap.type = THREE.PCFSoftShadowMap;
  r.outputColorSpace = THREE.SRGBColorSpace;
  contenedor.append(r.domElement);
  etiquetas = document.createElement("div");
  etiquetas.className = "etiquetas-3d";
  contenedor.append(etiquetas);

  escena = new THREE.Scene();
  escena.fog = new THREE.Fog("#e9e2fb", 120, 320);
  camara = new THREE.PerspectiveCamera(45, 1, 0.5, 900);
  camara.position.set(60, 78, 150);
  controles = new OrbitControls(camara, r.domElement);
  controles.target.set(60, 0, 60);
  controles.enableDamping = true;
  controles.dampingFactor = 0.08;
  controles.maxPolarAngle = Math.PI * 0.47;
  controles.minDistance = 6;
  controles.maxDistance = 300;
  controles.addEventListener("start", () => { if (siguiendo) dejarDeSeguir(); });

  hemi = new THREE.HemisphereLight("#fbf7ff", "#b9c7a3", 1.1);
  escena.add(hemi);
  sol = new THREE.DirectionalLight("#fff4e0", 2.0);
  sol.castShadow = true;
  sol.shadow.mapSize.set(2048, 2048);
  const sc = sol.shadow.camera;
  sc.left = sc.bottom = -90; sc.right = sc.top = 90; sc.near = 10; sc.far = 400;
  sol.shadow.bias = -0.0008;
  escena.add(sol, sol.target);

  reloj = new THREE.Clock();
  await construirEstatico();
  crearCielo();
  anillo = new THREE.Mesh(new THREE.TorusGeometry(1.4, 0.12, 8, 40), new THREE.MeshBasicMaterial({ color: "#9b7ff0", transparent: true, opacity: 0.85 }));
  anillo.rotation.x = Math.PI / 2;
  anillo.visible = false;
  escena.add(anillo);

  new ResizeObserver(redimensionar).observe(contenedor);
  r.domElement.addEventListener("pointerdown", alPulsar);
  r.domElement.addEventListener("pointerup", alSoltar);
  escuchar("mundo", recibir);
  escuchar("seleccion", (id) => { if (!id) dejarDeSeguir(); $("#cam-seguir").disabled = !id; });
  escuchar("seguir", (id) => { if (id) seguir(id); });
  escuchar("reinicio", async () => { limpiar(); await construirEstatico(); });
  escuchar("tema", () => aplicarCielo(true));

  $$("[data-herramienta]").forEach((b) => b.addEventListener("click", () => {
    herramienta = b.dataset.herramienta;
    $$("[data-herramienta]").forEach((x) => x.classList.toggle("activa", x === b));
    r.domElement.style.cursor = herramienta === "mirar" ? "" : "crosshair";
  }));
  $("#cam-seguir").addEventListener("click", () => (siguiendo ? dejarDeSeguir() : seguir(estado.seleccionada)));
  $("#cam-centrar").addEventListener("click", () => {
    dejarDeSeguir();
    controles.target.set(lado / 2, 0, lado / 2);
    camara.position.set(lado / 2, 95, lado + 45);
  });
  $("#cam-nombres").addEventListener("click", (e) => {
    mostrarNombres = !mostrarNombres;
    e.currentTarget.setAttribute("aria-pressed", String(mostrarNombres));
    etiquetas.classList.toggle("ocultas", !mostrarNombres);
  });
  setInterval(actualizarNombres, 3000);
  actualizarNombres();
  pintarLeyenda();
  $("#escena-cargando").remove();
  if (estado.mundo) recibir(estado.mundo);
}

export function mostrar() {
  visible = true;
  redimensionar();
  reloj.getDelta();
  requestAnimationFrame(bucle);
  if (estado.seleccionada) $("#cam-seguir").disabled = false;
  if (estado.seguir) { seguir(estado.seguir); estado.seguir = null; }
}
export function ocultar() { visible = false; }

// ── Escenario fijo ─────────────────────────────────────────────────────────────────────
async function construirEstatico() {
  const d = await api("/api/mundo/estatico");
  alturas = d.alturas; lado = d.lado; res = d.resolucion; n = alturas.length;
  nivelAgua = d.agua;
  const geo = new THREE.BufferGeometry();
  const pos = new Float32Array(n * n * 3);
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    const k = (i * n + j) * 3;
    pos[k] = j * res; pos[k + 1] = alturas[i][j]; pos[k + 2] = i * res;
  }
  const idx = [];
  for (let i = 0; i < n - 1; i++) for (let j = 0; j < n - 1; j++) {
    const a = i * n + j, b = a + 1, c = a + n, e = c + 1;
    idx.push(a, c, b, b, c, e);
  }
  geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  geo.setAttribute("color", new THREE.BufferAttribute(new Float32Array(n * n * 3), 3));
  geo.setIndex(idx);
  geo.computeVertexNormals();
  terreno = new THREE.Mesh(geo, new THREE.MeshLambertMaterial({ vertexColors: true }));
  terreno.receiveShadow = true;
  terreno.userData.tipo = "terreno";
  escena.add(terreno);
  colorearTerreno(indiceEstacion(estado.resumen?.clima?.estacion));

  escena.add(faldon());
  agua = new THREE.Mesh(new THREE.PlaneGeometry((n - 1) * res, (n - 1) * res, 1, 1),
    new THREE.MeshPhongMaterial({ color: "#9cc8f0", transparent: true, opacity: 0.78, shininess: 90, specular: "#ffffff" }));
  agua.rotation.x = -Math.PI / 2;
  agua.position.set((n - 1) * res / 2, nivelAgua, (n - 1) * res / 2);
  agua.userData.tipo = "agua";
  escena.add(agua);

  // árboles
  for (const a of d.arboles) {
    const grupo = new THREE.Group();
    const tronco = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.5, 3.2, 8), toon("#a98a74"));
    tronco.position.y = 1.6;
    grupo.add(tronco);
    const copa = new THREE.Group();
    const s = a.copa;
    for (const [dx, dy, dz, k] of [[0, 4.2, 0, 1], [0.9, 3.6, 0.6, 0.72], [-0.8, 3.7, -0.5, 0.7], [0.1, 5.1, -0.2, 0.62]]) {
      const m = new THREE.Mesh(new THREE.IcosahedronGeometry(s * 0.62 * k, 1), toon(COPA_ESTACION[0]));
      m.position.set(dx * s * 0.4, dy * (0.55 + s * 0.15), dz * s * 0.4);
      m.castShadow = true;
      copa.add(m);
      copas.push(m);
    }
    grupo.add(copa);
    grupo.position.set(a.x, alturaEn(a.x, a.y) - 0.2, a.y);
    grupo.userData = { tipo: "árbol", datos: a };
    tronco.castShadow = true;
    escena.add(grupo);
  }
  // rocas (y obstáculos del usuario)
  for (const roca of d.rocas) anadirRoca(roca);
  // refugios: pequeños invernaderos de cristal
  for (const f of d.refugios) {
    const grupo = new THREE.Group();
    const cupula = new THREE.Mesh(new THREE.SphereGeometry(f.radio, 24, 14, 0, Math.PI * 2, 0, Math.PI / 2),
      new THREE.MeshPhongMaterial({ color: "#efe6ff", transparent: true, opacity: 0.38, shininess: 120, side: THREE.DoubleSide, depthWrite: false }));
    const aro = new THREE.Mesh(new THREE.TorusGeometry(f.radio, 0.12, 6, 32), toon("#c9b6f2"));
    aro.rotation.x = Math.PI / 2;
    const arco = new THREE.Mesh(new THREE.TorusGeometry(f.radio, 0.08, 6, 32, Math.PI), toon("#c9b6f2"));
    const arco2 = arco.clone(); arco2.rotation.y = Math.PI / 2;
    const suelo = new THREE.Mesh(new THREE.CircleGeometry(f.radio * 0.95, 24), toon("#e8dcc8"));
    suelo.rotation.x = -Math.PI / 2; suelo.position.y = 0.05;
    grupo.add(cupula, aro, arco, arco2, suelo);
    grupo.position.set(f.x, alturaEn(f.x, f.y), f.y);
    grupo.userData = { tipo: "refugio", datos: f };
    escena.add(grupo);
  }
  // arbustos con sus bayas (las bayas son instancias que cambian con los recursos reales)
  const rec = await api("/api/mundo").then((m) => m.recursos);
  estado.recursos = rec;
  arbustos = rec.arbustos.map(([x, y], i) => {
    const m = new THREE.Mesh(new THREE.IcosahedronGeometry(1.1, 1), toon("#86c79a"));
    m.scale.set(1, 0.72, 1);
    m.position.set(x, alturaEn(x, y) + 0.55, y);
    m.castShadow = true;
    m.userData = { tipo: "arbusto", indice: i };
    escena.add(m);
    return m;
  });
  const maxBayas = rec.maximos.reduce((a, b) => a + b, 0);
  bayas = new THREE.InstancedMesh(new THREE.SphereGeometry(0.22, 8, 6), toon("#e56b8f"), maxBayas);
  bayas.count = 0;
  escena.add(bayas);
  frutas = new THREE.InstancedMesh(new THREE.SphereGeometry(0.32, 10, 8), toon("#ffb069"), 400);
  frutas.count = 0;
  frutas.castShadow = true;
  escena.add(frutas);
  pintarRecursos(rec);
}

// El terreno es un diorama: un faldón de tierra en capas lo cierra por los cuatro lados.
function faldon() {
  const fondo = -7;
  const bordes = [];
  for (let j = 0; j < n; j++) bordes.push([j, 0]);
  for (let i = 1; i < n; i++) bordes.push([n - 1, i]);
  for (let j = n - 2; j >= 0; j--) bordes.push([j, n - 1]);
  for (let i = n - 2; i >= 0; i--) bordes.push([0, i]);
  const pos = [], col = [];
  const arriba = new THREE.Color("#b59c86"), abajo = new THREE.Color("#8a7398");
  for (let k = 0; k < bordes.length - 1; k++) {
    const [j0, i0] = bordes[k], [j1, i1] = bordes[k + 1];
    const a = [j0 * res, Math.max(alturas[i0][j0], nivelAgua), i0 * res], b = [j1 * res, Math.max(alturas[i1][j1], nivelAgua), i1 * res];
    pos.push(...a, a[0], fondo, a[2], ...b, ...b, a[0], fondo, a[2], b[0], fondo, b[2]);
    for (const c of [arriba, abajo, arriba, arriba, abajo, abajo]) col.push(c.r, c.g, c.b);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  g.computeVertexNormals();
  const m = new THREE.Mesh(g, new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide }));
  const base = new THREE.Mesh(new THREE.PlaneGeometry((n - 1) * res, (n - 1) * res), new THREE.MeshLambertMaterial({ color: "#7d6890" }));
  base.rotation.x = Math.PI / 2;
  base.position.set((n - 1) * res / 2, fondo, (n - 1) * res / 2);
  const grupo = new THREE.Group();
  grupo.add(m, base);
  return grupo;
}

function anadirRoca(roca) {
  const m = new THREE.Mesh(new THREE.DodecahedronGeometry(roca.radio, 0), toon(roca.usuario ? "#c3b3e6" : "#bdb6c9"));
  m.scale.set(1, 0.62, 1.1);
  m.rotation.y = (roca.x * 13.1) % 6.28;
  m.position.set(roca.x, alturaEn(roca.x, roca.y) + roca.radio * 0.25, roca.y);
  m.castShadow = m.receiveShadow = true;
  m.userData = { tipo: "roca", datos: roca };
  escena.add(m);
}

function limpiar() {
  for (const [id] of criaturas) quitarCriatura(id);
  const quitar = [];
  escena.traverse((o) => { if (o !== escena && o.parent === escena && o !== sol && o !== sol.target && o !== hemi && o !== anillo && o !== estrellas && o !== lluvia) quitar.push(o); });
  quitar.forEach((o) => escena.remove(o));
  arbustos = []; copas = [];
  estacionActual = -1;
}

const indiceEstacion = (e) => Math.max(0, typeof e === "number" ? e : ESTACIONES.indexOf(e));

function colorearTerreno(estacion) {
  if (!terreno || estacion === estacionActual) return;
  estacionActual = estacion;
  const col = terreno.geometry.attributes.color;
  const [bajo, alto] = COLOR_ESTACION[estacion] || COLOR_ESTACION[0];
  const arena = new THREE.Color("#ecdcc0"), roca = new THREE.Color("#c4bccf"), nieve = new THREE.Color("#fbf9ff"), c = new THREE.Color();
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    const h = alturas[i][j];
    if (h < nivelAgua + 0.6) c.copy(arena);
    else if (h < 9) c.copy(bajo).lerp(alto, Math.min(1, (h - 2) / 7));
    else if (h < 16) c.copy(alto).lerp(roca, (h - 9) / 7);
    else c.copy(roca).lerp(nieve, Math.min(1, (h - 16) / 5));
    const ruido = ((i * 7919 + j * 104729) % 97) / 97 * 0.05;
    col.setXYZ(i * n + j, c.r - ruido, c.g - ruido, c.b - ruido);
  }
  col.needsUpdate = true;
  const copa = new THREE.Color(COPA_ESTACION[estacion] || COPA_ESTACION[0]);
  copas.forEach((m, k) => m.material.color.copy(copa).offsetHSL(((k % 5) - 2) * 0.01, 0, ((k % 3) - 1) * 0.03));
  arbustos.forEach((m) => m.material.color.set(estacion === 3 ? "#b9cdbd" : estacion === 2 ? "#c9c08a" : "#86c79a"));
}

export function alturaEn(x, y) {
  if (!alturas) return 0;
  const fj = Math.max(0, Math.min(n - 1.001, x / res)), fi = Math.max(0, Math.min(n - 1.001, y / res));
  const i = Math.floor(fi), j = Math.floor(fj), di = fi - i, dj = fj - j;
  const a = alturas[i][j], b = alturas[i][j + 1], c = alturas[i + 1][j], d = alturas[i + 1][j + 1];
  return a * (1 - di) * (1 - dj) + b * (1 - di) * dj + c * di * (1 - dj) + d * di * dj;
}

// ── Cielo, luz y lluvia ────────────────────────────────────────────────────────────────
function crearCielo() {
  const g = new THREE.BufferGeometry();
  const p = new Float32Array(900 * 3);
  for (let i = 0; i < 900; i++) {
    const t = Math.random() * Math.PI * 2, f = Math.random() * 0.45;
    p.set([60 + Math.cos(t) * Math.cos(f) * 380, 40 + Math.sin(f) * 380, 60 + Math.sin(t) * Math.cos(f) * 380], i * 3);
  }
  g.setAttribute("position", new THREE.BufferAttribute(p, 3));
  estrellas = new THREE.Points(g, new THREE.PointsMaterial({ color: "#ffffff", size: 1.6, transparent: true, opacity: 0, fog: false }));
  escena.add(estrellas);
  const lg = new THREE.BufferGeometry();
  const lp = new Float32Array(1600 * 6);
  for (let i = 0; i < 1600; i++) {
    const x = Math.random() * lado, y = Math.random() * 60, z = Math.random() * lado;
    lp.set([x, y, z, x - 0.2, y - 1.6, z], i * 6);
  }
  lg.setAttribute("position", new THREE.BufferAttribute(lp, 3));
  lluvia = new THREE.LineSegments(lg, new THREE.LineBasicMaterial({ color: "#c9dcff", transparent: true, opacity: 0.55 }));
  lluvia.visible = false;
  escena.add(lluvia);
  aplicarCielo(true);
}

function aplicarCielo(forzar = false) {
  const oscuro = document.documentElement.dataset.tema === "oscuro";
  const dia = new THREE.Color(oscuro ? "#5a4c86" : "#e9e1fb"), noche = new THREE.Color("#211a3a");
  const fondo = noche.clone().lerp(dia, luz);
  if (llueve) fondo.lerp(new THREE.Color("#a9a4b8"), 0.35);
  escena.background = fondo;
  escena.fog.color.copy(fondo);
  hemi.intensity = 0.35 + 0.9 * luz;
  sol.intensity = 0.15 + 2.0 * luz * (llueve ? 0.55 : 1);
  estrellas.material.opacity = Math.max(0, 0.9 - luz * 1.6);
}

// ── Datos del motor ────────────────────────────────────────────────────────────────────
function recibir(m) {
  if (!escena || !alturas) return;
  const c = m.clima || {};
  luz = c.luz ?? 1;
  llueve = !!c.lluvia;
  lluvia.visible = llueve;
  const hora = c.hora ?? 0.5;
  const ang = (hora - 0.25) * Math.PI * 2;
  sol.position.set(60 + Math.cos(ang) * 120, Math.max(15, Math.sin(ang) * 160), 60 + 50);
  sol.target.position.set(60, 0, 60);
  aplicarCielo();
  if (c.estacion !== undefined) colorearTerreno(indiceEstacion(c.estacion));
  if (c.nivel_agua !== undefined) { nivelAgua = c.nivel_agua; agua.position.y = nivelAgua; }
  if (m.recursos) pintarRecursos(m.recursos);

  const vistas = new Set();
  for (const x of m.criaturas) {
    vistas.add(x.id);
    let e = criaturas.get(x.id);
    if (!e) e = anadirCriatura(x);
    e.objetivo = x;
  }
  for (const id of [...criaturas.keys()]) if (!vistas.has(id)) quitarCriatura(id);
}

function anadirCriatura(x) {
  const esp = estado.especies[x.e] || {};
  const carn = esp.dieta === "carnívora";
  const g = crearCriatura(esp.forma, x.tono, carn);
  g.traverse((o) => { if (o.isMesh && o.geometry.type !== "CircleGeometry") o.castShadow = true; });
  g.position.set(x.x, alturaEn(x.x, x.y), x.y);
  g.rotation.y = -x.a;
  g.scale.setScalar(0.01);
  g.userData.id = x.id;
  g.userData.tipo = "criatura";
  escena.add(g);
  const etiqueta = document.createElement("div");
  etiqueta.className = "etiqueta-3d";
  etiqueta.textContent = nombres[x.id] || nombreEspecie(x.e);
  etiquetas.append(etiqueta);
  const e = { g, objetivo: x, etiqueta, especie: x.e, escala: 0.01, recienLlegada: x.id === siguiendo };
  criaturas.set(x.id, e);
  return e;
}

function quitarCriatura(id) {
  const e = criaturas.get(id);
  if (!e) return;
  escena.remove(e.g);
  liberar(e.g);
  e.etiqueta.remove();
  criaturas.delete(id);
  if (siguiendo === id) dejarDeSeguir();
}

function pintarRecursos(rec) {
  if (!bayas) return;
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), s = new THREE.Vector3(1, 1, 1), p = new THREE.Vector3();
  let k = 0;
  rec.arbustos.forEach(([x, y], i) => {
    const nb = rec.bayas[i];
    for (let b = 0; b < nb && k < bayas.instanceMatrix.count; b++) {
      const t = (b / Math.max(1, rec.maximos[i])) * Math.PI * 2 + i;
      p.set(x + Math.cos(t) * 0.85, alturaEn(x, y) + 0.75 + (b % 2) * 0.3, y + Math.sin(t) * 0.85);
      m.compose(p, q, s);
      bayas.setMatrixAt(k++, m);
    }
  });
  bayas.count = k;
  bayas.instanceMatrix.needsUpdate = true;
  let f = 0;
  for (const [x, y] of rec.frutas) {
    if (f >= 400) break;
    p.set(x, alturaEn(x, y) + 0.3, y);
    m.compose(p, q, s);
    frutas.setMatrixAt(f++, m);
  }
  frutas.count = f;
  frutas.instanceMatrix.needsUpdate = true;
}

async function actualizarNombres() {
  if (!visible && Object.keys(nombres).length) return;
  try {
    const lista = await api("/api/criaturas");
    nombres = Object.fromEntries(lista.map((c) => [c.id, c.nombre]));
    for (const [id, e] of criaturas) e.etiqueta.textContent = nombres[id] || e.etiqueta.textContent;
  } catch (e) { /* lo reintenta en 3 s */ }
}

function pintarLeyenda() {
  const esp = Object.values(estado.especies);
  $("#leyenda-mundo").innerHTML = esp.map((e) => `<span><i style="background:${e.color}"></i>${esc(e.nombre)}</span>`).join("") +
    `<span><i style="background:#e56b8f"></i>bayas</span><span><i style="background:#ffb069"></i>frutas</span><span><i style="background:#efe6ff;border:1px solid #c9b6f2"></i>refugio</span>`;
}

// ── Bucle de dibujo ────────────────────────────────────────────────────────────────────
const tmp = new THREE.Vector3();
function bucle() {
  if (!visible) return;
  requestAnimationFrame(bucle);
  const dt = Math.min(0.1, reloj.getDelta());
  const t = reloj.elapsedTime;
  const k = 1 - Math.exp(-dt * 10);
  const w = contenedor.clientWidth, h = contenedor.clientHeight;
  for (const [id, e] of criaturas) {
    const o = e.objetivo, g = e.g;
    const altura = alturaEn(o.x, o.y);
    g.position.x += (o.x - g.position.x) * k;
    g.position.z += (o.y - g.position.z) * k;
    g.position.y += (Math.max(altura, nivelAgua - 0.35) - g.position.y) * k;
    let da = -o.a - g.rotation.y;
    da = Math.atan2(Math.sin(da), Math.cos(da));
    g.rotation.y += da * k;
    const objetivoEscala = (o.t || 0.5) * ESCALA_CRIATURA;
    e.escala += (objetivoEscala - e.escala) * Math.min(1, dt * 4);
    g.scale.setScalar(e.escala);
    animarCriatura(g, t, o.ac, o.v);
    // etiqueta HTML sobre la cabeza
    tmp.set(g.position.x, g.position.y + e.escala * 1.45, g.position.z).project(camara);
    const fuera = tmp.z > 1 || Math.abs(tmp.x) > 1.1 || Math.abs(tmp.y) > 1.1;
    e.etiqueta.style.display = fuera ? "none" : "";
    if (!fuera) e.etiqueta.style.transform = `translate(${(tmp.x * 0.5 + 0.5) * w}px, ${(-tmp.y * 0.5 + 0.5) * h}px) translate(-50%, -100%)`;
    e.etiqueta.classList.toggle("sel", id === estado.seleccionada);
  }
  const sel = criaturas.get(estado.seleccionada);
  const seguida = criaturas.get(siguiendo);
  anillo.visible = !!sel;
  if (sel) {
    anillo.position.set(sel.g.position.x, sel.g.position.y + 0.08, sel.g.position.z);
    anillo.scale.setScalar(sel.escala * 0.55 * (1 + Math.sin(t * 4) * 0.06));
  }
  if (seguida) {
    if (seguida.recienLlegada) {
      seguida.recienLlegada = false;
      controles.target.copy(seguida.g.position);
      camara.position.copy(seguida.g.position).add(new THREE.Vector3(-14, 12, 14));
    }
    tmp.copy(seguida.g.position);
    const desplazamiento = camara.position.clone().sub(controles.target);
    controles.target.lerp(tmp, k);
    camara.position.copy(controles.target).add(desplazamiento);
  }
  if (lluvia.visible) {
    const p = lluvia.geometry.attributes.position;
    for (let i = 0; i < p.count; i += 2) {
      let y = p.getY(i) - dt * 38;
      if (y < 0) y += 60;
      p.setY(i, y); p.setY(i + 1, y - 1.6);
    }
    p.needsUpdate = true;
  }
  agua.material.opacity = 0.74 + Math.sin(t * 0.8) * 0.04;
  controles.update();
  r.render(escena, camara);
}

function redimensionar() {
  if (!r) return;
  const w = contenedor.clientWidth, h = contenedor.clientHeight;
  if (!w || !h) return;
  r.setSize(w, h, false);
  camara.aspect = w / h;
  camara.updateProjectionMatrix();
}

// ── Selección y herramientas ───────────────────────────────────────────────────────────
let inicioPulsacion = null;
function alPulsar(e) { inicioPulsacion = { x: e.clientX, y: e.clientY }; }
function alSoltar(e) {
  if (!inicioPulsacion || Math.hypot(e.clientX - inicioPulsacion.x, e.clientY - inicioPulsacion.y) > 6) return;
  const caja = r.domElement.getBoundingClientRect();
  puntero.set(((e.clientX - caja.left) / caja.width) * 2 - 1, -((e.clientY - caja.top) / caja.height) * 2 + 1);
  raycaster.setFromCamera(puntero, camara);
  if (herramienta === "mirar") {
    const objetivos = [...[...criaturas.values()].map((c) => c.g), ...escena.children.filter((o) => o.userData?.tipo && o.userData.tipo !== "terreno"), terreno];
    const hits = raycaster.intersectObjects(objetivos, true);
    if (!hits.length) return;
    let o = hits[0].object;
    while (o && !o.userData?.tipo) o = o.parent;
    if (!o) return;
    if (o.userData.tipo === "criatura") {
      seleccionar(o.userData.id);
      $("#ficha-entorno").hidden = true;
    } else describir(o, hits[0].point);
    return;
  }
  const hit = raycaster.intersectObject(terreno)[0];
  if (!hit) return;
  usarHerramienta(hit.point.x, hit.point.z);
}

async function usarHerramienta(x, y) {
  const acciones = {
    comida: ["anadir_comida", { x, y, cantidad: 10, radio: 5 }, (n) => `${n} frutas nuevas`],
    obstaculo: ["obstaculo", { x, y, radio: 2 }, () => "Obstáculo colocado"],
    criatura: ["anadir_criatura", { x, y, especie: estado.especieLab || "lumis", cantidad: 1 }, () => `Llega una ${nombreEspecie(estado.especieLab || "lumis")}`],
    depredador: ["depredador", { x, y, cantidad: 1 }, () => "Depredador introducido"],
    borrar: ["eliminar_recursos", { x, y, radio: 8 }, (n) => `${n} unidades de comida retiradas`],
  };
  const [accion, datos, texto] = acciones[herramienta];
  const res = await intentar(post(`/api/lab/${accion}`, datos), texto);
  if (res && herramienta === "obstaculo") anadirRoca({ ...res, usuario: true });
}

function describir(o, punto) {
  const f = $("#ficha-entorno");
  const u = o.userData;
  let html = "";
  if (u.tipo === "arbusto") {
    const rec = estado.recursos;
    html = `<b>Arbusto de bayas</b><span>${rec ? `${rec.bayas[u.indice]} de ${rec.maximos[u.indice]} bayas. Vuelven a crecer según la estación y la humedad.` : ""}</span>`;
  } else if (u.tipo === "árbol") html = `<b>Árbol frutal</b><span>Copa de ${fmt(u.datos.copa, 1)} m. De vez en cuando deja caer frutas, que también quitan algo de sed.</span>`;
  else if (u.tipo === "roca") html = `<b>${u.datos.usuario ? "Obstáculo del laboratorio" : "Roca"}</b><span>Radio ${fmt(u.datos.radio, 1)} m. No se puede atravesar: chocar duele un poco.</span>`;
  else if (u.tipo === "refugio") html = `<b>Refugio</b><span>Protege del frío y de los depredadores, que no pueden entrar.</span>`;
  else if (u.tipo === "agua") html = `<b>Agua</b><span>Nivel ${fmt(nivelAgua, 2)} m. Beber solo funciona tocándola. Con sequía baja.</span>`;
  else html = `<b>Terreno</b><span>Altura ${fmt(punto.y, 1)} m en (${fmt(punto.x)}, ${fmt(punto.z)}).${punto.y > 20 ? " Demasiado empinado para pasar." : ""}</span>`;
  f.innerHTML = html;
  f.hidden = false;
  clearTimeout(describir.t);
  describir.t = setTimeout(() => { f.hidden = true; }, 6000);
}

function seguir(id) {
  if (!id) return;
  siguiendo = id;
  $("#cam-seguir").setAttribute("aria-pressed", "true");
  const e = criaturas.get(id);
  if (e) {
    controles.target.copy(e.g.position);
    camara.position.copy(e.g.position).add(new THREE.Vector3(-14, 12, 14));
  }
}
function dejarDeSeguir() {
  siguiendo = null;
  $("#cam-seguir")?.setAttribute("aria-pressed", "false");
}

export { NOMBRE_ACCION };
