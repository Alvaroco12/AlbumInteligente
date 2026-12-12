const formulario = document.getElementById("formulario-importar");
const archivos = document.getElementById("archivos");
const botonImportar = document.getElementById("boton-importar");
const mensaje = document.getElementById("mensaje");
const errores = document.getElementById("errores");
const galeria = document.getElementById("galeria");
const resumen = document.getElementById("resumen");
let ultimoResultado = "";
let cargando = false;

async function cargarFotos() {
  if (cargando) return;
  cargando = true;
  try {
    const respuesta = await fetch("/api/fotos");
    if (!respuesta.ok) throw new Error("No se pudo cargar el álbum.");
    const fotos = await respuesta.json();
    const resultado = JSON.stringify(fotos);
    if (resultado === ultimoResultado) return;
    ultimoResultado = resultado;
    galeria.replaceChildren();
    document.getElementById("vacio").hidden = fotos.length !== 0;
    const pendientes = fotos.filter(foto => ["pendiente", "procesando"].includes(foto.estado_analisis)).length;
    resumen.textContent = `${fotos.length} fotos · ${pendientes} por analizar`;

    for (const foto of fotos) {
      const tarjeta = document.getElementById("plantilla-foto").content.cloneNode(true);
      const enlace = tarjeta.querySelector("a");
      enlace.href = `/api/fotos/${foto.id}/imagen`;
      enlace.setAttribute("aria-label", `Abrir ${foto.nombre_original} a tamaño completo en otra pestaña`);
      const imagen = document.createElement("img");
      imagen.src = `/api/fotos/${foto.id}/miniatura`;
      imagen.alt = foto.nombre_original;
      imagen.loading = "lazy";
      imagen.width = 640;
      imagen.height = 480;
      enlace.appendChild(imagen);
      tarjeta.querySelector("h3").textContent = foto.nombre_original;
      const estado = tarjeta.querySelector(".estado");
      estado.dataset.estado = foto.estado_analisis;
      const textos = {
        pendiente: "Pendiente de análisis",
        procesando: "Analizando caras…",
        completado: `Análisis completado · ${foto.numero_caras} ${foto.numero_caras === 1 ? "cara detectada" : "caras detectadas"}`,
        error: "Error de análisis"
      };
      estado.textContent = textos[foto.estado_analisis];
      const eliminar = tarjeta.querySelector(".eliminar");
      eliminar.setAttribute("aria-label", `Eliminar ${foto.nombre_original} del álbum`);
      eliminar.addEventListener("click", async () => {
        const confirmado = window.confirm(
          `¿Eliminar "${foto.nombre_original}" del álbum? Se borrarán su copia, la miniatura y las caras guardadas. El original que importaste no se modifica.`
        );
        if (!confirmado) return;
        eliminar.disabled = true;
        eliminar.textContent = "Eliminando…";
        try {
          const respuesta = await fetch(`/api/fotos/${foto.id}`, {method: "DELETE"});
          if (!respuesta.ok) {
            const error = await respuesta.json();
            throw new Error(error.detail || "No se pudo eliminar la foto.");
          }
          mensaje.textContent = `Se ha eliminado ${foto.nombre_original} del álbum.`;
          await cargarFotos();
          botonImportar.focus();
        } catch (error) {
          mensaje.textContent = error.message;
        } finally {
          eliminar.disabled = false;
          eliminar.textContent = "Eliminar";
        }
      });
      if (foto.estado_analisis === "error") {
        const detalle = tarjeta.querySelector(".error");
        detalle.hidden = false;
        detalle.textContent = foto.error_analisis;
        const boton = tarjeta.querySelector(".reintentar");
        boton.hidden = false;
        boton.setAttribute("aria-label", `Reintentar análisis de ${foto.nombre_original}`);
        boton.addEventListener("click", async () => {
          boton.disabled = true;
          try {
            const respuesta = await fetch(`/api/fotos/${foto.id}/reintentar`, {method: "POST"});
            if (!respuesta.ok) throw new Error("No se pudo reintentar el análisis.");
            await cargarFotos();
          } catch (error) {
            mensaje.textContent = error.message;
          } finally {
            boton.disabled = false;
          }
        });
      }
      galeria.appendChild(tarjeta);
    }
  } catch (error) {
    mensaje.textContent = `${error.message} Comprueba que la aplicación sigue abierta.`;
  } finally {
    cargando = false;
  }
}

formulario.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const datos = new FormData(formulario);
  botonImportar.disabled = true;
  archivos.disabled = true;
  botonImportar.textContent = "Importando…";
  mensaje.textContent = "Copiando fotos al álbum…";
  errores.replaceChildren();
  try {
    const respuesta = await fetch("/api/importar", {method: "POST", body: datos});
    if (!respuesta.ok) throw new Error("No se pudieron importar las fotos. Vuelve a intentarlo.");
    const resultado = await respuesta.json();
    mensaje.textContent = `Importadas: ${resultado.importadas}. Ya estaban en el álbum: ${resultado.duplicadas}. Errores: ${resultado.errores.length}.`;
    for (const error of resultado.errores) {
      const elemento = document.createElement("li");
      elemento.textContent = error;
      errores.appendChild(elemento);
    }
    formulario.reset();
    await cargarFotos();
  } catch (error) {
    mensaje.textContent = error.message;
  } finally {
    botonImportar.disabled = false;
    archivos.disabled = false;
    botonImportar.textContent = "Importar fotos";
  }
});

cargarFotos();
setInterval(() => {
  if (!document.hidden) cargarFotos();
}, 2000);
