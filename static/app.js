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
      const personasFoto = tarjeta.querySelector(".personas-foto");
      if (foto.estado_analisis === "completado" && foto.numero_caras > 0) {
        personasFoto.hidden = false;
        personasFoto.textContent = foto.personas.length ? `Personas: ${foto.personas.join(", ")}.` : "Sin personas identificadas.";
        if (foto.caras_sin_nombre > 0) personasFoto.textContent += ` Caras por revisar: ${foto.caras_sin_nombre}.`;
      }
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
    if (ultimaBusqueda) ejecutarBusqueda(ultimaBusqueda, false);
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
  if (!document.hidden) {
    cargarFotos();
    cargarRevision();
  }
}, 2000);

const gruposCaras = document.getElementById("grupos-caras");
const mensajePersonas = document.getElementById("mensaje-personas");
let ultimaRevision = "";
let revisando = false;
let guardando = false;
let abrirPersona = null;

function carasSeleccionadas(album) {
  return Array.from(album.querySelectorAll('input[name="cara"]:checked')).map(casilla => casilla.value);
}

function actualizarSeleccion(album) {
  const cantidad = carasSeleccionadas(album).length;
  album.querySelector(".seleccion-caras").textContent = `${cantidad} caras seleccionadas. El nombre se aplicará a esta selección.`;
  album.querySelector(".guardar-nombre").disabled = cantidad === 0 || guardando;
  album.querySelector(".quitar-nombre").disabled = cantidad === 0 || guardando;
  const total = album.querySelectorAll('input[name="cara"]').length;
  album.querySelector(".seleccionar-grupo").textContent = cantidad === total ? "Desmarcar todas" : "Seleccionar todas";
}

async function guardarAsignacion(album, datos) {
  if (guardando) return;
  guardando = true;
  actualizarSeleccion(album);
  try {
    const respuesta = await fetch("/api/caras/asignar", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(datos)
    });
    const resultado = await respuesta.json();
    if (!respuesta.ok) throw new Error(resultado.detail || "No se pudo guardar el nombre.");
    mensajePersonas.textContent = "Cambios guardados.";
    abrirPersona = resultado.persona_id;
    ultimaRevision = "";
    guardando = false;
    await cargarRevision();
    await cargarFotos();
    const abierto = gruposCaras.querySelector('.album-persona[open] .portada-persona');
    if (abierto) abierto.focus();
  } catch (error) {
    mensajePersonas.textContent = error.message;
  } finally {
    guardando = false;
    if (album.isConnected) actualizarSeleccion(album);
  }
}

