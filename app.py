import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import numpy as np
from fastapi import Body, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from PIL import Image, ImageOps, UnidentifiedImageError

import camara
import voz
from reconocimiento import (
    agrupar_caras,
    analizar_foto,
    preparar_modelo as preparar_modelo_facial,
    reconocer_persona,
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "album.sqlite3"
cola_analisis = None


def conectar_db(ruta=None):
    conexion = sqlite3.connect(ruta or DB_PATH, timeout=10)
    conexion.row_factory = sqlite3.Row
    conexion.execute("PRAGMA foreign_keys = ON")
    return conexion


def inicializar_db(ruta=None):
    ruta = ruta or DB_PATH
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    with closing(conectar_db(ruta)) as conexion:
        conexion.executescript("""
            CREATE TABLE IF NOT EXISTS fotos (
                id TEXT PRIMARY KEY NOT NULL,
                ruta TEXT NOT NULL UNIQUE,
                nombre_original TEXT NOT NULL,
                sha256 TEXT NOT NULL UNIQUE,
                estado_analisis TEXT NOT NULL DEFAULT 'pendiente'
                    CHECK (estado_analisis IN
                        ('pendiente', 'procesando', 'completado', 'error')),
                error_analisis TEXT
            );

            CREATE TABLE IF NOT EXISTS personas (
                id TEXT PRIMARY KEY NOT NULL,
                nombre TEXT NOT NULL CHECK (length(trim(nombre)) > 0)
            );

            CREATE TABLE IF NOT EXISTS caras (
                id TEXT PRIMARY KEY NOT NULL,
                foto_id TEXT NOT NULL REFERENCES fotos(id) ON DELETE CASCADE,
                persona_id TEXT REFERENCES personas(id) ON DELETE SET NULL,
                x1 REAL NOT NULL,
                y1 REAL NOT NULL,
                x2 REAL NOT NULL CHECK (x2 > x1),
                y2 REAL NOT NULL CHECK (y2 > y1),
                embedding BLOB NOT NULL,
                modelo_version TEXT NOT NULL,
                confirmada INTEGER NOT NULL DEFAULT 0 CHECK (confirmada IN (0, 1))
            );

            CREATE INDEX IF NOT EXISTS caras_foto ON caras(foto_id);
            CREATE INDEX IF NOT EXISTS caras_persona ON caras(persona_id);
        """)
        columnas = conexion.execute("PRAGMA table_info(caras)").fetchall()
        if "confirmada" not in [columna["name"] for columna in columnas]:
            with conexion:
                conexion.execute("ALTER TABLE caras ADD COLUMN confirmada INTEGER NOT NULL DEFAULT 0 CHECK (confirmada IN (0, 1))")
                conexion.execute("UPDATE caras SET confirmada=1 WHERE persona_id IS NOT NULL")


@asynccontextmanager
async def lifespan(app):
    global cola_analisis
    preparar_modelo_facial()
    voz.preparar_modelo()
    inicializar_db()
    (DATA_DIR / "fotos").mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "miniaturas").mkdir(parents=True, exist_ok=True)
    cola_analisis = ThreadPoolExecutor(max_workers=1)
    with closing(conectar_db()) as conexion:
        with conexion:
            conexion.execute("UPDATE fotos SET estado_analisis='pendiente' WHERE estado_analisis='procesando'")
        pendientes = conexion.execute("SELECT id FROM fotos WHERE estado_analisis='pendiente'").fetchall()
    for foto in pendientes:
        cola_analisis.submit(procesar_foto, foto["id"])
    try:
        yield
    finally:
        cola_analisis.shutdown(wait=True)


