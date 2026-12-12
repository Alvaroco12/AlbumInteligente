# Álbum Inteligente

Aplicación web local en español para la asignatura de Inteligencia Artificial.

## Estado actual

Solo está implementado el arranque y una página inicial informativa.
No hay importación, persistencia SQLite, reconocimiento, búsqueda, cámara ni voz todavía.
No se cargan modelos ni se solicita acceso a dispositivos.

## Ejecutar

Desde la raíz del repositorio, con Python 3.10 o superior:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

En Windows, activa el entorno con `.venv\Scripts\activate`.
Abre http://127.0.0.1:8000. Para detener la aplicación, pulsa Ctrl+C.
La instalación de dependencias requiere conexión; este arranque no utiliza recursos externos.

## Estructura

- `app.py`: arranque web; alojará álbum, persistencia y búsqueda.
- `reconocimiento.py`: reservado para detección, embeddings y coincidencias locales.
- `voz.py`: reservado para la parte de Alberto.
- `templates/index.html`: página inicial.
- `static/app.js` y `static/estilos.css`: interacción y estilos.
- `data/`: futura ubicación de fotos, SQLite y modelos; ignorada por Git.
  Git no conserva carpetas vacías; se creará cuando sea necesaria.

## Reparto y contrato acordado (pendiente de implementar)

Álvaro implementa álbum y búsqueda. Nico implementará cámara en su chat;
Alberto implementará voz en el suyo. Las prácticas originales no se modifican.

La cámara entregará un `persona_id` para establecer el usuario activo en la sesión.
Habrá selección manual como alternativa. Texto y voz usarán `POST /api/buscar`:

```json
{
  "persona_id": "id-del-usuario-activo",
  "con_persona_id": null,
  "solo": false
}
```

`con_persona_id` es opcional: permite buscar fotos donde aparezcan ambas personas.
Con `solo: true`, solo se devolverán fotos con exactamente una cara detectada,
asociada al usuario activo. Cualquier otra cara detectada las excluye, aunque
no tenga nombre. No puede excluirse una cara que el detector haya omitido.
Combinar `solo: true` con una segunda persona se rechazará.
Las búsquedas consultarán asociaciones guardadas sin reanalizar imágenes.
El análisis de cada foto comenzará automáticamente al importarla.
