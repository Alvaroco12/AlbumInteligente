# Álbum Inteligente

Aplicación web local para importar fotos, detectar y agrupar caras, asignarles nombres y buscar imágenes por texto o voz. También permite identificar al usuario mediante la cámara. Las fotos y el audio se procesan en el ordenador.

## Modelos

- **Caras:** MTCNN para detectar rostros e InceptionResnetV1 preentrenado con VGGFace2 para obtener embeddings y compararlos.
- **Voz:** Wav2Vec2 VoxPopuli ASR Base 10K en español para transcribir solicitudes.

## Ejecutar

Instala las dependencias con `python -m pip install -r requirements.txt` y arranca con:

```sh
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Abre http://127.0.0.1:8000. Los modelos locales se guardan en `data/modelos/`; los datos de `data/` no se suben a Git.
