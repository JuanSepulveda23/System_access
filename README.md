# System Access

Sistema de control de acceso por reconocimiento facial. La interfaz Angular captura imágenes de la cámara para registrar personas y comprobar si coinciden con una identidad registrada. El backend procesa las capturas con InsightFace y compara los vectores faciales almacenados en MongoDB. El repositorio también incluye un kiosco web y herramientas para consultar la galería facial con FAISS desde un equipo local.

- [Arranque inicial](#arranque-inicial)
- [API principal](#api-principal)
- [Documentación técnica](#documentación-técnica)
- [Configuración](#configuración)
- [Herramientas edge](#herramientas-edge)
- [Pruebas y diagnóstico](#pruebas-y-diagnóstico)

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

El backend necesita los modelos **`buffalo_l`** en `~/.insightface/models/buffalo_l`. Si la carpeta todavía no existe o está vacía, descarga la distribución oficial y extrae los archivos ONNX en esa ruta. Docker monta la caché del usuario en modo de solo lectura.

```powershell
$modelDirectory = Join-Path $HOME '.insightface/models/buffalo_l'
$modelArchive = Join-Path ([System.IO.Path]::GetTempPath()) 'system-access-buffalo_l.zip'
curl.exe --fail --location --output $modelArchive https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip
if ($LASTEXITCODE -ne 0) { throw 'Falló la descarga de buffalo_l' }
Expand-Archive -LiteralPath $modelArchive -DestinationPath $modelDirectory
Get-ChildItem -LiteralPath $modelDirectory -Filter '*.onnx' -Name
```

La carpeta debe contener `det_10g.onnx`, `w600k_r50.onnx`, `1k3d68.onnx`, `2d106det.onnx` y `genderage.onnx`. En Linux o macOS, los equivalentes para este paso son `curl -fL` y `unzip -d`.

Inicia el backend y comprueba que responda desde el host:

```powershell
docker compose -f infra/docker-compose.yml up -d backend
docker compose -f infra/docker-compose.yml logs --tail=80 mongo backend
Invoke-RestMethod http://localhost:8001/health
Invoke-RestMethod http://localhost:8001/api/
```

`/health` debe responder con `{"ok":true}`. La consulta a `/api/` lista usuarios y comprueba también el acceso a MongoDB. En una base nueva la lista está vacía. Si la API responde y Docker indica `unhealthy`, consulta el [chequeo de salud del contenedor](#chequeo-de-salud-del-contenedor). La documentación interactiva está en [Swagger UI](http://localhost:8001/docs).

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
| `POST /api/auto` | Crea un registro de usuario sin generar su embedding. Tiene limitaciones de compatibilidad de identificadores. |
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

## Documentación técnica

### Componentes y ciclo de una captura

```mermaid
sequenceDiagram
    actor Persona
    participant UI as Angular y cámara web
    participant API as FastAPI
    participant Modelo as OpenCV e InsightFace
    participant DB as MongoDB
    Persona->>UI: Registrar o Verificar
    UI->>UI: Capturar fotogramas JPEG
    UI->>API: Enviar formulario multipart
    API->>Modelo: Decodificar, evaluar la captura y extraer el vector
    Modelo-->>API: Vector facial y resultado de prueba de vida
    API->>DB: Consultar embeddings y usuarios elegibles
    alt Registro nuevo aceptado
        API->>DB: Insertar usuario y embedding
    end
    API-->>UI: Resultado en JSON
    UI-->>Persona: Mostrar el resultado
```

- [`WebcamCaptureComponent`](frontend/src/app/components/webcam-capture/webcam-capture.component.ts) abre el `MediaStream`, dibuja cada fotograma en un `canvas` y lo convierte en un `Blob` JPEG. Hace 30 intentos de captura separados por una espera de 50 ms y completa la ráfaga con la última imagen si obtuvo menos de 30. El diálogo de registro recoge el nombre y la edad después de capturar.
- [`RegisterDialogComponent`](frontend/src/app/register-dialog/register-dialog.component.ts) requiere nombre y una edad entre 18 y 100 en la interfaz. La ruta web del backend comprueba que la edad se pueda convertir en un entero cuando se envía, pero carece de esa validación de rango.
- [`ApiService`](frontend/src/app/api.service.ts) arma el `FormData` y realiza las solicitudes. El componente presenta el resultado por medio de notificaciones de Angular Material y libera las pistas de la cámara al destruirse.
- [`app.py`](backend/src/app.py) carga la configuración, registra los routers y expone la API con FastAPI. La capa principal de persistencia está en [`services/mongo.py`](backend/src/services/mongo.py), que reutiliza un `MongoClient` por proceso. Los modelos SQL en [`legacy_models/`](infra/backend/legacy_models/) corresponden a una implementación anterior. El arranque documentado usa MongoDB.
- [`routes/verify.py`](backend/src/routes/verify.py) prepara InsightFace al importar el módulo y concentra la detección, la prueba de vida y la verificación 1:1. [`routes/users.py`](backend/src/routes/users.py) conecta esa lógica con el registro y la identificación web.

### Procesamiento biométrico

1. OpenCV decodifica los fotogramas recibidos e InsightFace con `buffalo_l` detecta los rostros. Para cada fotograma, el backend selecciona el rostro con el recuadro de mayor área.
2. La evaluación de captura combina señales de puntos faciales y del movimiento entre fotogramas con un puntaje PAD (*Presentation Attack Detection*). El puntaje PAD usa una heurística de textura y puede combinarla con la salida de una CNN ONNX si el modelo configurado carga correctamente. La evaluación también devuelve una alerta de posible imagen plana.
3. La ruta normal extrae el embedding del último rostro seleccionado y lo normaliza con norma L2. Los flujos de registro e identificación deciden por separado cómo tratar una alerta o un fallo en la evaluación. Algunas salidas de error de `liveness_antispoof()` devuelven tres valores donde los llamadores del backend esperan cuatro. En esos casos, la API puede responder `500` en lugar de un rechazo biométrico estructurado.
4. El backend calcula la similitud como el producto punto de dos vectores normalizados. El umbral para la búsqueda 1:N y la detección de duplicados es `VERIFY_THRESHOLD`. En 1:1 el cliente puede especificar `threshold` en el cuerpo JSON. El puntaje es una medida de similitud entre vectores, no una probabilidad.

La búsqueda 1:N y la detección de duplicados recorren la colección `embeddings` y consultan cada usuario por ID. El coste aumenta con el tamaño de la galería. La verificación 1:1 limita la búsqueda a los embeddings asociados al ID solicitado. FAISS se usa en edge, fuera del flujo Angular → FastAPI → MongoDB.

### Modelo de datos y consistencia

| Colección | Campos principales | Escritura y relaciones |
| --- | --- | --- |
| `users` | `_id`, `employee_id`, `name`, `age`, `status`, `consent_signed`, `created_at`, `updated_at` | El registro web guarda `_id` y `employee_id` como cadenas UUID. `employee_id` se usa para la búsqueda por código de empleado. |
| `embeddings` | `_id`, `user_id`, `vector`, `vector_bytes`, `dim`, `version`, `created_at` | `user_id` referencia `users._id`. Un usuario puede tener varios vectores. Los lectores prueban primero `vector` y recurren a `vector_bytes` si falta la lista. |
| `access_events` | `_id`, `user_id`, `timestamp`, `result`, `score`, `device_id` | El endpoint `/events` genera el ID y la hora UTC al guardar. El usuario, el puntaje y el dispositivo son opcionales. |

Los fotogramas web se procesan durante la solicitud. El registro persiste los datos de la persona y su vector, sin guardar los JPEG en MongoDB. Los embeddings habituales de `buffalo_l` tienen 512 valores `float32`, equivalentes a 2048 bytes antes de codificarlos. `embedding_b64u` representa los bytes en Base64 URL-safe, con o sin relleno al recibirlos. La codificación no cifra el vector.

El registro inserta primero el usuario y después el embedding. La eliminación borra el usuario y después los embeddings que coinciden con su ID. Ambas son operaciones separadas sin transacción, de modo que un fallo intermedio puede dejar datos parciales. `init-mongo.js` no crea índices adicionales para `employee_id` o `embeddings.user_id`. Las comprobaciones de duplicados en la aplicación tampoco garantizan unicidad bajo solicitudes concurrentes.

Los flujos de creación de usuarios manejan diferentes tipos de identificador. `/api/register` guarda UUID como cadenas, `/api/auto` usa UUID binario y `POST /admin/users` deja que MongoDB asigne un `ObjectId`. Las consultas por ID de los routers de usuarios, administración y verificación usan cadenas. `/enroll` recibe un objeto `UUID` mediante Pydantic y lo usa directamente en MongoDB. Estas diferencias pueden provocar búsquedas sin resultado o errores de codificación BSON. Para probar la captura web de punta a punta, usa el flujo de registro de Angular.

### Contratos de integración

| Operación | Petición | Interpretación de la respuesta |
| --- | --- | --- |
| Registrar | `POST /api/register`, `multipart/form-data`. Campo `name`, campo `age` si se incluye y al menos 20 archivos bajo el mismo nombre `photos`. | Un registro aceptado devuelve `200` con `ok`, `user_id`, `name` y `age`. Un rostro duplicado también devuelve `200`, con `alredy_registered: true` (ortografía del contrato actual). |
| Identificar | `POST /api/identify`, `multipart/form-data`. Envía las imágenes en campos distintos que empiecen por `photo`, como `photo0`, `photo1` y `photo2`. | `match: false` es una respuesta válida con `200`. El cuerpo también incluye `score`, `threshold` y `planar_alert`. `name`, `age` y `user_id` pueden ser `null`. |
| Verificar un ID | `POST /verify/user/{user_id}`, JSON con `embedding_b64u` y, opcionalmente, `dim` (512) y `threshold` (0.35). | Devuelve `pass` y `score`. Un usuario sin embeddings devuelve `pass: false` y `reason: "no_enrollments"`. Un usuario ausente, inactivo o sin consentimiento devuelve `404`. |
| Añadir un embedding | `POST /enroll`, JSON con `user_id`, `embedding_b64u`, `dim` (512 por defecto) y `version` (1.0 por defecto). | Comprueba que exista el usuario y que el tamaño de los bytes sea compatible con la dimensión declarada. Ten en cuenta la compatibilidad de IDs descrita arriba. |
| Registrar un evento | `POST /events`, JSON con `result` y, opcionalmente, `user_id`, `score` y `device_id`. | El servidor usa su propia fecha, incluso si llega `timestamp`. La implementación devuelve `_id`, pero el esquema de salida requiere `id`. La inserción puede completarse antes de un error de validación de respuesta. |

Los errores de validación de esquemas JSON suelen usar `422` con `detail`. Los formularios, al procesarse manualmente, pueden devolver `error` o `detail` según la ruta. En particular, la validación inicial de registro convierte varios errores de entrada en `500`. Antes de reintentar una escritura que respondió `500`, comprueba si el cambio ya se guardó.

Ejemplo de respuesta de identificación sin coincidencia. Los valores de puntaje son ilustrativos.

```json
{
  "ok": true,
  "match": false,
  "score": 0.18,
  "threshold": 0.35,
  "name": null,
  "age": null,
  "user_id": null,
  "planar_alert": false
}
```

### Formato y sincronización de la galería edge

- [`services/gallery.py`](backend/src/services/gallery.py) genera un NPZ comprimido para cada petición. `embeddings` es una matriz `float32` de forma `(N, D)` y `user_ids` contiene `N` identificadores en el mismo orden. Puede haber IDs repetidos si una persona tiene varios embeddings. Una galería sin vectores elegibles se representa con forma `(0, 0)`.
- [`services/signing.py`](backend/src/services/signing.py) carga o genera la pareja de claves Ed25519 cuando se necesita firmar por primera vez. La firma cubre los bytes exactos del NPZ. La descarga publica `X-Bundle-Name`, `X-Bundle-Signature`, `X-Public-Key`, `X-Count`, `X-Dim` y `X-Version`.
- [`sync_agent.py`](edge/src/sync_agent.py) verifica los bytes antes de escribir el archivo local. Usa la clave pública anunciada por el servidor en esa misma respuesta, sin compararla con una clave previamente confiable. El kiosco utiliza otro cargador y lee el NPZ directamente sin verificar su firma.
- [`build_faiss_from_bundle.py`](edge/src/build_faiss_from_bundle.py) construye un índice `IndexHNSWFlat` y escribe un JSON que asigna cada posición a su usuario. Los dos archivos deben salir de la misma ejecución porque el resultado de FAISS es una posición, no un `user_id`. El cliente de cámara convierte la distancia L2 al cuadrado en un puntaje con `1 - distancia / 2`, equivalente al coseno para vectores unitarios.
- La sincronización del agente es manual. Los cambios de estado, consentimiento y eliminación surten efecto en el backend, pero un índice edge existente puede conservar los datos anteriores hasta volver a descargar y reconstruir la galería. Si la descarga nueva está vacía, el constructor informa que no hay vectores y deja intactos los archivos de índice y mapa anteriores.

### Configuración efectiva y diagnóstico

El backend decide gran parte de su configuración al importar los módulos. Después de cambiar variables del modelo, de MongoDB o de firma, reinicia el proceso para recargarlas. En [`verify.py`](backend/src/routes/verify.py), varias constantes de prueba de vida y los indicadores `PARALLAX_CHECK` y `PLANAR_CHECK` se reasignan más adelante en el archivo. Por eso el valor que figura en Compose puede diferir del valor que usa la función. `PAD_THRESHOLD` conserva su lectura desde el entorno. El modelo PAD opcional se carga al necesitarlo y usa CPU.

En Angular, `ng serve` habilita el proxy de desarrollo para peticiones relativas a `/api`. El servicio actual usa la URL absoluta definida en `environment.ts`, así que esas peticiones van directamente al backend. Existe un `environment.prod.ts`, pero `angular.json` no incluye un reemplazo que lo seleccione automáticamente. El servidor Express de SSR sirve los recursos y renderiza Angular. Para desplegar por un único origen y usar `/api` hace falta configurar la URL compilada y el reenvío de esa ruta.

### Seguridad y tratamiento de datos

- La comprobación `X-API-Key` se aplica a las dos rutas de galería. Las rutas de usuarios, administración y eventos carecen de autenticación propia. El middleware CORS permite todos los orígenes y Compose publica los puertos del backend y MongoDB en el host.
- Las claves de firma, la clave de acceso a la galería y las credenciales de MongoDB tienen funciones distintas. La rotación de claves de firma debe coordinarse con los clientes que confíen en la clave anterior. Los archivos `.npz`, los índices, los mapas de IDs y las copias de la base contienen datos que deben quedar sujetos a los mismos controles de acceso que la galería original.
- El registro asigna el indicador de consentimiento automáticamente. La aplicación no recoge una aceptación separada ni almacena un comprobante. Si se elimina un usuario, el backend elimina sus embeddings asociados por ID. Las copias anteriores en edge y los eventos guardados siguen su propio ciclo de conservación.
- Los logs de registro incluyen datos del formulario y fragmentos iniciales de los archivos recibidos. Algunas respuestas de error incluyen trazas o detalles internos. Estas salidas ayudan en desarrollo y requieren revisión antes de utilizar el sistema con datos reales.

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

### Comprobaciones de humo

Ejecuta estas comprobaciones después de arrancar los servicios. Ninguna modifica registros ni necesita una cámara.

```powershell
$apiBase = 'http://127.0.0.1:8001'
(Invoke-WebRequest -UseBasicParsing 'http://localhost:4200/').StatusCode
Invoke-RestMethod "$apiBase/health"
(Invoke-WebRequest -UseBasicParsing "$apiBase/api/").StatusCode
(Invoke-WebRequest -UseBasicParsing "$apiBase/openapi.json").StatusCode
curl.exe -sS -w '\nHTTP %{http_code}\n' -F 'probe=empty' "$apiBase/api/identify"
```

| Comprobación | Resultado verificado en el arranque local |
| --- | --- |
| `GET /` en Angular | `200`. El servidor de desarrollo entrega la página. |
| `GET /health` | `200` con `ok: true`. FastAPI responde. |
| `GET /api/` | `200`. FastAPI consulta MongoDB. |
| `GET /openapi.json` | `200`. La API publica su esquema. |
| `POST /api/identify` sin fotos | `400` con `error: "no_photos"`. La ruta procesa el formulario y rechaza una petición sin imágenes. |

Para comprobar la inferencia con una cámara real, sigue [el flujo de registro y verificación](#3-probar-el-flujo-completo). En edge, compara las filas del NPZ con las entradas del mapa JSON después de construir el índice. Estas comprobaciones requieren datos de prueba autorizados.

### Chequeo de salud del contenedor

El Compose del repositorio usa `curl` y el puerto `8001` dentro del contenedor. La imagen del backend incluye Python y sirve FastAPI en el puerto interno `8000`. El siguiente ajuste temporal se aplicó al arrancar localmente y dejó el servicio en estado `healthy`. Pasa la configuración por entrada estándar sin editar el archivo de Compose.

```powershell
$healthOverride = @'
services:
  backend:
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).close()"]
      interval: 10s
      timeout: 5s
      start_period: 30s
'@
$healthOverride | docker compose -f infra/docker-compose.yml -f - up -d backend
docker compose -f infra/docker-compose.yml ps
```

### Fallos frecuentes

| Síntoma | Qué revisar |
| --- | --- |
| Docker no responde | Confirma que el motor esté iniciado con `docker info`. |
| La API no arranca o falla al cargar el modelo | Revisa `docker compose -f infra/docker-compose.yml logs backend` y confirma que los modelos `.onnx` se encuentren en la caché montada. |
| Docker marca el backend como `unhealthy` | Prueba `/health` desde el host y aplica el [chequeo del puerto interno](#chequeo-de-salud-del-contenedor). |
| `/health` responde y `/api/` falla | Revisa los logs de MongoDB, el puerto `27017` y la conexión configurada en `MONGO_URI`. |
| El navegador no abre la cámara | Usa `localhost` o HTTPS, revisa los permisos de cámara y cierra aplicaciones que la estén usando. |
| La galería responde `401` o está vacía | Comprueba la clave y que exista un embedding asociado a un usuario activo con `consent_signed: true`. |
| Falla `docker compose up` para toda la pila | Sigue el arranque por servicios. El frontend contenedorizado pide `/dev/video0`. El kiosco apunta al puerto interno incorrecto del backend, importa código fuera de su contexto de construcción y llama rutas de usuario que el backend no expone con ese prefijo. |

La aplicación está en fase de desarrollo. Antes de exponerla a una red externa o usar datos biométricos reales, hace falta proteger las rutas administrativas y MongoDB, reemplazar las credenciales y claves de desarrollo y definir cómo se obtiene y registra el consentimiento. La interfaz principal se puede probar con datos autorizados en un entorno local.
