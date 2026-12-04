# System Access

Sistema de control de acceso por reconocimiento facial. La interfaz Angular captura imágenes de la cámara para registrar personas y comprobar si coinciden con una identidad registrada. El backend procesa las capturas con InsightFace y compara los vectores faciales almacenados en MongoDB. El repositorio también incluye un kiosco web y herramientas para consultar la galería facial con FAISS desde un equipo local.

## Arranque inicial

La ruta de desarrollo usa **MongoDB y FastAPI en Docker** y **Angular en la máquina local**. La cámara la abre el navegador, de modo que esta ruta sirve también en Windows sin asignar `/dev/video0` a un contenedor.

### Requisitos

- Docker con el motor en ejecución y Docker Compose v2. En Windows, usa Docker Desktop con contenedores Linux.
- Node.js 24 y npm para Angular 20. El proyecto incluye `frontend/package-lock.json`.
- Cámara web, permiso de cámara en el navegador y acceso a Internet para descargar imágenes, dependencias y modelos durante la primera instalación.
- Puertos locales disponibles `4200`, `8001` y `27017`.

Los comandos están escritos para PowerShell. En Linux o macOS, usa `npm` y `npx` donde los ejemplos indican `npm.cmd` y `npx.cmd`.

### 1. Preparar y arrancar la API

Desde la raíz del repositorio:

```powershell
docker compose -f infra/docker-compose.yml config --quiet
docker compose -f infra/docker-compose.yml up -d mongo
docker compose -f infra/docker-compose.yml build backend
```

El Dockerfile requiere `backend/.env`, incluido en el repositorio con valores de desarrollo. Compose configura la conexión a MongoDB dentro de la red de Docker. Revisa [la configuración de Compose](infra/docker-compose.yml) antes de cambiar estos valores.

El backend necesita los modelos **`buffalo_l`** en `~/.insightface/models/buffalo_l`. Si la carpeta todavía no contiene los modelos `.onnx`, descárgalos una vez con la imagen recién construida. El contenedor de descarga escribe en la caché del usuario, que el servicio monta después en modo de solo lectura.

```powershell
$modelCache = Join-Path $HOME '.insightface'
New-Item -ItemType Directory -Force -Path $modelCache | Out-Null
docker compose -f infra/docker-compose.yml run --rm --no-deps --volume "${modelCache}:/model-cache" --entrypoint python backend -c "from insightface.app import FaceAnalysis; FaceAnalysis(name='buffalo_l', root='/model-cache', providers=['CPUExecutionProvider'])"
```

Inicia el backend y comprueba que responda desde el host:

```powershell
docker compose -f infra/docker-compose.yml up -d backend
docker compose -f infra/docker-compose.yml logs --tail=80 mongo backend
Invoke-RestMethod http://localhost:8001/health
Invoke-RestMethod http://localhost:8001/api/
```

