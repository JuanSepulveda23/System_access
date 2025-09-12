(() => {
  const API_BASE = window.API_BASE || 'http://127.0.0.1:8000';

  let video, canvas, statusEl, btnVerify, btnGoRegister, regPanel, nameInput, ageInput, btnRegister, btnCancel;

  function qs(id){ return document.getElementById(id); }

  function setButtonsEnabled(enabled) {
    [btnVerify, btnGoRegister, btnRegister, btnCancel].forEach(b => {
      if (!b) return;
      b.disabled = !enabled;
      b.style.opacity = enabled ? '1' : '0.6';
      b.style.pointerEvents = enabled ? 'auto' : 'none';
    });
  }

  async function initCam() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false
      });
      video.srcObject = stream;
      statusEl.textContent = 'Inicializando cámara…';
      setButtonsEnabled(false);

      const t0 = Date.now();
      while ((!video.videoWidth || !video.videoHeight) && Date.now() - t0 < 3000) {
        await new Promise(r => setTimeout(r, 100));
      }
      if (!video.videoWidth) {
        statusEl.textContent = 'No se pudieron obtener dimensiones de cámara. Revisa permisos.';
      } else {
        statusEl.textContent = 'Cámara lista.';
        setButtonsEnabled(true);
      }
    } catch (e) {
      console.error('getUserMedia error', e);
      statusEl.textContent = 'No se pudo acceder a la cámara. Revisa permisos del navegador.';
    }
  }

  function frameBlob() {
    const w = video.videoWidth, h = video.videoHeight;
    if (!w || !h) return null;
    canvas.width = w; canvas.height = h;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(video, 0, 0, w, h);
    return new Promise(r => canvas.toBlob(r, 'image/jpeg', 0.9));
  }

  function showRegPanel(show) {
    regPanel.style.display = show ? 'block' : 'none';
    regPanel.setAttribute('aria-hidden', show ? 'false' : 'true');
  }

  async function registerFace() {
    const name = nameInput.value.trim();
    const age = ageInput.value.trim();
    if (!name || !age) {
      statusEl.textContent = 'Escribe un nombre y una edad.';
      console.error("Error: El nombre o la edad no fueron proporcionados");
      return;
    }

    statusEl.textContent = 'Registrando…';
    const blob = await frameBlob();
    if (!blob) {
      statusEl.textContent = 'Un momento porfavor.....';
      console.error("Error: No se pudo obtener la imagen de la cámara");
      return;
    }

    const fd = new FormData();
    fd.append('file', blob, 'frame.jpg');
    fd.append('name', name);
    fd.append('age', age);

    try {
      const res = await fetch(`${API_BASE}/users/register`, { method: 'POST', body: fd });
      if (!res.ok) {
        console.error(`Error al registrar usuario: ${res.status} ${res.statusText}`);
        const errorText = await res.text();
        console.error(`Error detallado: ${errorText}`);
        statusEl.textContent = 'Error de registro: ' + errorText;
        return;
      }
      const data = await res.json();
      if (data.ok) {
        statusEl.innerHTML = `Registrado ✅ ${data.name}, ${data.age} años`;
      } else {
        statusEl.textContent = 'Registro fallido: ' + data.error;
        console.error(`Error en el backend: ${data.error}`);
      }
    } catch (error) {
      console.error('Error al registrar', error);
      statusEl.textContent = 'Error de red.';
    }
  }

  async function identify() {
    showRegPanel(false)
    statusEl.textContent = 'Verificando…';
    const blob = await frameBlob();
    if (!blob) {
      statusEl.textContent = 'Cámara no lista (espera 1–2s).';
      console.error("Error: No se pudo obtener la imagen de la cámara");
      return;
    }
    const fd = new FormData();
    fd.append('photo0', blob, 'frame.jpg');

    try {
      const res = await fetch(`${API_BASE}/users/identify`, { method: 'POST', body: fd });
      if (!res.ok) {
        console.error(`Error al verificar usuario: ${res.status} ${res.statusText}`);
        const errorText = await res.text();
        console.error(`Error detallado: ${errorText}`);
        statusEl.textContent = 'Error de verificación: ' + errorText;
        return;
      }
      const data = await res.json();
      if (data.ok && data.match) {
        statusEl.innerHTML = `<span class="ok">MATCH ✅</span> ${data.name} — score=${data.score.toFixed(3)}`;
      } else {
        statusEl.innerHTML = `<span class="fail">NO MATCH ❌</span>`;
        console.error("Error: No se encontró coincidencia");
      }
    } catch (error) {
      console.error('Error de red al verificar', error);
      statusEl.textContent = 'Error de red.';
    }
  }

  function bind() {
    video = qs('video');
    canvas = qs('canvas');
    statusEl = qs('status');
    btnVerify = qs('btnVerify');
    btnGoRegister = qs('btnGoRegister');
    regPanel = qs('regPanel');
    nameInput = qs('nameInput');
    ageInput = qs('ageInput');
    btnRegister = qs('btnRegister');
    btnCancel = qs('btnCancel');

    setButtonsEnabled(false);
    btnVerify.addEventListener('click', identify);
    btnGoRegister.addEventListener('click', () => {
      nameInput.value = '';
      ageInput.value = '';
      statusEl.textContent = 'Completa nombre y edad, luego “Guardar y registrar”.';
      showRegPanel(true);
    });
    btnCancel.addEventListener('click', () => {
      showRegPanel(false);
      statusEl.textContent = 'Registro cancelado.';
    });
    btnRegister.addEventListener('click', registerFace);
  }

  window.addEventListener('DOMContentLoaded', () => {
    bind();
    initCam();
  });
})();
