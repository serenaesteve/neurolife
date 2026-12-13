// Criaturas procedurales «cozy»: cuerpo de gota, redondo o alargado; orejas, cola, antenas,
// patas y manchas según la forma de la especie; color según el gen de tono.
import * as THREE from "three";

let rampa = null;
export function rampaToon() {
  if (rampa) return rampa;
  const datos = new Uint8Array([90, 90, 90, 255, 170, 170, 170, 255, 235, 235, 235, 255, 255, 255, 255, 255]);
  rampa = new THREE.DataTexture(datos, 4, 1, THREE.RGBAFormat);
  rampa.minFilter = rampa.magFilter = THREE.NearestFilter;
  rampa.needsUpdate = true;
  return rampa;
}

export const toon = (color, extra = {}) => new THREE.MeshToonMaterial({ color, gradientMap: rampaToon(), ...extra });

const GEO = {};
function geo(nombre, crear) { return (GEO[nombre] ||= crear()); }

function perfilGota() {
  const p = [];
  for (let i = 0; i <= 20; i++) {
    const t = i / 20;
    const ang = Math.PI * t;
    // gota: más ancha abajo, punta suave arriba
    const r = Math.sin(ang) * (1 - 0.35 * t) * (t < 0.15 ? 0.9 + t * 0.6 : 1);
    p.push(new THREE.Vector2(Math.max(0.0001, r * 0.5), -Math.cos(ang) * 0.58));
  }
  return p;
}

export function colorCriatura(tono, carnivora) {
  const c = new THREE.Color();
  c.setHSL(((tono % 360) + 360) % 360 / 360, carnivora ? 0.28 : 0.62, carnivora ? 0.5 : 0.76);
  return c;
}

/**
 * forma: { cuerpo, orejas, cola, antenas, patas, manchas } · tono: grados · carnivora: bool
 * Devuelve un THREE.Group mirando a +X, con la base en y = 0 y altura ~1 (se escala fuera).
 */
