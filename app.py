import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from PIL import Image, ImageOps, UnidentifiedImageError

from reconocimiento import analizar_foto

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
                modelo_version TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS caras_foto ON caras(foto_id);
            CREATE INDEX IF NOT EXISTS caras_persona ON caras(persona_id);
        """)


@asynccontextmanager
async def lifespan(app):
    global cola_analisis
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
                for cara in caras:
                    x1, y1, x2, y2 = cara["bbox"]
                    conexion.execute(
                        """INSERT INTO caras
                           (id, foto_id, x1, y1, x2, y2, embedding, modelo_version)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (str(uuid4()), foto_id, x1, y1, x2, y2,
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
                   fotos.error_analisis, COUNT(caras.id) AS numero_caras
            FROM fotos LEFT JOIN caras ON fotos.id=caras.foto_id
            GROUP BY fotos.id ORDER BY fotos.rowid DESC
        """).fetchall()
    return [dict(foto) for foto in fotos]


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