async function cargarRevision() {
  if (revisando || guardando) return;
  revisando = true;
  try {
    const respuestaGrupos = await fetch("/api/grupos");
    const respuestaPersonas = await fetch("/api/personas");
    if (!respuestaGrupos.ok || !respuestaPersonas.ok) throw new Error("No se pudieron cargar las personas.");
    const grupos = await respuestaGrupos.json();
    const personas = await respuestaPersonas.json();
    actualizarUsuarios(personas);
    const resultado = JSON.stringify([grupos, personas]);
    if (resultado === ultimaRevision) return;

    const estados = {};
    for (const album of gruposCaras.querySelectorAll(".album-persona")) {
      estados[album.dataset.clave] = {
        abierto: album.open,
        revision: album.querySelector(".revision-caras").open,
        nombre: album.querySelector(".nombre-persona").value,
        seleccionadas: carasSeleccionadas(album)
      };
    }
    gruposCaras.replaceChildren();
    document.getElementById("sin-caras").hidden = grupos.length !== 0;
    const ordenados = grupos.filter(grupo => grupo.persona_id).concat(grupos.filter(grupo => !grupo.persona_id));
    let sinNombre = 0;
    for (const grupo of ordenados) {
      if (!grupo.persona_id && sinNombre === 0) {
        const titulo = document.createElement("h3");
        titulo.textContent = "Personas sin nombre";
        titulo.className = "titulo-sin-nombre";
        gruposCaras.appendChild(titulo);
      }
      if (!grupo.persona_id) sinNombre++;
      const titulo = grupo.persona_id ? grupo.nombre : `Persona sin nombre ${sinNombre}`;
      const clave = grupo.persona_id || grupo.caras[0].id;
      const anterior = estados[clave];
      const tarjeta = document.getElementById("plantilla-grupo").content.cloneNode(true);
      const album = tarjeta.querySelector(".album-persona");
      album.dataset.clave = clave;
      album.open = Boolean(anterior?.abierto || (grupo.persona_id && grupo.persona_id === abrirPersona));
      const portada = album.querySelector(".portada-persona");
      album.querySelector(".nombre-album").textContent = titulo;
      const referencia = grupo.caras.find(cara => cara.confirmada) || grupo.caras[0];
      const retrato = document.createElement("img");
      retrato.src = `/api/caras/${referencia.id}/imagen`;
      retrato.alt = "";
      retrato.width = 72;
      retrato.height = 72;
      retrato.loading = "lazy";
      portada.prepend(retrato);
      album.querySelector(".tipo-grupo").textContent = grupo.persona_id
        ? "Fotos en las que aparece esta persona. Puedes revisar y corregir sus caras."
        : "Grupo propuesto: revisa las caras antes de ponerle nombre. Si escribes un nombre existente, se unirán a esa persona.";
      const nombre = album.querySelector(".nombre-persona");
      nombre.id = `nombre-${clave}`;
      nombre.value = anterior ? anterior.nombre : (grupo.nombre || "");
      album.querySelector(".formulario-nombre label").htmlFor = nombre.id;
      album.querySelector(".guardar-nombre").setAttribute("aria-label", `Guardar nombre de ${titulo}`);
      album.querySelector(".revision-caras").open = Boolean(anterior?.revision);
      if (grupo.persona_id) {
        album.querySelector(".contenido-album").insertBefore(
          album.querySelector(".fotos-persona"), album.querySelector(".formulario-nombre")
        );
      }
      const recortes = album.querySelector(".recortes");
      const fotosIncluidas = [];
      for (let j = 0; j < grupo.caras.length; j++) {
        const cara = grupo.caras[j];
        const elemento = document.getElementById("plantilla-cara").content.cloneNode(true);
        const casilla = elemento.querySelector("input");
        casilla.value = cara.id;
        casilla.checked = anterior ? anterior.seleccionadas.includes(cara.id) : true;
        casilla.setAttribute("aria-label", `Incluir cara ${j + 1} de ${titulo}, foto ${cara.nombre_original}`);
        casilla.addEventListener("change", () => actualizarSeleccion(album));
        const imagen = document.createElement("img");
        imagen.src = `/api/caras/${cara.id}/imagen`;
        imagen.alt = `Cara detectada en ${cara.nombre_original}`;
        imagen.loading = "lazy";
        elemento.querySelector("label").insertBefore(imagen, elemento.querySelector(".nombre-foto"));
        elemento.querySelector(".nombre-foto").textContent = cara.nombre_original;
        elemento.querySelector(".origen-asignacion").textContent = cara.persona_id
          ? (cara.confirmada ? "Confirmada por ti" : "Asignada automáticamente")
          : "Pendiente de revisión";
        elemento.querySelector("a").href = `/api/fotos/${cara.foto_id}/imagen`;
        recortes.appendChild(elemento);
        if (!fotosIncluidas.includes(cara.foto_id)) {
          fotosIncluidas.push(cara.foto_id);
          const foto = document.getElementById("plantilla-foto-persona").content.cloneNode(true);
          const enlace = foto.querySelector("a");
          enlace.href = `/api/fotos/${cara.foto_id}/imagen`;
          enlace.setAttribute("aria-label", `Abrir ${cara.nombre_original} en otra pestaña`);
          const miniatura = document.createElement("img");
          miniatura.src = `/api/fotos/${cara.foto_id}/miniatura`;
          miniatura.alt = cara.nombre_original;
          miniatura.loading = "lazy";
          enlace.appendChild(miniatura);
          foto.querySelector("figcaption").textContent = cara.nombre_original;
          album.querySelector(".fotos-persona").appendChild(foto);
        }
      }
      album.querySelector(".seleccionar-grupo").addEventListener("click", () => {
        const casillas = recortes.querySelectorAll("input");
        const todas = Array.from(casillas).every(casilla => casilla.checked);
        for (const casilla of casillas) casilla.checked = !todas;
        actualizarSeleccion(album);
      });
      album.querySelector(".formulario-nombre").addEventListener("submit", (evento) => {
        evento.preventDefault();
        const texto = nombre.value.trim();
        if (!texto) {
          mensajePersonas.textContent = "Escribe el nombre de la persona.";
          nombre.focus();
          return;
        }
        const datos = {cara_ids: carasSeleccionadas(album)};
        const existentes = personas.filter(persona => persona.nombre.localeCompare(texto, "es", {sensitivity: "base"}) === 0);
        if (grupo.persona_id && texto === grupo.nombre) datos.persona_id = grupo.persona_id;
        else if (existentes.length === 1) datos.persona_id = existentes[0].id;
        else if (existentes.length > 1) {
          mensajePersonas.textContent = "Hay varias personas con ese nombre. Usa un nombre que permita distinguirlas.";
          return;
        } else datos.nombre = texto;
        guardarAsignacion(album, datos);
      });
      const quitar = album.querySelector(".quitar-nombre");
      quitar.hidden = !grupo.persona_id;
      quitar.addEventListener("click", () => guardarAsignacion(album, {cara_ids: carasSeleccionadas(album), persona_id: null}));
      actualizarSeleccion(album);
      gruposCaras.appendChild(tarjeta);
    }
    abrirPersona = null;
    ultimaRevision = resultado;
  } catch (error) {
    mensajePersonas.textContent = error.message;
  } finally {
    revisando = false;
  }
}