export function crearCriatura(forma = {}, tono = 265, carnivora = false) {
  const f = { cuerpo: "gota", orejas: 0.5, cola: 0.5, antenas: 0, patas: 4, manchas: 0.3, ...forma };
  const color = colorCriatura(tono, carnivora);
  const claro = color.clone().lerp(new THREE.Color("#ffffff"), 0.45);
  const oscuro = color.clone().multiplyScalar(0.72);
  const matCuerpo = toon(color);
  const matClaro = toon(claro);
  const matOscuro = toon(oscuro);

  const g = new THREE.Group();
  const cuerpo = new THREE.Group();          // lo que se mueve al saltar o respirar
  g.add(cuerpo);

  let malla, alto = 0.95, ancho = 0.5, frente = 0.42;
  if (f.cuerpo === "redondo") {
    malla = new THREE.Mesh(geo("esfera", () => new THREE.SphereGeometry(0.5, 24, 18)), matCuerpo);
    malla.scale.set(1.0, 0.92, 1.0);
    malla.position.y = 0.58;
    alto = 1.0; frente = 0.46;
  } else if (f.cuerpo === "alargado") {
    malla = new THREE.Mesh(geo("capsula", () => new THREE.CapsuleGeometry(0.34, 0.55, 8, 18)), matCuerpo);
    malla.rotation.z = Math.PI / 2;
    malla.position.y = 0.5;
    alto = 0.84; frente = 0.6; ancho = 0.36;
  } else {
    malla = new THREE.Mesh(geo("gota", () => new THREE.LatheGeometry(perfilGota(), 28)), matCuerpo);
    malla.position.y = 0.62;
    alto = 1.18; frente = 0.4;
  }
  cuerpo.add(malla);

  // barriga clara
  const barriga = new THREE.Mesh(geo("esfera", () => new THREE.SphereGeometry(0.5, 24, 18)), matClaro);
  barriga.scale.set(0.55, 0.5, 0.62);
  barriga.position.set(frente * 0.55, f.cuerpo === "alargado" ? 0.42 : 0.5, 0);
  cuerpo.add(barriga);

  // ojos con brillo
  const ojos = [];
  const matOjo = new THREE.MeshBasicMaterial({ color: carnivora ? "#2a1530" : "#2b2140" });
  const matBrillo = new THREE.MeshBasicMaterial({ color: "#ffffff" });
  const yOjo = f.cuerpo === "alargado" ? 0.66 : f.cuerpo === "redondo" ? 0.72 : 0.74;
  for (const lado of [-1, 1]) {
    const ojo = new THREE.Group();
    const iris = new THREE.Mesh(geo("ojo", () => new THREE.SphereGeometry(0.075, 12, 10)), matOjo);
    iris.scale.set(0.7, carnivora ? 0.8 : 1.15, 1);
    const brillo = new THREE.Mesh(geo("brillo", () => new THREE.SphereGeometry(0.025, 8, 6)), matBrillo);
    brillo.position.set(0.04, 0.035, 0.015 * lado);
    ojo.add(iris, brillo);
    ojo.position.set(frente * (f.cuerpo === "alargado" ? 0.95 : 0.88), yOjo, 0.17 * lado);
    cuerpo.add(ojo);
    ojos.push(ojo);
  }
  // mejillas
  for (const lado of [-1, 1]) {
    const m = new THREE.Mesh(geo("mejilla", () => new THREE.SphereGeometry(0.05, 10, 8)), toon(carnivora ? "#8a5a7a" : "#ffb3c8", { transparent: true, opacity: 0.8 }));
    m.scale.set(0.5, 0.6, 1);
    m.position.set(frente * 0.9, yOjo - 0.1, 0.26 * lado);
    cuerpo.add(m);
  }

  // orejas
  const orejas = [];
  if (f.orejas > 0.08) {
    for (const lado of [-1, 1]) {
      const o = new THREE.Mesh(geo("oreja", () => new THREE.SphereGeometry(0.12, 12, 10)), carnivora ? matOscuro : matCuerpo);
      const largo = 0.6 + f.orejas * (carnivora ? 1.6 : 1.3);
      o.scale.set(0.55, largo, 0.9);
      o.position.set(0.0, alto - 0.05 + largo * 0.05, 0.2 * lado);
      o.rotation.x = 0.35 * lado;
      cuerpo.add(o);
      orejas.push(o);
    }
  }

  // antenas
  const antenas = [];
  if (f.antenas > 0.08) {
    for (const lado of [-1, 1]) {
      const a = new THREE.Group();
      const largo = 0.2 + f.antenas * 0.35;
      const tallo = new THREE.Mesh(geo("tallo", () => new THREE.CylinderGeometry(0.012, 0.016, 1, 6)), matOscuro);
      tallo.scale.y = largo;
      tallo.position.y = largo / 2;
      const bola = new THREE.Mesh(geo("bolita", () => new THREE.SphereGeometry(0.045, 10, 8)), toon("#fff3b0", { emissive: "#ffd98a", emissiveIntensity: 0.4 }));
      bola.position.y = largo;
      a.add(tallo, bola);
      a.position.set(frente * 0.35, alto - 0.08, 0.1 * lado);
      a.rotation.set(0.35 * lado, 0, -0.35);
      cuerpo.add(a);
      antenas.push(a);
    }
  }

  // cola
  let cola = null;
  if (f.cola > 0.08) {
    cola = new THREE.Group();
    const n = 3 + Math.round(f.cola * 3);
    for (let i = 0; i < n; i++) {
      const s = new THREE.Mesh(geo("esfera", () => new THREE.SphereGeometry(0.5, 24, 18)), i === n - 1 ? matClaro : matCuerpo);
      const r = 0.11 - i * 0.008;
      s.scale.setScalar(r * 2);
      s.position.set(-i * 0.085, i * i * 0.012, 0);
      cola.add(s);
    }
    cola.position.set(-(f.cuerpo === "alargado" ? 0.6 : 0.42), 0.38, 0);
    cuerpo.add(cola);
  }

  // manchas
  const nManchas = Math.round(f.manchas * 7);
  for (let i = 0; i < nManchas; i++) {
    const m = new THREE.Mesh(geo("esfera", () => new THREE.SphereGeometry(0.5, 24, 18)), i % 2 ? matClaro : matOscuro);
    const ang = (i / Math.max(1, nManchas)) * Math.PI * 2 + 0.7;
    m.scale.set(0.12, 0.09, 0.12);
    const rr = f.cuerpo === "alargado" ? 0.33 : 0.44;
    m.position.set(-0.08 + Math.cos(ang) * 0.12 - 0.05, malla.position.y + 0.1 + Math.sin(ang * 2) * 0.12, Math.sin(ang) * rr);
    cuerpo.add(m);
  }

  // patas
  const patas = [];
  const n = Math.max(2, Math.min(6, f.patas | 0));
  for (let i = 0; i < n; i++) {
    const p = new THREE.Mesh(geo("pata", () => new THREE.CapsuleGeometry(0.06, 0.12, 4, 8)), matOscuro);
    const fila = Math.floor(i / 2), filas = Math.ceil(n / 2);
    const x = filas === 1 ? 0 : (0.22 - (0.44 * fila) / (filas - 1)) * (f.cuerpo === "alargado" ? 1.4 : 1);
    p.position.set(x, 0.1, (i % 2 ? 1 : -1) * ancho * 0.45);
    g.add(p);
    patas.push(p);
  }

  // sombra de contacto
  const sombra = new THREE.Mesh(geo("sombra", () => new THREE.CircleGeometry(0.5, 20)),
    new THREE.MeshBasicMaterial({ color: "#3b2a5a", transparent: true, opacity: 0.18, depthWrite: false }));
  sombra.rotation.x = -Math.PI / 2;
  sombra.position.y = 0.02;
  sombra.scale.set(f.cuerpo === "alargado" ? 1.5 : 1.05, 1, 1);
  g.add(sombra);

  g.userData = { cuerpo, malla, ojos, orejas, antenas, cola, patas, sombra, fase: Math.random() * 10, base: malla.scale.clone() };
  return g;
}

