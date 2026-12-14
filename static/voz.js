const botonVoz = document.getElementById("grabar-voz");
const mensajeVoz = document.getElementById("mensaje-voz");
let flujoVoz = null;
let contextoVoz = null;
let procesadorVoz = null;
let muestrasVoz = [];

function cerrarMicrofono() {
  flujoVoz?.getTracks().forEach(pista => pista.stop());
  flujoVoz = null;
  procesadorVoz?.disconnect();
  if (procesadorVoz) procesadorVoz.onaudioprocess = null;
  procesadorVoz = null;
  contextoVoz?.close();
  contextoVoz = null;
  muestrasVoz = [];
  botonVoz.textContent = "Grabar";
  botonVoz.setAttribute("aria-pressed", "false");
}

botonVoz.addEventListener("click", async () => {
  botonVoz.disabled = true;
  try {
    if (!flujoVoz) {
      const flujo = await navigator.mediaDevices.getUserMedia({audio: true});
      flujoVoz = flujo;
      if (document.hidden) return cerrarMicrofono();
      contextoVoz = new AudioContext();
      procesadorVoz = contextoVoz.createScriptProcessor(4096, 1, 1);
      procesadorVoz.onaudioprocess = evento => muestrasVoz.push(...evento.inputBuffer.getChannelData(0));
      contextoVoz.createMediaStreamSource(flujo).connect(procesadorVoz);
      procesadorVoz.connect(contextoVoz.destination);
      await contextoVoz.resume();
      if (flujoVoz !== flujo) return;
      botonVoz.textContent = "Terminar";
      botonVoz.setAttribute("aria-pressed", "true");
      mensajeVoz.textContent = "Grabando… Pulsa Terminar.";
    } else {
      const audio = muestrasVoz;
      const fs = contextoVoz.sampleRate;
      cerrarMicrofono();
      mensajeVoz.textContent = "Transcribiendo…";
      if (!audio.length) throw new Error();
      const respuesta = await fetch("/api/voz/transcribir", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({audio, fs})
      });
      if (!respuesta.ok) throw new Error();
      const resultado = await respuesta.json();
      if (!resultado.texto?.trim()) throw new Error();
      consultaTexto.value = resultado.texto;
      consultaTexto.focus();
      mensajeVoz.textContent = "Corrige el texto si hace falta y pulsa Buscar.";
    }
  } catch {
    cerrarMicrofono();
    mensajeVoz.textContent = "No se pudo grabar o transcribir. Comprueba el permiso del micrófono o escribe la petición.";
  } finally {
    botonVoz.disabled = false;
  }
});

window.addEventListener("pagehide", cerrarMicrofono);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    cerrarMicrofono();
    mensajeVoz.textContent = "";
  }
});