cargarRevision();

const usuarioSelector = document.getElementById("usuario-activo");
const consultaTexto = document.getElementById("consulta");
const botonBuscar = document.getElementById("boton-buscar");
const mensajeBusqueda = document.getElementById("mensaje-busqueda");
const resultadosBusqueda = document.getElementById("resultados-busqueda");
let usuarioActivo = sessionStorage.getItem("usuario-activo") || "";
let personasDisponibles = [];
let opcionesUsuarios = "";
let ultimaBusqueda = null;
let numeroBusqueda = 0;

function normalizarTexto(texto) {
  return texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
    .replace(/[¿?¡!.,]/g, "").trim().replace(/\s+/g, " ");
}

function actualizarUsuarios(personas) {
  personasDisponibles = personas;
  const disponibles = personas.filter(persona => persona.numero_caras > 0);
  const opciones = JSON.stringify(disponibles.map(persona => [persona.id, persona.nombre]));
  if (opciones === opcionesUsuarios) return;
  usuarioSelector.replaceChildren();
  const vacia = document.createElement("option");
  vacia.value = "";
  vacia.textContent = "Sin seleccionar";
  usuarioSelector.appendChild(vacia);
  for (const persona of disponibles) {
    const opcion = document.createElement("option");
    opcion.value = persona.id;
    opcion.textContent = persona.nombre;
    usuarioSelector.appendChild(opcion);
  }
  if (usuarioActivo && !disponibles.some(persona => persona.id === usuarioActivo)) establecerUsuarioActivo("");
  usuarioSelector.value = usuarioActivo;
  opcionesUsuarios = opciones;
}

function establecerUsuarioActivo(personaId) {
  if (personaId && !personasDisponibles.some(persona => persona.id === personaId && persona.numero_caras > 0)) {
    mensajeBusqueda.textContent = "No se encuentra esa persona en el álbum.";
    return false;
  }
  usuarioActivo = personaId || "";
  usuarioSelector.value = usuarioActivo;
  if (usuarioActivo) sessionStorage.setItem("usuario-activo", usuarioActivo);
  else sessionStorage.removeItem("usuario-activo");
  if (ultimaBusqueda) buscarTexto();
  return true;
}

function resolverPersona(nombre) {
  const texto = normalizarTexto(nombre);
  if (["yo", "mis fotos", "fotos mias"].includes(texto)) {
    const activa = personasDisponibles.find(persona => persona.id === usuarioActivo);
    if (!activa) throw new Error("Selecciona primero el usuario activo para buscar «yo».");
    return activa;
  }
  let candidatas = personasDisponibles.filter(persona => normalizarTexto(persona.nombre) === texto);
  if (candidatas.length > 1) {
    const conCaras = candidatas.filter(persona => persona.numero_caras > 0);
    if (conCaras.length === 1) candidatas = conCaras;
  }
  if (candidatas.length === 0) throw new Error(`No hay una persona registrada con el nombre «${nombre}».`);
  if (candidatas.length > 1) throw new Error("Hay varias personas con ese nombre. Diferencia sus nombres antes de buscar.");
  return candidatas[0];
}

