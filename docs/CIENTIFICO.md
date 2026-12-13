# NeuroLife · documentación científica

Qué modelo biológico hay detrás, qué es innato y qué se aprende, qué he medido y qué no se puede afirmar. Los detalles de implementación están en [TECNICO.md](TECNICO.md).

## 1. La pregunta

¿Pueden unas criaturas con cerebros de neuronas de impulsos, sin retropropagación ni redes densas, cambiar su conducta por la experiencia? ¿Y puede la evolución darles mejores cerebros iniciales?

La prioridad del proyecto era que el aprendizaje fuera real: que los cambios de peso salgan de la actividad de las neuronas y de una señal de dopamina, y que se pueda medir si cambian algo comparando con un grupo de control.

## 2. Modelo

### 2.1 Neurona

Cada neurona es un integrador con fugas (*leaky integrate-and-fire*) con ruido de membrana, periodo refractario y adaptación (Gerstner y Kistler, 2002). La adaptación produce habituación: un estímulo que no cambia acaba provocando menos impulsos. Las neuronas de memoria tienen además una corriente lenta de tipo NMDA, que mantiene la actividad unos cientos de milisegundos después de que acabe el estímulo (Wang, 2001).

Las pruebas comprueban que la frecuencia de disparo coincide con la fórmula analítica del LIF, que el potencial decae al reposo, el refractario, la transmisión con retraso, la suma temporal y la inhibición.

### 2.2 Plasticidad

- **STDP** (Bi y Poo, 1998): si la neurona de origen dispara poco antes que la de destino, la sinapsis se refuerza; si dispara después, se debilita. Se implementa con trazas (Song, Miller y Abbott, 2000). La ventana medida en el propio motor coincide con la teórica (panel 3 de `docs/img/fase1_motor.svg`); en desfases de 8 ms o menos queda un 10 % por debajo.
- **R-STDP con trazas de elegibilidad** (Izhikevich, 2007; Frémaux y Gerstner, 2016): en las vías que llegan a las motoras y a la dopamina, la STDP no cambia el peso en el momento. Se acumula en una traza que dura de 200 a 1200 ms, y el peso solo cambia cuando llega una desviación de dopamina sobre su línea base: `Δw = η·(D − D̄)·e`. Esto resuelve el problema de la recompensa diferida: se refuerza lo que contribuyó a una acción poco antes de la recompensa. La traza está centrada (se le resta lo que daría el disparo independiente de las dos neuronas), al estilo de las reglas R-max (Florian, 2007).
- **Dopamina como error de predicción** (Schultz, 1998): lo que modula es la dopamina por encima o por debajo de su media reciente, no la dopamina absoluta. Una recompensa constante deja de enseñar.
- **Homeostasis:** normalización sináptica (Turrigiano, 2008) y plasticidad intrínseca del umbral en las motoras, para que ninguna neurona acapare la red ni se apague.

### 2.3 Qué es innato y qué es aprendido

Esta distinción es importante para no presentar como aprendido algo que está programado.

| Programado (igual para todas, no se aprende) | Innato pero heredable (viene del genoma y puede mutar) | Aprendido (cambia durante la vida) |
|---|---|---|
| La física: comer solo funciona con comida al alcance, beber solo en el agua… | Número de neuronas, umbral, τ de membrana, ruido, tasas de aprendizaje, τ de elegibilidad, densidades | Pesos de las vías moduladas (sentidos, necesidades, integración y memoria → motoras; sentidos → dopamina) |
| El sistema de valores: cuánto vale comer con hambre, beber con sed, el daño, refugiarse… (TECNICO.md, 3.3) | **Mapa innato** sensorial→motor: sesgos de peso al nacer | Pesos hebbianos de la memoria y la integración |
| La **señal apetitiva**: una pequeña recompensa por acercarse a lo que se necesita | Los **reflejos de partida** de las especies del ecosistema inicial | Umbral de las motoras (plasticidad intrínseca) |
| Qué se percibe y cómo (los 30 canales) | | |