`/health` debe responder con `{"ok":true}`. La consulta a `/api/` lista usuarios y comprueba también el acceso a MongoDB. En una base nueva la lista está vacía. La documentación interactiva está en [Swagger UI](http://localhost:8001/docs).

### 2. Arrancar Angular

En otra terminal, desde la raíz:

```powershell
Set-Location frontend
npm.cmd ci
npx.cmd ng serve --host localhost --port 4200
```

Abre [http://localhost:4200](http://localhost:4200) y concede permiso de cámara. Angular llama directamente a `http://localhost:8001/api` según la URL definida en [environment.ts](frontend/src/environments/environment.ts). La cámara requiere `localhost` o un sitio servido por HTTPS.

### 3. Probar el flujo completo

1. Espera a que la interfaz indique **Cámara activa**.
2. Pulsa **Registrar**, parpadea durante la captura y completa el formulario con el nombre y la edad de la persona que autorizó la prueba.
3. Pulsa **Verificar**. La pantalla informa si hay coincidencia con una persona registrada. El resultado depende de la captura y del umbral configurado.
4. Consulta `http://localhost:8001/api/` para comprobar que se creó el registro.

Para detener el entorno, interrumpe Angular con `Ctrl+C` y ejecuta desde la raíz:

```powershell
docker compose -f infra/docker-compose.yml down
```

MongoDB conserva los datos en el volumen `mongo_data` entre arranques. El script [init-mongo.js](infra/init-mongo.js) crea `users` y `embeddings` al inicializar un volumen vacío.

## Arquitectura y flujos

| Componente | Ubicación | Función | Puerto publicado |
| --- | --- | --- | --- |
| Frontend | [`frontend/`](frontend/) | Angular 20, Angular Material y TypeScript. Captura la cámara y presenta el registro y la identificación. | `4200` |
| Backend | [`backend/`](backend/) | FastAPI en Python 3.11, OpenCV, InsightFace y ONNX Runtime. Gestiona usuarios, reconocimiento y distribución de la galería. | `8001` en el host, `8000` dentro del contenedor |
| Base de datos | [`infra/`](infra/) | MongoDB 6.0 y configuración de Docker Compose. | `27017` |
| Kiosco web | [`edge/kiosk/`](edge/kiosk/) | FastAPI y Jinja2. Usa la cámara del navegador y consulta un índice FAISS en memoria. Su integración está incompleta. | `8000`, si se ejecuta |
| Herramientas edge | [`edge/src/`](edge/src/) | Descarga de galería, construcción de índice FAISS y reconocimiento desde una cámara local. | Sin puerto propio |

### Registro e identificación

- **Registro.** Angular captura 30 fotogramas JPEG y envía `name`, `age` y los archivos `photos` en un formulario multipart. El backend requiere al menos 20 fotogramas, evalúa la prueba de vida y busca duplicados. Si acepta el registro, persiste una persona en `users` y un vector facial en `embeddings`. El flujo web asigna `status: active` y `consent_signed: true` automáticamente.
- **Identificación (1:N).** La interfaz envía fotogramas en campos `photo0`, `photo1`, etc. El backend compara el vector de la captura con los de usuarios activos que tienen el consentimiento marcado y devuelve la mejor coincidencia según la similitud coseno. El backend incluye una ruta alternativa de extracción a partir de un solo fotograma cuando falla la prueba de vida, de modo que una coincidencia no acredita por sí sola que esta prueba se superó.
- **Verificación de identidad (1:1).** La API también permite comparar un vector con los embeddings asociados a un único `user_id`.
- **Galería edge.** El backend genera en memoria un archivo `.npz` con `embeddings` y `user_ids`, filtrados por estado y consentimiento. Lo firma con Ed25519 y entrega sus metadatos o el archivo. El agente de sincronización verifica la firma con la clave pública recibida en la misma respuesta. El kiosco carga la galería en memoria y el agente de línea de comandos puede persistir un índice HNSW y su mapa de IDs.
- **Eventos.** La API permite guardar eventos en `access_events`. La pantalla principal aún carece de integración con el historial y el resultado de identificar un rostro no registra automáticamente un evento en esa colección.

## API principal

URL base local `http://localhost:8001`. Consulta `/docs` u `/openapi.json` para los esquemas publicados por FastAPI.

| Método y ruta | Uso |
| --- | --- |
| `GET /health` | Comprueba que el proceso de la API responde. |
| `GET /api/` | Lista usuarios y permite comprobar el acceso a MongoDB. |
| `POST /api/register` | Registra una persona desde una captura multipart. |
| `POST /api/identify` | Busca una identidad a partir de una captura multipart. |
| `GET /api/by-employee/{employee_id}` | Busca por código de empleado. |
| `PATCH`, `DELETE /api/{user_id}` | Actualizan o eliminan un usuario. |
| `GET`, `POST /admin/users` | Listan y crean usuarios por la API administrativa. |
| `GET`, `PATCH`, `DELETE /admin/users/{user_id}` | Consultan, actualizan o eliminan un usuario por ID. |
| `POST /enroll` | Recibe un `user_id` y un vector `float32` en `embedding_b64u`, junto con sus datos de dimensión y versión. |
| `POST /verify/user/{user_id}` | Compara un vector con los embeddings del usuario indicado. |
| `POST /events` | Recibe un evento `match`, `no_match` o `spoof_detected`. |
| `GET /gallery/signed-bundle` | Devuelve los metadatos de la galería. Requiere `X-API-Key`. |
| `GET /gallery/download` | Descarga la galería con las cabeceras `X-Bundle-Signature` y `X-Public-Key`. Requiere `X-API-Key`. |

El mismo router de usuarios también está montado sin el prefijo `/api`. Los formularios de registro e identificación se leen directamente del cuerpo de la petición, por lo que la tabla documenta campos que pueden no aparecer en Swagger.

## Configuración

| Variable o archivo | Uso |
| --- | --- |
| `MONGO_URI`, `MONGO_DB_NAME` | Conexión a MongoDB y nombre de la base. Compose usa el host interno `mongo` y la base `access_mongo`. |
| `FACE_CTX_ID` | Contexto usado al preparar InsightFace. Compose arranca con `-1` para CPU. |
| `VERIFY_THRESHOLD` | Umbral de similitud para identificación y detección de duplicados en el backend. Valor predeterminado `0.35`. |
| `PAD_THRESHOLD`, `PAD_REGISTER_THRESHOLD`, `PAD_CNN_ONNX` | Parámetros de detección de ataques de presentación y ruta opcional al modelo ONNX. |
| `API_KEY` | Clave del backend para las rutas de galería. El cliente debe enviar el mismo valor en `X-API-Key`. |
| `SIGNING_DIR`, `BUNDLE_NAME` | Directorio de la pareja de claves Ed25519 y nombre de la galería descargable. Para conservar la identidad de firma entre recreaciones de un contenedor, configura un directorio persistente y escribible. |
| `API_URL`, `THRESHOLD`, `CAMERA_ID` | URL base del backend, umbral y cámara del cliente edge. Desde el host, `API_URL=http://localhost:8001`, sin `/api`. |
| `BUNDLE_PATH`, `INDEX_PATH`, `MAP_PATH` | Rutas locales de la galería, el índice y el mapa de identificadores del agente edge. |
| [`environment.ts`](frontend/src/environments/environment.ts), [`proxy.conf.json`](frontend/src/proxy.conf.json) | URL usada por Angular y destino del proxy de desarrollo para peticiones relativas a `/api`. El Compose actual no inyecta `API_URL` en la configuración compilada de Angular. |

Compose da prioridad a las variables declaradas en `environment` del servicio respecto de `backend/.env`. Si cambias el puerto del backend, actualiza la URL de Angular y la del proxy cuando corresponda.

## Herramientas edge

Los scripts principales son [`sync_agent.py`](edge/src/sync_agent.py), [`build_faiss_from_bundle.py`](edge/src/build_faiss_from_bundle.py) y [`run_edge.py`](edge/src/run_edge.py). Para descargar una galería, primero registra al menos un usuario activo con el consentimiento marcado y configura `API_KEY` con el valor del backend.

Ejemplo en PowerShell con Python 3.11, desde la raíz. Usa nombres separados para los archivos generados durante la prueba.

```powershell
Set-Location edge
py -3.11 -m venv .venv-local
$edgePython = '.\.venv-local\Scripts\python.exe'
& $edgePython -m pip install requests PyNaCl numpy faiss-cpu
$env:API_URL = 'http://localhost:8001'
$env:API_KEY = '<valor de API_KEY del backend>'
$env:BUNDLE_PATH = './gallery-local.npz'
$env:INDEX_PATH = './gallery-local.index'
$env:MAP_PATH = './ids-local.json'
& $edgePython src/sync_agent.py
& $edgePython src/build_faiss_from_bundle.py
```

El agente de cámara requiere además OpenCV, InsightFace, ONNX Runtime, Loguru y la caché `buffalo_l`. Utiliza los archivos indicados por `INDEX_PATH` y `MAP_PATH`. El `Makefile` está escrito para Bash y el `.env.edge` contiene una línea que GNU Make rechaza. Invocar los scripts directamente evita ese bloqueo para la sincronización y la construcción del índice. Para usar el flujo completo quedan por corregir las líneas residuales `REQ` en `edge/requirements.txt` y `PY` al final de `run_edge.py`.

## Pruebas y diagnóstico

Desde [`frontend/`](frontend/), `npm.cmd run build` genera el build en `dist/` y `npm.cmd test -- --watch=false --browsers=ChromeHeadless` ejecuta las pruebas unitarias con Karma y Chrome instalado.

| Síntoma | Qué revisar |
| --- | --- |
| Docker no responde | Confirma que el motor esté iniciado con `docker info`. |
| La API no arranca o falla al cargar el modelo | Revisa `docker compose -f infra/docker-compose.yml logs backend` y confirma que los modelos `.onnx` se encuentren en la caché montada. |
| Docker marca el backend como `unhealthy` | El chequeo del Compose actual apunta a `8001` dentro del contenedor, donde Uvicorn escucha en `8000`. El Dockerfile tampoco instala `curl`. Prueba `/health` desde el host. |
| `/health` responde y `/api/` falla | Revisa los logs de MongoDB, el puerto `27017` y la conexión configurada en `MONGO_URI`. |
| El navegador no abre la cámara | Usa `localhost` o HTTPS, revisa los permisos de cámara y cierra aplicaciones que la estén usando. |
| La galería responde `401` o está vacía | Comprueba la clave y que exista un embedding asociado a un usuario activo con `consent_signed: true`. |
| Falla `docker compose up` para toda la pila | Sigue el arranque por servicios. El frontend contenedorizado pide `/dev/video0`. El kiosco apunta al puerto interno incorrecto del backend, importa código fuera de su contexto de construcción y llama rutas de usuario que el backend no expone con ese prefijo. |

La aplicación está en fase de desarrollo. Antes de exponerla a una red externa o usar datos biométricos reales, hace falta proteger las rutas administrativas y MongoDB, reemplazar las credenciales y claves de desarrollo y definir cómo se obtiene y registra el consentimiento. La interfaz principal se puede probar con datos autorizados en un entorno local.
