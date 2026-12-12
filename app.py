import sqlite3
from contextlib import asynccontextmanager, closing
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "album.sqlite3"


def conectar_db(ruta=DB_PATH):
    conexion = sqlite3.connect(ruta)
    conexion.row_factory = sqlite3.Row
    conexion.execute("PRAGMA foreign_keys = ON")
    return conexion


def inicializar_db(ruta=DB_PATH):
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
    inicializar_db()
    yield


app = FastAPI(
    title="Álbum Inteligente", docs_url=None, redoc_url=None, lifespan=lifespan
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


@app.get("/", response_class=HTMLResponse)
def inicio(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")