Los reflejos de partida son sesgos de peso en el mapa innato, del estilo del reflejo de succión de un recién nacido:

- tocar comida → comer (0,6)
- tocar agua → beber (0,6)
- cansancio → descansar (0,25)
- ver a un congénere a un lado → girar hacia ese lado (0,4)
- tocar a otra criatura → aparearse (0,5)

El resto del mapa empieza en 0,1. Estos sesgos facilitan la conducta, pero no la deciden: la acción sale de la competición entre todos los grupos motores. Mutan, la evolución puede perderlos y el aprendizaje los modifica. Los dos últimos los añadí al comprobar que sin ellos casi nunca se encontraban dos adultas: en 6000 ticks, solo 5 de 3544 intentos de aparearse tenían una pareja al alcance, y no hubo ningún nacimiento en 12 días simulados.

La especie **Tabula** no tiene ninguno de estos reflejos: sirve de control.

La **señal apetitiva** sigue la forma de un *potential-based shaping* (Ng, Harada y Russell, 1999). Premia acercarse a la comida con hambre o al agua con sed, sin favorecer ninguna acción concreta, y esa forma garantiza que no cambia qué conducta es la mejor. Pero está programada: ayuda a aprender a orientarse y no se debe confundir con una motivación aprendida.

## 3. Resultados

Todos los experimentos comparan con y sin aprendizaje usando las mismas semillas: el mismo mundo, los mismos genomas, los mismos cerebros iniciales y la misma secuencia de azar. La única diferencia es si los pesos pueden cambiar. Los datos completos están en `experiments/resultados/`.

### 3.1 Banco operante: un cerebro, una tarea

`python -m experiments.banco_operante --replicas 8 --ensayos 300`

Un cerebro real de Lumis, aislado del mundo. En cada ensayo se le enciende la vista de comida a un lado y se lee su giro: girar hacia la comida da recompensa (+0,5) y girar al otro lado, castigo (−0,3). La recompensa entra solo por la dopamina.

| Bloque de 60 ensayos | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| Aciertos con aprendizaje | 0,502 | 0,534 | 0,548 | 0,566 | 0,582 |
| Aciertos sin aprendizaje | 0,488 | 0,486 | 0,496 | 0,496 | 0,498 |
| Diferencia ± error típico | +0,014 ± 0,010 | +0,048 ± 0,018 | +0,052 ± 0,013 | +0,070 ± 0,021 | +0,083 ± 0,019 |
| Réplicas a favor | 6/8 | 7/8 | 7/8 | 7/8 | 8/8 |

**Lectura:** el aprendizaje funciona. La diferencia crece de forma monótona con los ensayos y en el último bloque va a favor en las 8 réplicas. El efecto es modesto: tras 300 ensayos, el cerebro acierta el 58 % de las veces, no el 100 %. Sin aprendizaje no cambia ningún peso (Σ|Δw| = 0); con aprendizaje, Σ|Δw| ≈ 2300 de media.

### 3.2 Conducta en el mundo por experiencia

`python -m experiments.conducta --replicas 8 --ticks 8000`

Ecosistema completo, sin reproducción ni inmigración: cada criatura vive con el cerebro con el que llegó. Se mide su conducta por ventanas de 1000 ticks de experiencia. La tabla da la diferencia media con aprendizaje menos sin él ± el error típico, y entre paréntesis las réplicas a favor.

