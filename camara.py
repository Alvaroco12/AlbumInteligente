from contextlib import closing

import numpy as np
from PIL import Image

from reconocimiento import extraer_caras, reconocer_persona
# curl -X POST http://127.0.0.1:8000/api/camara/identificar \-F "archivo=@/Users/alvarocosta/Documents/Universidad/3º/IA/Proyecto IA/Imagenes/Nico.jpg"

def identificar_captura(archivo, conectar_db, cola_analisis):
    with Image.open(archivo.file) as imagen:
        caras = cola_analisis.submit(extraer_caras, imagen).result()

    resultado = {"estado": "sin_cara", "persona_id": None, "nombre": None}
    if len(caras) == 0:
        return resultado
    if len(caras) > 1:
        resultado["estado"] = "varias_caras"
        return resultado

    cara = caras[0]
    with closing(conectar_db()) as conexion:
        filas = conexion.execute("""
            SELECT caras.persona_id, caras.embedding, caras.modelo_version, personas.nombre
            FROM caras JOIN personas ON personas.id=caras.persona_id
            WHERE caras.confirmada=1 AND caras.modelo_version=?
        """, (cara["modelo_version"],)).fetchall()

    referencias = []
    for fila in filas:
        referencia = dict(fila)
        referencia["embedding"] = np.frombuffer(referencia["embedding"], dtype=np.float32)
        referencias.append(referencia)
    if not referencias:
        resultado["estado"] = "sin_referencias"
        return resultado

    persona_id = reconocer_persona(cara, referencias)
    if persona_id is None:
        resultado["estado"] = "sin_coincidencia"
        if reconocer_persona(cara, referencias, margen=0) is not None:
            resultado["estado"] = "ambigua"
        return resultado

    resultado["estado"] = "reconocida"
    resultado["persona_id"] = persona_id
    for referencia in referencias:
        if referencia["persona_id"] == persona_id:
            resultado["nombre"] = referencia["nombre"]
            break
    return resultado