function interpretarBusqueda(texto) {
  let frase = normalizarTexto(texto);
  if (frase === "fotos donde salga yo") frase = "yo";
  for (const inicio of ["muestrame fotos de ", "muestra fotos de ", "busca fotos de ", "ver fotos de ", "fotos de "]) {
    if (frase.startsWith(inicio)) {
      frase = frase.slice(inicio.length);
      break;
    }
  }
  const solo = frase.startsWith("solo ");
  if (solo) frase = frase.slice(5);
  const partes = frase.split(" con ");
  if (!frase || partes.length > 2) throw new Error("Escribe un nombre, «yo», «yo con otra persona» o «solo yo».");
  const principal = resolverPersona(partes[0]);
  const segunda = partes.length === 2 ? resolverPersona(partes[1]) : null;
  let descripcion = `de ${principal.nombre}`;
  if (segunda) descripcion += ` con ${segunda.nombre}`;
  if (solo) descripcion = `solo de ${principal.nombre}, sin otras caras detectadas`;
  return {
    datos: {persona_id: principal.id, con_persona_id: segunda ? segunda.id : null, solo},
    descripcion
  };
}

async function ejecutarBusqueda(consulta, mostrarCarga = true) {
  const numero = ++numeroBusqueda;
  botonBuscar.disabled = true;
  if (mostrarCarga) {
    mensajeBusqueda.textContent = "Buscando fotos…";
    resultadosBusqueda.replaceChildren();
  }
  try {
    const respuesta = await fetch("/api/buscar", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(consulta.datos)
    });
    const resultado = await respuesta.json();
    if (numero !== numeroBusqueda) return;
    if (!respuesta.ok) throw new Error(resultado.detail || "No se pudo realizar la búsqueda.");
    resultadosBusqueda.replaceChildren();
    for (const foto of resultado.fotos) {
      const tarjeta = document.getElementById("plantilla-foto-persona").content.cloneNode(true);
      const enlace = tarjeta.querySelector("a");
      enlace.href = `/api/fotos/${foto.id}/imagen`;
      enlace.setAttribute("aria-label", `Abrir ${foto.nombre_original} en otra pestaña`);
      const imagen = document.createElement("img");
      imagen.src = `/api/fotos/${foto.id}/miniatura`;
      imagen.alt = foto.nombre_original;
      imagen.loading = "lazy";
      enlace.appendChild(imagen);
      tarjeta.querySelector("figcaption").textContent = foto.nombre_original;
      resultadosBusqueda.appendChild(tarjeta);
    }
    mensajeBusqueda.textContent = resultado.total === 0
      ? `No hay fotos ${consulta.descripcion}.`
      : `${resultado.total} ${resultado.total === 1 ? "foto" : "fotos"} ${consulta.descripcion}.`;
    ultimaBusqueda = consulta;
  } catch (error) {
    if (numero !== numeroBusqueda) return;
    resultadosBusqueda.replaceChildren();
    mensajeBusqueda.textContent = error instanceof TypeError
      ? "No se pudo conectar con la aplicación. Comprueba que sigue abierta."
      : error.message;
    ultimaBusqueda = null;
  } finally {
    if (numero === numeroBusqueda) botonBuscar.disabled = false;
  }
}

function buscarTexto() {
  try {
    const consulta = interpretarBusqueda(consultaTexto.value);
    ultimaBusqueda = consulta;
    ejecutarBusqueda(consulta);
  } catch (error) {
    numeroBusqueda++;
    ultimaBusqueda = null;
    botonBuscar.disabled = false;
    resultadosBusqueda.replaceChildren();
    mensajeBusqueda.textContent = error.message;
  }
}

usuarioSelector.addEventListener("change", () => establecerUsuarioActivo(usuarioSelector.value));
document.getElementById("formulario-busqueda").addEventListener("submit", evento => {
  evento.preventDefault();
  buscarTexto();
});
document.getElementById("limpiar-busqueda").addEventListener("click", () => {
  numeroBusqueda++;
  ultimaBusqueda = null;
  botonBuscar.disabled = false;
  consultaTexto.value = "";
  resultadosBusqueda.replaceChildren();
  mensajeBusqueda.textContent = "";
  consultaTexto.focus();
});
