"""Fase 1 · Visualización básica del motor neuronal.

Ejecuta el motor de verdad y dibuja tres paneles en docs/img/fase1_motor.svg:

  1. Potencial de membrana de una neurona LIF ante escalones de corriente (bajo y sobre el umbral).
  2. Ráster de impulsos de un cerebro completo de criatura durante 600 ms con un estímulo de olor.
  3. Ventana STDP medida: cambio de peso tras emparejar impulsos con distintos desfases, junto a
     la curva teórica.

    python -m experiments.fase1_motor
"""

import sys
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from engine.genetics import Genoma  # noqa: E402
from engine.creature import plan_desde_genoma  # noqa: E402
from neuroscience import stdp  # noqa: E402
from neuroscience.brain import Cerebro  # noqa: E402
from neuroscience.neuron import INTERNEURONA, REGION_INTEGRACION, EspecNeurona, ParametrosLIF  # noqa: E402
from neuroscience.synapse import HEBBIANA, EspecSinapsis  # noqa: E402
from neuroscience.tejido import MADURACION_MS, Tejido  # noqa: E402

COLORES = {0: "#8b7fd4", 1: "#e07a9a", 2: "#5aa8c8", 3: "#d4a84a", 4: "#6cbf8c", 5: "#f0a35c"}


def potencial_membrana():
    t = Tejido(dt=0.1)
    t.anadir_red([EspecNeurona(INTERNEURONA, REGION_INTEGRACION, 1.0, ParametrosLIF())], [])
    trazas, corriente = [], []
    for i in range(3000):          # 300 ms
        ms = i * t.dt
        valor = 0.0 if ms < 50 else 12.0 if ms < 130 else 0.0 if ms < 160 else 24.0 if ms < 260 else 0.0
        t.n["corriente_ext"][0] = valor
        disparo = t.paso()
        trazas.append(20.0 if disparo[0] else float(t.n["v"][0]))   # se dibuja el impulso
        corriente.append(valor)
    return np.array(trazas), np.array(corriente), t.dt


def raster_cerebro():
    t = Tejido(dt=1.0, semilla=4)
    genoma = Genoma.aleatorio(np.random.default_rng(4))
    cerebro = Cerebro(t, plan_desde_genoma(genoma, semilla=4))
    grab = t.observar(cerebro.identificador)
    canales = cerebro.plan.canales_sensoriales
    estimulos = np.zeros(len(canales))
    estimulos[canales.index("hambre")] = 0.7
    cerebro.fijar_estimulos(estimulos)
    cerebro.fijar_recompensa(0.0)
    t.paso(200)
    estimulos[canales.index("olfato·comida·izq")] = 0.8
    estimulos[canales.index("vista·comida·izq")] = 0.6
    cerebro.fijar_estimulos(estimulos)
    t.paso(250)
    estimulos[:] = 0
    estimulos[canales.index("hambre")] = 0.7
    cerebro.fijar_estimulos(estimulos)
    t.paso(150)
    pasos, _, impulsos = grab.ordenada()
    tipos = t.n["tipo"][cerebro.registro.inicio:cerebro.registro.fin]
    return impulsos[-600:], tipos


def ventana_stdp_medida():
    desfases = [-60, -40, -25, -15, -8, -4, -2, 2, 4, 8, 15, 25, 40, 60]
    cambios = []
    for d in desfases:
        t = Tejido(dt=1.0, pasos_normalizacion=0)
        n = EspecNeurona(INTERNEURONA, REGION_INTEGRACION, 1.0, ParametrosLIF())
        t.anadir_red([n, n], [EspecSinapsis(0, 1, 5.0, 1.0, HEBBIANA)], {"eta_hebbiana": 1.0, "amplitud_stdp": 0.05})
        t.b["nacimiento"][:] = -MADURACION_MS     # red ya madura: se mide la regla sin el periodo de maduración
        for _ in range(10):
            a, b = (0, 1) if d > 0 else (1, 0)
            t.n["v"][a] = 0.0
            t.paso(abs(d))
            t.n["v"][b] = 0.0
            t.paso(150)
        cambios.append((t.s["peso"][0] - 5.0) / 10)
    return np.array(desfases), np.array(cambios)