/** Animación según la acción real que la criatura está ejecutando en el motor. */
export function animarCriatura(g, t, accion = "", velocidad = 0) {
  const u = g.userData;
  const ph = t + u.fase;
  const c = u.cuerpo;
  c.position.set(0, 0, 0);
  c.rotation.set(0, 0, 0);
  c.scale.set(1, 1, 1);
  let parpadeo = Math.sin(ph * 0.7) > 0.985 ? 0.15 : 1;
  const andar = Math.min(1, velocidad / 3);

  if (accion.startsWith("descansar")) {
    const r = Math.sin(ph * 1.6) * 0.03;
    c.scale.set(1.05 + r, 0.86 - r, 1.05 + r);
    parpadeo = 0.12;
  } else if (accion.startsWith("comer")) {
    c.rotation.z = -0.28 - Math.abs(Math.sin(ph * 9)) * 0.22;
    c.position.y = -0.02;
  } else if (accion.startsWith("beber")) {
    c.rotation.z = -0.42 + Math.sin(ph * 5) * 0.06;
  } else if (accion === "aparearse") {
    c.position.y = Math.abs(Math.sin(ph * 7)) * 0.22;
    c.rotation.y = Math.sin(ph * 3) * 0.3;
  } else if (accion.startsWith("interactuar")) {
    c.rotation.x = Math.sin(ph * 8) * 0.16;
  } else if (accion === "chocar") {
    c.position.x = Math.sin(ph * 40) * 0.04;
  } else if (andar > 0.02) {
    const salto = Math.abs(Math.sin(ph * (6 + 4 * andar)));
    c.position.y = salto * 0.14 * (0.4 + andar);
    c.scale.set(1 + (1 - salto) * 0.06, 1 - (1 - salto) * 0.07, 1 + (1 - salto) * 0.06);
    c.rotation.z = -0.08 * andar;
    u.patas.forEach((p, i) => { p.rotation.z = Math.sin(ph * (6 + 4 * andar) + (i % 2) * Math.PI) * 0.6 * andar; });
  } else {
    const r = Math.sin(ph * 2) * 0.015;
    c.scale.set(1 + r, 1 - r, 1 + r);
  }
  if (andar <= 0.02) u.patas.forEach((p) => { p.rotation.z *= 0.8; });
  u.ojos.forEach((o) => { o.scale.y = parpadeo; });
  if (u.cola) u.cola.rotation.y = Math.sin(ph * (accion === "aparearse" ? 12 : 3)) * 0.4;
  u.orejas.forEach((o, i) => { o.rotation.z = Math.sin(ph * 2.2 + i) * 0.08; });
  u.antenas.forEach((a, i) => { a.rotation.z = -0.35 + Math.sin(ph * 3 + i * 1.3) * 0.12; });
}

export function liberar(g) {
  g.traverse((o) => {
    if (o.material && !o.material.userData?.compartido) o.material.dispose();
  });
}
