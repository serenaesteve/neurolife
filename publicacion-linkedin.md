# NeuroLife · publicación de LinkedIn

**Enlace:** https://neurolife.serenaesteve.com

**Antes de grabar:** NeuroLife abierto con mi cuenta, en Mundo y con la tarjeta de bienvenida ya cerrada. Si nadie mira, el mundo se pausa al minuto, así que lo abro un poco antes para que las criaturas estén en marcha.

**Qué enseño en el vídeo (unos 30 segundos):**
1. En Mundo toco una criatura → se abre su ficha con su hambre, su sed y lo que está haciendo; pulso «Cerebro»
2. En Cerebro se ven sus neuronas disparando; toco una → su potencial sube hasta el umbral y dispara; pongo el mundo a ×0,25 para seguir los impulsos
3. Voy a Genealogía → el árbol por generaciones; toco una cría y se ve de quién viene y qué heredó

---

**a) Introducción**

Os presento NeuroLife, un invernadero de criaturas artificiales que viven, buscan comida, se reproducen y aprenden con un cerebro hecho de neuronas que funcionan como las de verdad. Cuando oímos «inteligencia artificial» casi siempre pensamos en ChatGPT o en redes neuronales que se entrenan con millones de datos y luego ya no cambian. Pero un cerebro real no funciona así: sus neuronas se comunican con impulsos eléctricos y van aprendiendo mientras viven. Yo quería ver qué pasa si le das a una criatura un cerebro así y la dejas suelta en un mundo.

**b) La solución**

En NeuroLife hay un pequeño valle en 3D con lagos, árboles, frutas, día y noche y estaciones. Cada criatura tiene un cerebro propio de unas cien neuronas que reciben lo que ve, huele y toca, y también su hambre, su sed o su cansancio, y deciden si avanza, gira, come, bebe o descansa. Puedes tocar cualquier criatura y ver su cerebro en directo: cada neurona acumulando carga hasta que dispara, y cómo se van reforzando las conexiones que le sirven. Cuando dos criaturas tienen crías, estas heredan los genes de los padres con pequeñas mutaciones, y en el árbol genealógico se ve cómo cambia cada especie de una generación a otra.

También tiene un laboratorio donde cambias las condiciones (frío, sequía, más o menos comida, más mutaciones o el aprendizaje apagado) y lanzas experimentos repetidos para comparar resultados. Me importaba mucho ser honesta: comer, beber o acercarse a las de su especie lo traen de serie como reflejos, y en la web se dice así. Lo que aprenden lo he medido con experimentos, y aprenden de verdad, aunque de forma modesta. No he querido venderlo como más de lo que es.

**c) Especificaciones tecnológicas**

El motor está hecho en Python con NumPy y es todo mío: no hay redes neuronales clásicas, ni entrenamiento previo, ni ninguna IA externa. Las neuronas siguen un modelo que usa la neurociencia, en el que se cargan poco a poco, disparan al pasar un umbral y se descargan. Aprenden con dos reglas reales del cerebro. La primera es la STDP: si una neurona dispara justo antes que otra, la conexión entre las dos se refuerza. La segunda es la dopamina, que funciona como un premio cuando la criatura come o bebe y fija lo que acaba de hacer.

El servidor usa Flask y Socket.IO para enviar lo que pasa en tiempo real, el mundo se dibuja con Three.js y las gráficas con Chart.js. Todo se guarda en SBD, mi propio motor de bases de datos, por lotes y nunca impulso a impulso, para no frenar la simulación. La interfaz tiene mi estilo de siempre, redondo, pastel y con efecto cristal, y esta vez un logo nuevo: una neurona que echa un brote.

**d) Cierre**

NeuroLife es para quien tenga curiosidad por cómo aprende un cerebro, para clases de biología o de inteligencia artificial, o para trastear con la evolución y ver qué pasa. Es el proyecto con el que más he aprendido, sobre todo a medir antes de decir que algo funciona.

#VidaArtificial #Neurociencia #InteligenciaArtificial #Python #Simulación #DesarrolloWeb #DAM