| Medida | Ventana 0 | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|---|
| Orientación hacia comida vista a un lado | −0,006 ± 0,008 (4/8) | +0,009 ± 0,008 (5/8) | +0,016 ± 0,011 (6/8) | +0,022 ± 0,019 (6/8) | −0,048 ± 0,062 (3/8) | +0,027 ± 0,020 (6/7) | +0,053 ± 0,031 (4/6) |
| P(comer \| toca comida) | +0,016 ± 0,029 (3/8) | +0,047 ± 0,045 (5/8) | −0,003 ± 0,040 (5/8) | +0,093 ± 0,062 (7/8) | −0,132 ± 0,053 (2/7) | −0,043 ± 0,051 (1/5) | — |
| P(comer o beber sin nada delante) | +0,032 ± 0,009 (7/8) | +0,033 ± 0,011 (7/8) | +0,037 ± 0,014 (7/8) | +0,017 ± 0,003 (8/8) | +0,019 ± 0,006 (7/8) | +0,024 ± 0,015 (6/8) | +0,021 ± 0,025 (5/7) |
| Consumo por 1000 ticks | −0,59 ± 0,51 (3/8) | −0,08 ± 0,50 (4/8) | +0,25 ± 1,03 (4/8) | +1,99 ± 1,20 (5/8) | +3,16 ± 1,34 (6/8) | +2,08 ± 2,27 (4/8) | +5,80 ± 3,57 (5/7) |

**Lectura:**

- **Lo único consistente es un efecto que no es una mejora:** con aprendizaje, las criaturas intentan comer o beber sin tener nada delante más a menudo, en todas las ventanas (de 7 a 8 réplicas de 8). Las acciones de consumo se recompensan mucho, así que el aprendizaje sube su tendencia general, no solo en el contexto correcto.
- **El consumo** es mayor con aprendizaje en las ventanas de más experiencia, pero con una varianza enorme, en solo 4 a 6 réplicas de 8, y con cada vez menos criaturas vivas. Parte de ese aumento se explica por los intentos más frecuentes.
- **La orientación hacia la comida** mejora poco y casi siempre dentro del error. En una versión anterior del ecosistema (con más hambre y sed, y sin edades mezcladas) llegó a +0,088 ± 0,030 en 8 de 8 réplicas en la ventana 6. Con el ecosistema actual no se repite con claridad, y por eso no lo presento como resultado.
- **Beber al tocar agua con sed** apenas tiene casos (las criaturas con sed rara vez llegan al agua), así que no se puede medir.

### 3.3 Consumo y supervivencia

`python -m experiments.aprendizaje --replicas 8 --ticks 6000`

Ecosistema completo durante 6000 ticks, sin reproducción ni inmigración. Diferencias pareadas (con aprendizaje menos sin él, 8 réplicas):

| Medida | Con aprendizaje | Sin aprendizaje | Diferencia ± error típico | Réplicas a favor |
|---|---|---|---|---|
| Vida media en el mundo (ticks) | 4250 | 4125 | +125 ± 84 | 7/8 |
| Supervivientes al final | 2,75 | 2,25 | +0,5 ± 0,9 | 4/8 (2 empates) |
| Comidas por réplica | 91,5 | 81,5 | +10 ± 12 | 5/8 |
| Bebidas por réplica | 227,8 | 223,0 | +5 ± 45 | 4/8 |

**Lectura:** la vida media es algo mayor con aprendizaje en 7 de 8 réplicas, pero la diferencia (+125 ticks, un 3 %) está dentro de 1,5 errores típicos. Comidas, bebidas y supervivientes no se distinguen del azar con 8 réplicas. No hay una mejora de la supervivencia demostrada.

### 3.4 Población y evolución

Con la configuración por defecto (16 fundadoras, mundo de 120 × 120 m) medí 12 días simulados (14 400 ticks):

- Hubo 6 nacimientos y la generación máxima fue la 1.
- Murieron 27 criaturas: 14 por deshidratación, 8 por inanición, 3 por frío y 2 por vejez.
- La población bajó de 20 a unas 6 en el primer verano y se mantuvo ahí gracias a la inmigración.

**Lectura:** el ecosistema no se sostiene solo. Las criaturas se reproducen, pero muy poco, y casi todas mueren antes de dejar descendencia. Hay selección (las que mueren antes no se reproducen), pero en 12 días hay muy pocas generaciones para medir una evolución de los genes. No afirmo que la haya.

Para llegar hasta aquí ajusté el entorno, no la conducta:

