const abrirCamara = document.getElementById("abrir-camara");
const panelCamara = document.getElementById("panel-camara");
const videoCamara = document.getElementById("video-camara");
const capturarCamara = document.getElementById("capturar-camara");
const mensajeCamara = document.getElementById("mensaje-camara");
let esperandoPermiso = false;

function detenerCamara() {
  if (videoCamara.srcObject) {
    for (const pista of videoCamara.srcObject.getTracks()) pista.stop();
  }
  videoCamara.srcObject = null;
  panelCamara.hidden = true;
  abrirCamara.setAttribute("aria-expanded", "false");
  capturarCamara.disabled = true;
  abrirCamara.disabled = esperandoPermiso;
}

abrirCamara.addEventListener("click", async () => {
  if (!navigator.mediaDevices?.getUserMedia) {
    mensajeCamara.textContent = "La cámara no está disponible. Usa la selección manual o abre la aplicación en localhost o HTTPS.";
    return;
  }
  abrirCamara.disabled = true;
  esperandoPermiso = true;
  panelCamara.hidden = false;
  abrirCamara.setAttribute("aria-expanded", "true");
  mensajeCamara.textContent = "Esperando permiso para abrir la cámara…";
  document.getElementById("cancelar-camara").focus();
  try {
    const flujo = await navigator.mediaDevices.getUserMedia({video: {facingMode: "user", width: {ideal: 640}}, audio: false});
    if (panelCamara.hidden) {
      for (const pista of flujo.getTracks()) pista.stop();
      return;
    }
    videoCamara.srcObject = flujo;
    await videoCamara.play();
    if (panelCamara.hidden) return;
    capturarCamara.disabled = false;
    mensajeCamara.textContent = "Cuando estés preparado, pulsa Capturar e identificar.";
  } catch (error) {
    if (panelCamara.hidden) return;
    detenerCamara();
    abrirCamara.disabled = false;
    mensajeCamara.textContent = "No se pudo abrir la cámara. Comprueba el permiso y que esté disponible, o usa la selección manual.";
    abrirCamara.focus();
  } finally {
    esperandoPermiso = false;
    if (panelCamara.hidden) abrirCamara.disabled = false;
  }
});

document.getElementById("cancelar-camara").addEventListener("click", () => {
  detenerCamara();
  mensajeCamara.textContent = "Cámara cerrada. Puedes seleccionar el usuario manualmente.";
  document.getElementById("usuario-activo").focus();
});

capturarCamara.addEventListener("click", async () => {
  capturarCamara.disabled = true;
  try {
    const lienzo = document.createElement("canvas");
    lienzo.width = videoCamara.videoWidth;
    lienzo.height = videoCamara.videoHeight;
    lienzo.getContext("2d").drawImage(videoCamara, 0, 0);
    detenerCamara();
    abrirCamara.disabled = true;
    mensajeCamara.textContent = "Identificando…";
    const imagen = await new Promise(resolve => lienzo.toBlob(resolve, "image/jpeg"));
    if (!imagen) throw new Error("No se pudo capturar la imagen. Vuelve a intentarlo.");
    const datos = new FormData();
    datos.append("archivo", imagen, "captura.jpg");
    const respuesta = await fetch("/api/camara/identificar", {method: "POST", body: datos});
    if (!respuesta.ok) throw new Error("No se pudo identificar la captura. Vuelve a intentarlo o selecciona el usuario manualmente.");
    const resultado = await respuesta.json();
    if (resultado.estado === "reconocida" && !establecerUsuarioActivo(resultado.persona_id)) {
      throw new Error("Esa persona ya no está disponible en el álbum.");
    }
    const mensajes = {
      reconocida: "",
      sin_cara: "No se detectó una cara. Vuelve a intentarlo con buena luz.",
      varias_caras: "Aparecen varias caras. Debe haber una sola persona delante de la cámara.",
      sin_referencias: "No hay referencias confirmadas compatibles. Identifica primero a las personas del álbum.",
      sin_coincidencia: "No se encontró una coincidencia. Puedes reintentar o seleccionar el usuario manualmente.",
      ambigua: "La coincidencia no es clara. Puedes reintentar o seleccionar el usuario manualmente."
    };
    mensajeCamara.textContent = mensajes[resultado.estado] ?? "No se pudo identificar a la persona.";
  } catch (error) {
    detenerCamara();
    mensajeCamara.textContent = error.message;
  } finally {
    abrirCamara.disabled = false;
    abrirCamara.focus();
  }
});

window.addEventListener("pagehide", detenerCamara);
document.addEventListener("visibilitychange", () => {
  if (document.hidden && !panelCamara.hidden) {
    detenerCamara();
    mensajeCamara.textContent = "Cámara cerrada al salir de la pestaña.";
  }
});

const menuUsuario = document.getElementById("menu-usuario");
menuUsuario.addEventListener("toggle", () => {
  if (!menuUsuario.open) detenerCamara();
});
document.addEventListener("click", evento => {
  if (!menuUsuario.contains(evento.target)) menuUsuario.open = false;
});
document.addEventListener("keydown", evento => {
  if (evento.key === "Escape" && menuUsuario.open) {
    menuUsuario.open = false;
    document.getElementById("circulo-usuario").focus();
  }
});
