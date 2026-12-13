// Estado compartido de la interfaz: lo último que ha llegado del motor.
import { emitir, recortar } from "./util.js";

export const estado = {
  resumen: null,          // /api/estado y paquetes «resumen»
  series: [],             // muestras de estadísticas (cada 50 ticks)
  eventos: [],
  mundo: null,            // último paquete «mundo» (posiciones)
  recursos: null,
  especies: {},           // identificador → especie
  seleccionada: null,     // criatura elegida (inspector, cerebro, cámara)
  ticksPorDia: 1200,
  socket: null,
};

export function anadirSeries(nuevas) {
  if (!nuevas.length) return;
  const ultimo = estado.series.length ? estado.series[estado.series.length - 1].tick : -1;
  const frescas = nuevas.filter((s) => s.tick > ultimo);
  estado.series.push(...frescas);
  recortar(estado.series, 4000);
  if (frescas.length) emitir("series", frescas);
}

export function seleccionar(id) {
  if (estado.seleccionada === id) { emitir("seleccion", id); return; }
  estado.seleccionada = id;
  if (estado.socket) estado.socket.emit("observar", { id: id || "" });
  emitir("seleccion", id);
}

export function nombreEspecie(id) {
  return estado.especies[id]?.nombre || id;
}
