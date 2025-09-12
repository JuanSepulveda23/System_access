# ===== Config =====
SHELL := /bin/bash
ENV_FILE := .env.edge

# Carga variables de .env.edge si existe
ifeq (,$(wildcard $(ENV_FILE)))
  $(info [i] No se encontró $(ENV_FILE). Puedes crear uno para configurar API_URL, API_KEY, etc.)
else
  include $(ENV_FILE)
  export $(shell sed -n 's/^\([^#][^=]*\)=.*/\1/p' $(ENV_FILE))
endif

PY := python
VENV := .venv
ACTIVATE := source $(VENV)/bin/activate

# Rutas scripts
SRC := src
ENROLL := $(SRC)/enroll_from_image.py
SYNC := $(SRC)/sync_agent.py
BUILD := $(SRC)/build_faiss_from_bundle.py
RUN := $(SRC)/run_edge.py

REQ := requirements.txt

# ===== Targets =====

.PHONY: help
help:
	@echo "Targets disponibles:"
	@echo "  make venv           - Crear venv en edge/.venv"
	@echo "  make deps           - Instalar dependencias del edge"
	@echo "  make enroll USER_ID=<uuid> IMAGE=<ruta.jpg>  - Enrolar embedding desde imagen"
	@echo "  make sync           - Descargar bundle firmado y verificar firma"
	@echo "  make build-index    - Construir índice FAISS desde bundle"
	@echo "  make run            - Ejecutar verificador en vivo (cámara)"
	@echo "  make camera-test    - Ver stream rápido de cámara (Ctrl+C para salir)"
	@echo "  make clean          - Limpiar bundle, índice y caches"
	@echo "  make reset          - clean + eliminar venv"

.PHONY: venv
venv:
	@test -d $(VENV) || python3 -m venv $(VENV)
	@echo "Venv listo en $(VENV). Activa con: source $(VENV)/bin/activate"

.PHONY: deps
deps: venv
	@$(ACTIVATE) && pip install --upgrade pip && pip install -r $(REQ)

# Enrolar: requiere USER_ID y IMAGE (ruta a jpg/png)
.PHONY: enroll
enroll:
	@if [ -z "$(USER_ID)" ]; then echo "ERROR: define USER_ID=<uuid>"; exit 1; fi
	@if [ -z "$(IMAGE)" ]; then echo "ERROR: define IMAGE=<ruta a jpg/png>"; exit 1; fi
	@$(ACTIVATE) && $(PY) $(ENROLL) --api-url "$(API_URL)" --user-id "$(USER_ID)" --image "$(IMAGE)"

.PHONY: sync
sync:
	@$(ACTIVATE) && API_URL="$(API_URL)" API_KEY="$(API_KEY)" BUNDLE_PATH="$(BUNDLE_PATH)" $(PY) $(SYNC)

.PHONY: build-index
build-index:
	@$(ACTIVATE) && BUNDLE_PATH="$(BUNDLE_PATH)" INDEX_PATH="$(INDEX_PATH)" MAP_PATH="$(MAP_PATH)" $(PY) $(BUILD)

.PHONY: run
run:
	@$(ACTIVATE) && THRESHOLD="$(THRESHOLD)" INDEX_PATH="$(INDEX_PATH)" MAP_PATH="$(MAP_PATH)" CAMERA_ID="$(CAMERA_ID)" $(PY) $(RUN)

.PHONY: camera-test
camera-test:
	@$(ACTIVATE) && $(PY) - <<'PY'
import cv2, os
cam = int(os.getenv("CAMERA_ID","0"))
cap = cv2.VideoCapture(cam)
if not cap.isOpened():
    print("No se pudo abrir la cámara", flush=True); raise SystemExit(1)
print("Mostrando cámara. Presiona 'q' para salir.")
while True:
    ok, frame = cap.read()
    if not ok: break
    cv2.imshow("cam", frame)
    if cv2.waitKey(1) & 0xFF == ord('q'): break
cap.release(); cv2.destroyAllWindows()
PY

.PHONY: clean
clean:
	@rm -f "$(BUNDLE_PATH)" "$(INDEX_PATH)" "$(MAP_PATH)"
	@find $(SRC) -name "__pycache__" -type d -exec rm -rf {} +
	@echo "Limpieza realizada."

.PHONY: reset
reset: clean
	@rm -rf $(VENV)
	@echo "Venv eliminado."