app = FastAPI(
    title="Álbum Inteligente", docs_url=None, redoc_url=None, lifespan=lifespan
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


@app.get("/", response_class=HTMLResponse)
def inicio(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")


@app.post("/api/camara/identificar")
def identificar_captura(archivo: UploadFile = File(...)):
    return camara.identificar_captura(archivo, conectar_db, cola_analisis)


@app.post("/api/voz/transcribir")
def transcribir_peticion(datos: dict = Body(...)):
    return {"texto": voz.transcribir(datos["audio"], datos["fs"])}


def procesar_foto(foto_id):
    with closing(conectar_db()) as conexion:
        foto = conexion.execute("SELECT * FROM fotos WHERE id=?", (foto_id,)).fetchone()
        if foto is None:
            return
        with conexion:
            conexion.execute("UPDATE fotos SET estado_analisis='procesando', error_analisis=NULL WHERE id=?", (foto_id,))
        try:
            caras = analizar_foto(DATA_DIR / foto["ruta"])
            with conexion:
                cambio = conexion.execute("UPDATE fotos SET estado_analisis='completado' WHERE id=?", (foto_id,))
                if cambio.rowcount == 0:
                    return
                conexion.execute("DELETE FROM caras WHERE foto_id=?", (foto_id,))
                filas = conexion.execute("""
                    SELECT persona_id, embedding, modelo_version FROM caras
                    WHERE persona_id IS NOT NULL AND confirmada=1
                """).fetchall()
                referencias = []
                for fila in filas:
                    referencia = dict(fila)
                    referencia["embedding"] = np.frombuffer(referencia["embedding"], dtype=np.float32)
                    referencias.append(referencia)
                asignaciones = [reconocer_persona(cara, referencias) for cara in caras]
                for i, cara in enumerate(caras):
                    persona_id = asignaciones[i]
                    if persona_id is not None and asignaciones.count(persona_id) > 1:
                        persona_id = None
                    x1, y1, x2, y2 = cara["bbox"]
                    conexion.execute(
                        """INSERT INTO caras
                           (id, foto_id, persona_id, x1, y1, x2, y2, embedding, modelo_version)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (str(uuid4()), foto_id, persona_id, x1, y1, x2, y2,
                         cara["embedding"].tobytes(), cara["modelo_version"]),
                    )
        except Exception as error:
            with conexion:
                conexion.execute(
                    "UPDATE fotos SET estado_analisis='error', error_analisis=? WHERE id=?",
                    (str(error), foto_id),
                )


@app.get("/api/fotos")
def listar_fotos():
    with closing(conectar_db()) as conexion:
        fotos = conexion.execute("""
            SELECT fotos.id, fotos.nombre_original, fotos.estado_analisis,
                   fotos.error_analisis, COUNT(caras.id) AS numero_caras,
                   COUNT(caras.id)-COUNT(caras.persona_id) AS caras_sin_nombre
            FROM fotos LEFT JOIN caras ON fotos.id=caras.foto_id
            GROUP BY fotos.id ORDER BY fotos.rowid DESC
        """).fetchall()
        personas = conexion.execute("""
            SELECT DISTINCT caras.foto_id, personas.id, personas.nombre FROM caras
            JOIN personas ON personas.id=caras.persona_id ORDER BY personas.nombre
        """).fetchall()
    resultado = []
    for fila in fotos:
        foto = dict(fila)
        foto["personas"] = [persona["nombre"] for persona in personas if persona["foto_id"] == foto["id"]]
        resultado.append(foto)
    return resultado


def buscar_fotos(persona_id, con_persona_id=None, solo=False):
    if not isinstance(persona_id, str) or not persona_id.strip():
        raise HTTPException(400, "Selecciona una persona para buscar.")
    if con_persona_id is not None and (not isinstance(con_persona_id, str) or not con_persona_id.strip()):
        raise HTTPException(400, "La segunda persona no es válida.")
    if not isinstance(solo, bool):
        raise HTTPException(400, "El campo solo debe ser verdadero o falso.")
    if solo and con_persona_id is not None:
        raise HTTPException(400, "No se puede buscar solo una persona y acompañada a la vez.")
    if persona_id == con_persona_id:
        raise HTTPException(400, "Elige dos personas distintas.")

    with closing(conectar_db()) as conexion:
        for identidad in (persona_id, con_persona_id):
            if identidad is not None:
                persona = conexion.execute("SELECT id FROM personas WHERE id=?", (identidad,)).fetchone()
                if persona is None:
                    raise HTTPException(404, "No se encuentra una de las personas.")
        consulta = """
            SELECT fotos.id FROM fotos WHERE estado_analisis='completado'
            AND EXISTS (SELECT 1 FROM caras WHERE foto_id=fotos.id AND persona_id=?)
        """
        parametros = [persona_id]
        if con_persona_id is not None:
            consulta += " AND EXISTS (SELECT 1 FROM caras WHERE foto_id=fotos.id AND persona_id=?)"
            parametros.append(con_persona_id)
        if solo:
            consulta += " AND (SELECT COUNT(*) FROM caras WHERE foto_id=fotos.id)=1"
        filas = conexion.execute(consulta, parametros).fetchall()
    identificadores = {fila["id"] for fila in filas}
    fotos = [foto for foto in listar_fotos() if foto["id"] in identificadores]
    return {"fotos": fotos, "total": len(fotos)}


@app.post("/api/buscar")
def buscar(datos: dict = Body(...)):
    return buscar_fotos(datos.get("persona_id"), datos.get("con_persona_id"), datos.get("solo", False))


@app.post("/api/importar")
def importar_fotos(archivos: list[UploadFile] = File(...)):
    resultado = {"importadas": 0, "duplicadas": 0, "errores": []}
    formatos = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
    for archivo in archivos:
        foto_id = str(uuid4())
        ruta = None
        miniatura = DATA_DIR / "miniaturas" / f"{foto_id}.jpg"
        try:
            contenido = archivo.file.read(20 * 1024 * 1024 + 1)
            if len(contenido) > 20 * 1024 * 1024:
                raise ValueError("La foto supera los 20 MB.")
            huella = hashlib.sha256(contenido).hexdigest()
            with closing(conectar_db()) as conexion:
                existente = conexion.execute("SELECT id FROM fotos WHERE sha256=?", (huella,)).fetchone()
                if existente:
                    resultado["duplicadas"] += 1
                    continue
                with Image.open(BytesIO(contenido)) as imagen:
                    if imagen.format not in formatos:
                        raise ValueError("Selecciona una imagen JPEG, PNG o WebP.")
                    extension = formatos[imagen.format]
                    vista = ImageOps.exif_transpose(imagen).convert("RGB")
                    vista.thumbnail((640, 640))
                    vista.save(miniatura, quality=85)
                ruta = DATA_DIR / "fotos" / f"{foto_id}{extension}"
                ruta.write_bytes(contenido)
                with conexion:
                    conexion.execute(
                        "INSERT INTO fotos (id, ruta, nombre_original, sha256) VALUES (?, ?, ?, ?)",
                        (foto_id, str(ruta.relative_to(DATA_DIR)), archivo.filename or "Sin nombre", huella),
                    )
            cola_analisis.submit(procesar_foto, foto_id)
            resultado["importadas"] += 1
        except (OSError, ValueError, sqlite3.IntegrityError, Image.DecompressionBombError) as error:
            if ruta is not None:
                ruta.unlink(missing_ok=True)
            miniatura.unlink(missing_ok=True)
            if isinstance(error, sqlite3.IntegrityError):
                resultado["duplicadas"] += 1
            else:
                if isinstance(error, UnidentifiedImageError):
                    detalle = "El archivo no es una imagen válida. Selecciona una foto JPEG, PNG o WebP."
                elif isinstance(error, Image.DecompressionBombError):
                    detalle = "La imagen tiene demasiados píxeles. Prueba con una versión más pequeña."
                elif isinstance(error, OSError):
                    detalle = "No se pudo leer o guardar la foto. Comprueba el archivo y el espacio disponible."
                else:
                    detalle = str(error)
                resultado["errores"].append(f"{archivo.filename}: {detalle}")
        finally:
            archivo.file.close()
    return resultado


@app.get("/api/fotos/{foto_id}/imagen")
def ver_imagen(foto_id: str):
    with closing(conectar_db()) as conexion:
        foto = conexion.execute("SELECT ruta FROM fotos WHERE id=?", (foto_id,)).fetchone()
    if foto is None or not (DATA_DIR / foto["ruta"]).is_file():
        raise HTTPException(404, "No se encuentra la foto.")
    return FileResponse(DATA_DIR / foto["ruta"])


@app.get("/api/fotos/{foto_id}/miniatura")
def ver_miniatura(foto_id: str):
    with closing(conectar_db()) as conexion:
        foto = conexion.execute("SELECT id FROM fotos WHERE id=?", (foto_id,)).fetchone()
    if foto is None:
        raise HTTPException(404, "No se encuentra la foto.")
    ruta = DATA_DIR / "miniaturas" / f"{foto_id}.jpg"
    if not ruta.is_file():
        raise HTTPException(404, "No se encuentra la miniatura.")
    return FileResponse(ruta)


@app.delete("/api/fotos/{foto_id}")
def eliminar_foto(foto_id: str):
    with closing(conectar_db()) as conexion:
        foto = conexion.execute("SELECT ruta FROM fotos WHERE id=?", (foto_id,)).fetchone()
        if foto is None:
            raise HTTPException(404, "No se encuentra la foto.")
        try:
            with conexion:
                conexion.execute("DELETE FROM fotos WHERE id=?", (foto_id,))
                (DATA_DIR / foto["ruta"]).unlink(missing_ok=True)
                (DATA_DIR / "miniaturas" / f"{foto_id}.jpg").unlink(missing_ok=True)
        except OSError:
            raise HTTPException(500, "No se pudo completar el borrado. Cierra la foto si está abierta y vuelve a intentarlo.")
    return {"eliminada": foto_id}


@app.post("/api/fotos/{foto_id}/reintentar")
def reintentar_analisis(foto_id: str):
    with closing(conectar_db()) as conexion:
        foto = conexion.execute("SELECT estado_analisis FROM fotos WHERE id=?", (foto_id,)).fetchone()
        if foto is None:
            raise HTTPException(404, "No se encuentra la foto.")
        if foto["estado_analisis"] != "error":
            raise HTTPException(409, "Solo se reintentan fotos cuyo análisis ha fallado.")
        with conexion:
            conexion.execute("UPDATE fotos SET estado_analisis='pendiente', error_analisis=NULL WHERE id=?", (foto_id,))
    cola_analisis.submit(procesar_foto, foto_id)
    return {"estado_analisis": "pendiente"}


@app.get("/api/personas")
def listar_personas():
    with closing(conectar_db()) as conexion:
        personas = conexion.execute("""
            SELECT personas.id, personas.nombre, COUNT(caras.id) AS numero_caras
            FROM personas LEFT JOIN caras ON caras.persona_id=personas.id
            GROUP BY personas.id ORDER BY personas.nombre
        """).fetchall()
    return [dict(persona) for persona in personas]


@app.get("/api/grupos")
def listar_grupos():
    with closing(conectar_db()) as conexion:
        filas = conexion.execute("""
            SELECT caras.*, fotos.nombre_original, personas.nombre
            FROM caras JOIN fotos ON fotos.id=caras.foto_id
            LEFT JOIN personas ON personas.id=caras.persona_id
            ORDER BY caras.rowid
        """).fetchall()
    sin_nombre = []
    confirmados = {}
    for fila in filas:
        cara = dict(fila)
        cara["embedding"] = np.frombuffer(cara["embedding"], dtype=np.float32)
        if cara["persona_id"] is None:
            sin_nombre.append(cara)
        else:
            persona_id = cara["persona_id"]
            if persona_id not in confirmados:
                confirmados[persona_id] = {"persona_id": persona_id, "nombre": cara["nombre"], "caras": []}
            confirmados[persona_id]["caras"].append(cara)
    propuestas = []
    for grupo in agrupar_caras(sin_nombre):
        propuestas.append({"persona_id": None, "nombre": None, "caras": grupo})
    grupos = propuestas + list(confirmados.values())
    for grupo in grupos:
        for cara in grupo["caras"]:
            del cara["embedding"]
    return grupos


@app.get("/api/caras/{cara_id}/imagen")
def ver_cara(cara_id: str):
    with closing(conectar_db()) as conexion:
        cara = conexion.execute("""
            SELECT caras.*, fotos.ruta FROM caras
            JOIN fotos ON fotos.id=caras.foto_id WHERE caras.id=?
        """, (cara_id,)).fetchone()
    if cara is None:
        raise HTTPException(404, "No se encuentra la cara.")
    try:
        with Image.open(DATA_DIR / cara["ruta"]) as original:
            imagen = ImageOps.exif_transpose(original).convert("RGB")
            x1 = max(0, int(cara["x1"]))
            y1 = max(0, int(cara["y1"]))
            x2 = min(imagen.width, int(cara["x2"]))
            y2 = min(imagen.height, int(cara["y2"]))
            if x2 <= x1 or y2 <= y1:
                raise HTTPException(400, "El recorte de la cara no es válido.")
            recorte = imagen.crop((x1, y1, x2, y2))
            recorte.thumbnail((160, 160))
            salida = BytesIO()
            recorte.save(salida, format="JPEG")
    except OSError:
        raise HTTPException(404, "No se puede abrir la foto de esta cara.")
    return Response(content=salida.getvalue(), media_type="image/jpeg")


@app.post("/api/caras/asignar")
def asignar_caras(datos: dict = Body(...)):
    cara_ids = datos.get("cara_ids", [])
    persona_id = datos.get("persona_id")
    nombre = datos.get("nombre", "")
    if not isinstance(cara_ids, list) or not cara_ids or not all(isinstance(id, str) for id in cara_ids):
        raise HTTPException(400, "Selecciona al menos una cara.")
    if not isinstance(nombre, str) or len(nombre.strip()) > 80:
        raise HTTPException(400, "El nombre debe tener como máximo 80 caracteres.")
    nombre = nombre.strip()
    if "nombre" in datos and not nombre:
        raise HTTPException(400, "Escribe el nombre de la persona.")
    if persona_id is not None and not isinstance(persona_id, str):
        raise HTTPException(400, "La persona seleccionada no es válida.")
    if persona_id is not None and nombre:
        raise HTTPException(400, "Elige una persona existente o escribe un nombre nuevo.")
    with closing(conectar_db()) as conexion:
        with conexion:
            for cara_id in cara_ids:
                cara = conexion.execute("SELECT id FROM caras WHERE id=?", (cara_id,)).fetchone()
                if cara is None:
                    raise HTTPException(404, "Una cara ya no está en el álbum. Actualiza la página.")
            if persona_id is not None:
                persona = conexion.execute("SELECT id FROM personas WHERE id=?", (persona_id,)).fetchone()
                if persona is None:
                    raise HTTPException(404, "No se encuentra la persona seleccionada.")
            elif nombre:
                persona_id = str(uuid4())
                conexion.execute("INSERT INTO personas (id, nombre) VALUES (?, ?)", (persona_id, nombre))
            for cara_id in cara_ids:
                confirmada = 1 if persona_id is not None else 0
                conexion.execute("UPDATE caras SET persona_id=?, confirmada=? WHERE id=?", (persona_id, confirmada, cara_id))
    return {"persona_id": persona_id, "caras_actualizadas": len(cara_ids)}
