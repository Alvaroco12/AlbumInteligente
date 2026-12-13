import sys
import wave
from pathlib import Path

import numpy as np
import torch
import torchaudio

RUTA_MODELO = Path(__file__).resolve().parent / "data/modelos/wav2vec2_voxpopuli_base_10k_asr_es.pt"
URL_MODELO = "https://download.pytorch.org/torchaudio/models/wav2vec2_voxpopuli_base_10k_asr_es.pt"
bundle = torchaudio.pipelines.VOXPOPULI_ASR_BASE_10K_ES
modelo = None


def preparar_modelo():
    if not RUTA_MODELO.is_file():
        RUTA_MODELO.parent.mkdir(parents=True, exist_ok=True)
        torch.hub.download_url_to_file(URL_MODELO, str(RUTA_MODELO))


def transcribir(audio, fs):
    global modelo
    if modelo is None:
        if not RUTA_MODELO.is_file():
            raise FileNotFoundError(RUTA_MODELO)
        modelo = bundle.get_model(dl_kwargs={
            "model_dir": str(RUTA_MODELO.parent), "weights_only": True,
        }).cpu()
    entrada = torch.from_numpy(np.asarray(audio, dtype=np.float32)).unsqueeze(0)
    if fs != bundle.sample_rate:
        entrada = torchaudio.functional.resample(entrada, fs, bundle.sample_rate)
    with torch.inference_mode():
        logits, _ = modelo(entrada)

    indices = torch.unique_consecutive(logits[0].argmax(dim=-1)).tolist()
    etiquetas = bundle.get_labels()
    texto = "".join(etiquetas[i] for i in indices if i != 0)
    return " ".join(texto.replace("|", " ").split())


def transcribir_archivo(archivo):
    with wave.open(archivo, "rb") as wav:
        fs = wav.getframerate()
        audio = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
    audio = audio.astype(np.float32) / 32768
    return {"texto": transcribir(audio, fs)}


if __name__ == "__main__":
    with open(sys.argv[1], "rb") as archivo:
        print(transcribir_archivo(archivo)["texto"])