def svg(potencial, corriente, dt, impulsos, tipos, desfases, cambios):
    W, H = 960, 820
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Poppins, sans-serif">',
           f'<rect width="{W}" height="{H}" fill="#fbf9ff"/>']

    def texto(x, y, s, tam=13, color="#3b3355", peso=500, ancla="start"):
        out.append(f'<text x="{x}" y="{y}" font-size="{tam}" fill="{color}" font-weight="{peso}" '
                   f'text-anchor="{ancla}">{s}</text>')

    # Panel 1
    x0, y0, w, h = 60, 50, 860, 180
    texto(x0, 34, "1 · Neurona LIF: potencial de membrana con escalones de corriente", 15, peso=600)
    vmin, vmax = -75, 25
    pts = " ".join(f"{x0 + i * w / len(potencial):.1f},{y0 + h - (v - vmin) / (vmax - vmin) * h:.1f}"
                   for i, v in enumerate(potencial))
    umbral_y = y0 + h - (-50 - vmin) / (vmax - vmin) * h
    out.append(f'<line x1="{x0}" x2="{x0 + w}" y1="{umbral_y}" y2="{umbral_y}" stroke="#e07a9a" stroke-dasharray="5 4"/>')
    texto(x0 + w - 4, umbral_y - 5, "umbral −50 mV", 11, "#e07a9a", ancla="end")
    out.append(f'<polyline points="{pts}" fill="none" stroke="#7c6bd6" stroke-width="1.4"/>')
    pts_i = " ".join(f"{x0 + i * w / len(corriente):.1f},{y0 + h + 40 - c * 1.2:.1f}" for i, c in enumerate(corriente))
    out.append(f'<polyline points="{pts_i}" fill="none" stroke="#b9aee8" stroke-width="1.5"/>')
    texto(x0, y0 + h + 58, "corriente: 12 mV (bajo el umbral: solo sube y gotea) → 24 mV (dispara en tren)", 11, "#7a7194")
    texto(x0 + w, y0 + h + 58, f"{len(potencial) * dt:.0f} ms", 11, "#7a7194", ancla="end")

    # Panel 2
    x0, y0, w, h = 60, 330, 860, 250
    texto(x0, y0 - 16, "2 · Ráster de un cerebro completo (600 ms): olor y vista de comida a la izquierda entre 200 y 450 ms",
          15, peso=600)
    pasos, n = impulsos.shape
    out.append(f'<rect x="{x0 + 200 / pasos * w}" y="{y0}" width="{250 / pasos * w}" height="{h}" fill="#efe9ff"/>')
    for k in range(n):
        ts = np.flatnonzero(impulsos[:, k])
        color = COLORES.get(int(tipos[k]), "#555")
        y = y0 + h - (k + 0.5) * h / n
        for tt in ts:
            x = x0 + tt / pasos * w
            out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{y - 1.1:.1f}" y2="{y + 1.1:.1f}" stroke="{color}" stroke-width="1.2"/>')
    leyenda = [("sensorial", 0), ("motora", 1), ("interneurona", 2), ("memoria", 3), ("necesidad", 4), ("recompensa", 5)]
    for i, (nombre, tipo) in enumerate(leyenda):
        out.append(f'<circle cx="{x0 + i * 140 + 6}" cy="{y0 + h + 20}" r="5" fill="{COLORES[tipo]}"/>')
        texto(x0 + i * 140 + 16, y0 + h + 24, nombre, 11, "#7a7194")

    # Panel 3
    x0, y0, w, h = 60, 650, 860, 140
    texto(x0, y0 - 16, "3 · Ventana STDP: cambio de peso medido por emparejamiento (puntos) y curva teórica (línea)", 15, peso=600)
    escala = max(abs(cambios).max(), 0.05)
    out.append(f'<line x1="{x0}" x2="{x0 + w}" y1="{y0 + h / 2}" y2="{y0 + h / 2}" stroke="#d8d0f0"/>')
    out.append(f'<line x1="{x0 + w / 2}" x2="{x0 + w / 2}" y1="{y0}" y2="{y0 + h}" stroke="#d8d0f0"/>')
    xs = np.linspace(-60, 60, 241)
    teo = [stdp.ventana(x, 0.05, 0.0525) for x in xs]
    pts = " ".join(f"{x0 + (x + 60) / 120 * w:.1f},{y0 + h / 2 - v / escala * h / 2 * 0.9:.1f}"
                   for x, v in zip(xs, teo) if x != 0)
    out.append(f'<polyline points="{pts}" fill="none" stroke="#b9aee8" stroke-width="1.5"/>')
    for d, c in zip(desfases, cambios):
        out.append(f'<circle cx="{x0 + (d + 60) / 120 * w:.1f}" cy="{y0 + h / 2 - c / escala * h / 2 * 0.9:.1f}" '
                   f'r="4.5" fill="{"#7c6bd6" if c > 0 else "#e07a9a"}"/>')
    texto(x0, y0 + h + 18, "−60 ms (el destino dispara antes: depresión)", 11, "#7a7194")
    texto(x0 + w, y0 + h + 18, "+60 ms (el origen dispara antes: potenciación)", 11, "#7a7194", ancla="end")
    out.append("</svg>")
    return "\n".join(out)


def main():
    potencial, corriente, dt = potencial_membrana()
    impulsos, tipos = raster_cerebro()
    desfases, cambios = ventana_stdp_medida()
    destino = RAIZ / "docs" / "img" / "fase1_motor.svg"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(svg(potencial, corriente, dt, impulsos, tipos, desfases, cambios), encoding="utf-8")
    print(f"Figura guardada en {destino.relative_to(RAIZ)}")
    print("Ventana STDP medida (Δt ms → Δw por emparejamiento):")
    for d, c in zip(desfases, cambios):
        print(f"  {d:+4d} → {c:+.4f}   (teórico {stdp.ventana(d, 0.05, 0.0525):+.4f})")


if __name__ == "__main__":
    main()
