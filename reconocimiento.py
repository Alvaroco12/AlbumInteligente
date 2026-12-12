import sys
from pathlib import Path

import numpy as np
import torch
from facenet_pytorch import MTCNN, InceptionResnetV1
from PIL import Image, ImageOps

RUTA_MODELO = Path(__file__).resolve().parent / "data/modelos/facenet-vggface2.pt"
URL_MODELO = "https://github.com/timesler/facenet-pytorch/releases/download/v2.2.9/20180402-114759-vggface2.pt"
MODELO_VERSION = "facenet-vggface2-2.6.0"

detector = None
modelo = None


def preparar_modelo():
    if not RUTA_MODELO.exists():
        RUTA_MODELO.parent.mkdir(parents=True, exist_ok=True)
        torch.hub.download_url_to_file(URL_MODELO, str(RUTA_MODELO))


def cargar_modelos():
    global detector, modelo
    if modelo is not None:
        return
    if not RUTA_MODELO.exists():
        raise FileNotFoundError("Ejecuta primero: python reconocimiento.py --preparar-modelo")

    torch.set_num_threads(2)
    detector = MTCNN(image_size=160, margin=0, post_process=True,
                     keep_all=True, device="cpu")
    red = InceptionResnetV1(classify=True, num_classes=8631)
    red.load_state_dict(torch.load(RUTA_MODELO, map_location="cpu", weights_only=True))
    red.classify = False
    modelo = red.eval()


def extraer_caras(imagen): #recibe una imagen y devuelve la información de las caras detectadas
    cargar_modelos()
    imagen = ImageOps.exif_transpose(imagen).convert("RGB")
    if min(imagen.size) < 20: #comprobacion para imagenes muy pequeñas
        return []

    with torch.no_grad(): #desactiva el cálculo para entrenamiento
        cajas, probabilidades = detector.detect(imagen)
        if cajas is None:
            return []
        recortes = detector.extract(imagen, cajas, save_path=None)
        vectores = modelo(recortes).numpy() #aqui se consiguen los embeddings de las caras

    caras = []
    for i in range(len(cajas)):
        caras.append({
            "bbox": cajas[i].tolist(),
            "confianza_deteccion": float(probabilidades[i]),
            "embedding": vectores[i],
            "modelo_version": MODELO_VERSION,
        })
    return caras


def analizar_foto(ruta):
    with Image.open(ruta) as imagen:
        return extraer_caras(imagen)


def distancia_facial(vector_a, vector_b): #compara embeddings
    return float(np.linalg.norm(vector_a - vector_b))


if __name__ == "__main__":
    if "--preparar-modelo" in sys.argv:
        preparar_modelo()
        cargar_modelos()
        print("Modelo preparado")
    else:
        for ruta in sys.argv[1:]:
            caras = analizar_foto(ruta)
            print(f"{ruta}: {len(caras)} caras detectadas")
