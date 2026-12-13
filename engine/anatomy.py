"""Anatomía común a todas las criaturas: qué sienten (canales) y qué pueden hacer (acciones).

El orden de estas listas es el orden de las neuronas sensoriales y de los grupos motores, y el de
las filas y columnas del mapa innato del genoma. No cambiarlo sin migrar los genomas guardados.
"""

CANALES = [
    # Vista: tres sectores del campo visual (izquierda, centro, derecha). Intensidad = cercanía.
    "vista·comida·izq", "vista·comida·centro", "vista·comida·der",
    "vista·agua·izq", "vista·agua·centro", "vista·agua·der",
    "vista·congénere·izq", "vista·congénere·der",
    "vista·extraño·izq", "vista·extraño·der",
    "vista·obstáculo·izq", "vista·obstáculo·centro", "vista·obstáculo·der",
    # Olfato: dos «narinas» a los lados de la cabeza para la comida (gradiente) y señales químicas.
    "olfato·comida·izq", "olfato·comida·der",
    "olfato·humedad",
    "olfato·depredador",
    "olfato·congénere",
    "olfato·alarma",
    # Tacto
    "tacto·colisión", "tacto·comida", "tacto·agua", "tacto·criatura",
    # Sensaciones internas (interocepción)
    "hambre", "sed", "cansancio", "dolor", "frío", "calor", "salud·baja",
]

ACCIONES = ["avanzar", "girar·izq", "girar·der", "comer", "beber", "descansar", "aparearse", "interactuar"]

# Acciones que ocupan el turno (no se puede andar mientras se come, se bebe…)
ACCIONES_DISCRETAS = ["comer", "beber", "descansar", "aparearse", "interactuar"]

# Región de supervivencia: cada necesidad recibe estas sensaciones internas (cableado fijo)
NECESIDADES = {
    "hambre": ["hambre"],
    "sed": ["sed"],
    "cansancio": ["cansancio"],
    "peligro": ["dolor", "olfato·depredador", "olfato·alarma"],
    "temperatura": ["frío", "calor"],
}

INDICE_CANAL = {c: i for i, c in enumerate(CANALES)}
INDICE_ACCION = {a: i for i, a in enumerate(ACCIONES)}

ETAPAS = ["cría", "juvenil", "adulta", "anciana"]