- hambre y sed un 25-30 % más lentas;
- condiciones para aparearse algo menos estrictas;
- fundadoras de edades mezcladas, que empiezan juntas por especie;
- inmigrantes que llegan ya adultas y se unen al grupo de su especie.

La experiencia de cada criatura se cuenta desde que llega al mundo, no desde su edad, así que las fundadoras mayores no cuentan como «experimentadas».

## 4. Lo que no se puede afirmar

- **Que las criaturas aprendan conductas complejas.** Lo medido es un aprendizaje operante simple en condiciones controladas, y en el mundo un efecto débil, mezclado con un sesgo hacia las acciones recompensadas.
- **Que haya conductas emergentes.** El acicalamiento, compartir comida o huir al refugio existen como acciones posibles y tienen sus consecuencias programadas. Si aparecen con más o menos frecuencia, es por la competición entre los grupos motores, pero no he medido que surjan por aprendizaje o por evolución.
- **Que haya evolución adaptativa medible** con la configuración por defecto (sección 3.4).
- **Que los resultados de MySQL sean iguales a los de SBD:** el esquema de MySQL no está probado contra un servidor real.

## 5. Limitaciones del modelo

- **Visión sin oclusión:** se ve a través de árboles y rocas.
- **Sinapsis de corriente instantánea** (salvo la corriente lenta de la memoria), sin conductancias ni dendritas.
- **Una sola neurona por canal sensorial:** no hay codificación por poblaciones.
- **Cerebros de 86 a 138 neuronas.** El enunciado pedía de 40 a 100. La parte fija ya suma 72 (30 sensoriales, 10 de necesidad, 4 dopaminérgicas, 24 motoras y 4 inhibidoras motoras) y he preferido no recortarla.
- **Tiempo neuronal comprimido:** cada tick del mundo (0,1 s de cuerpo) solo ejecuta 20 ms de cerebro, para que la simulación vaya en tiempo real.
- **Inmigración:** mantiene la población, pero introduce genomas que no vienen de la selección.

## 6. Cómo reproducirlo

Con las mismas semillas, los resultados son idénticos: dos simulaciones con la misma semilla dan exactamente la misma historia, y lo comprueban las pruebas. Las cifras de este documento salen de los JSON de `experiments/resultados/`, generados con las órdenes de cada sección. Desde la web, el Laboratorio permite repetir los experimentos con las mismas semillas o con otras y compararlos.

## Referencias

- Bi, G. y Poo, M. (1998). Synaptic modifications in cultured hippocampal neurons. *J. Neurosci.* 18(24).
- Florian, R. V. (2007). Reinforcement learning through modulation of spike-timing-dependent synaptic plasticity. *Neural Computation* 19(6).
- Frémaux, N. y Gerstner, W. (2016). Neuromodulated spike-timing-dependent plasticity, and theory of three-factor learning rules. *Front. Neural Circuits* 9.
- Gerstner, W. y Kistler, W. (2002). *Spiking Neuron Models*. Cambridge University Press.
- Izhikevich, E. M. (2007). Solving the distal reward problem through linkage of STDP and dopamine signaling. *Cerebral Cortex* 17(10).
- Ng, A., Harada, D. y Russell, S. (1999). Policy invariance under reward transformations. *ICML*.
- Schultz, W. (1998). Predictive reward signal of dopamine neurons. *J. Neurophysiol.* 80(1).
- Shen, W. et al. (2008). Dichotomous dopaminergic control of striatal synaptic plasticity. *Science* 321.
- Song, S., Miller, K. y Abbott, L. (2000). Competitive Hebbian learning through spike-timing-dependent synaptic plasticity. *Nat. Neurosci.* 3.
- Turrigiano, G. (2008). The self-tuning neuron: synaptic scaling of excitatory synapses. *Cell* 135(3).
- Wang, X.-J. (2001). Synaptic reverberation underlying mnemonic persistent activity. *Trends Neurosci.* 24(8).
