# AlcoSensor Web

Solución web liviana para una prueba de concepto:

- **API REST (OpenAPI 3.1 + Swagger)** para que la placa envíe la lectura del sensor de alcohol y para leerla.
- **Panel web responsive** que muestra en tiempo real (jQuery/AJAX, sin refrescar) si hay o no alcohol.
- **Botones Abrir / Cerrar** que envían la orden a la placa para mover la puerta del garaje.

Sin autenticación y con datos en memoria: es solo para pruebas.

```
alcosensor-web/
├── main.py              # API (FastAPI) + sirve la página
├── static/
│   ├── index.html       # Panel (HTML + CSS + jQuery, un solo archivo)
│   └── jquery-3.7.1.min.js
├── simular_placa.py     # Simula la placa para probar sin hardware
├── requirements.txt
└── render.yaml          # Despliegue automático en Render
```

---

## 1. Probar en tu computador

Requisito: Python 3.10 o superior.

```bash
cd alcosensor-web
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

| Qué | URL |
|---|---|
| Panel web | http://localhost:8000 |
| Swagger (probar las APIs) | http://localhost:8000/docs |
| Contrato OpenAPI (JSON) | http://localhost:8000/openapi.json |

En otra terminal, simula la placa (envía lecturas cada 5 s y obedece los botones):

```bash
python simular_placa.py
```

---

## 2. Endpoints

| Método | Ruta | Quién lo llama | Qué hace |
|---|---|---|---|
| **POST** | `/api/lecturas` | Placa | **Escritura.** Registra una lectura. Si hay una orden pendiente para la puerta, viene en la respuesta (`comando_pendiente`). |
| **GET** | `/api/lecturas/ultima` | Web / cualquiera | **Lectura.** Última lectura (404 si aún no hay). |
| GET | `/api/lecturas` | Web / cualquiera | Últimas 20 lecturas. |
| POST | `/api/puerta/comando` | Botón de la web | Ordena `abrir` o `cerrar`. Queda "pendiente". |
| GET | `/api/puerta/comando` | Placa (cada 1-2 s) | Devuelve la orden pendiente (200) o nada (204). Al entregarla la marca como "entregada". |
| POST | `/api/puerta/confirmacion` | Placa | Confirma que ejecutó la orden y el estado real de la puerta. |
| GET | `/api/puerta` | Web / cualquiera | Estado de la puerta y última orden. |
| GET | `/api/estado` | Panel web | Todo lo anterior en una sola llamada (la página la consulta cada 1,5 s). |

**Ejemplo: la placa envía una lectura**

```bash
curl -X POST https://TU-APP.onrender.com/api/lecturas \
  -H "Content-Type: application/json" \
  -d '{"dispositivo_id":"placa-01","alcohol_detectado":true,"valor":812}'
```

Respuesta:

```json
{
  "lectura": {"id": 1, "dispositivo_id": "placa-01", "alcohol_detectado": true, "valor": 812.0, "mensaje": null, "recibido_en": "2026-11-27T00:28:23Z"},
  "comando_pendiente": null
}
```

### ¿Por qué la placa "pregunta" en vez de que el servidor le "empuje" la orden?

La placa está detrás del router de tu casa o red móvil y no tiene una dirección pública, así que el servidor no puede llamarla directamente. Lo más simple y confiable es que **la placa consulte** (`GET /api/puerta/comando`) cada 1-2 segundos. Así no necesitas abrir puertos ni montar un broker MQTT para esta prueba.

Ciclo de vida de una orden: `pendiente` → `entregado` → `ejecutado` (o `fallido`). El panel muestra cada paso.

### Contrato para quien programe la placa

1. Cada vez que lea el sensor → `POST /api/lecturas`. Si la respuesta trae `comando_pendiente`, ejecutarlo.
2. En el bucle, cada 1-2 s → `GET /api/puerta/comando`. Si responde **200**, ejecutar la orden; si responde **204**, no hay nada que hacer.
3. Después de mover la puerta → `POST /api/puerta/confirmacion` con `{"comando_id": <id>, "exito": true, "estado_puerta": "abierta"|"cerrada"}`.

Referencia mínima para ESP32 (Arduino, librerías `WiFi`, `HTTPClient` y `ArduinoJson`):

```cpp
WiFiClientSecure cliente;
cliente.setInsecure();   // solo para la prueba: acepta el certificado HTTPS sin validarlo
HTTPClient http;
http.setTimeout(60000);  // el servidor gratuito puede tardar ~1 min en "despertar"

http.begin(cliente, String(BASE) + "/api/puerta/comando");
int code = http.GET();
if (code == 200) {
  JsonDocument doc; deserializeJson(doc, http.getString());
  int id = doc["id"]; const char* accion = doc["accion"];   // "abrir" | "cerrar"
  // ... activar el relé ...
  // luego: POST /api/puerta/confirmacion
}
http.end();
```

---

## 3. Publicarlo en internet (gratis) con Render

Render despliega directamente desde GitHub y te da una URL pública con HTTPS.

### Paso 1: subir el código a GitHub
1. Crea una cuenta en https://github.com si no tienes.
2. Botón **New repository** → nombre `alcosensor-web` → **Public** → **Create repository**.
3. Sube los archivos. Opción sin consola: en el repositorio, **Add file → Upload files**, arrastra *el contenido* de la carpeta `alcosensor-web` (incluida la carpeta `static`) y pulsa **Commit changes**.
   Opción con git:
   ```bash
   cd alcosensor-web
   git init && git add . && git commit -m "AlcoSensor web"
   git branch -M main
   git remote add origin https://github.com/TU_USUARIO/alcosensor-web.git
   git push -u origin main
   ```
   Importante: `main.py`, `requirements.txt` y `render.yaml` deben quedar en la **raíz** del repositorio.

### Paso 2: crear el servicio en Render
1. Entra a https://render.com y regístrate con tu cuenta de GitHub.
2. **New + → Blueprint** → elige el repositorio `alcosensor-web` → **Apply**.
   Render lee `render.yaml` y configura todo solo (plan Free, Python, comandos de build y arranque).

   *Si prefieres hacerlo a mano:* **New + → Web Service** → elige el repo y completa:
   | Campo | Valor |
   |---|---|
   | Language | Python 3 |
   | Build Command | `pip install -r requirements.txt` |
   | Start Command | `uvicorn main:app --host 0.0.0.0 --port $PORT` |
   | Instance Type | Free |
3. Espera 2-3 minutos a que el log diga **Live**.

### Paso 3: probar
Tu URL quedará así: `https://alcosensor-web-xxxx.onrender.com`

- Panel: `https://alcosensor-web-xxxx.onrender.com/`
- Swagger: `https://alcosensor-web-xxxx.onrender.com/docs` → abre `POST /api/lecturas` → **Try it out** → **Execute**, y mira cómo el panel cambia solo.
- Simulador contra la nube: `python simular_placa.py https://alcosensor-web-xxxx.onrender.com`
- Configura esa misma URL en la placa.

Cada `git push` (o cada archivo que subas a GitHub) vuelve a desplegar la app automáticamente.

### Lo que debes saber del plan gratuito
- **Se duerme** tras 15 minutos sin recibir peticiones; la primera petición después tarda alrededor de un minuto. Mientras la placa esté consultando cada 1-2 s, no se dormirá.
- **Los datos están en memoria**: al dormirse, reiniciarse o redeplegar, se pierden el historial y el estado de la puerta. Para una prueba está bien; si luego necesitas guardar datos, se puede agregar una base de datos.
- Corre **una sola instancia**, que es justo lo que necesita este diseño en memoria.

---

## 4. Alternativa: Azure App Service (plan F1 gratuito)

Con Azure CLI instalado y la sesión iniciada (`az login`), desde la carpeta del proyecto:

```bash
az webapp up --name alcosensor-TU-NOMBRE --runtime PYTHON:3.12 --sku F1 --location eastus2
az webapp config set --name alcosensor-TU-NOMBRE --resource-group <grupo-que-mostró-el-comando> \
  --startup-file "python -m uvicorn main:app --host 0.0.0.0 --port 8000"
```

URL: `https://alcosensor-TU-NOMBRE.azurewebsites.net` (el panel en `/` y Swagger en `/docs`).
Usa **un solo proceso** (no gunicorn con varios workers), porque el estado vive en memoria. El plan F1 también se suspende cuando no recibe peticiones.

---

## 5. Ajustes rápidos

| Qué | Dónde |
|---|---|
| Frecuencia de actualización del panel | `INTERVALO_MS` en `static/index.html` (1500 ms) |
| Cuántas lecturas guardar | `MAX_HISTORIAL` en `main.py` (20) |
| Segundos para considerar la placa "sin conexión" | `PLACA_EN_LINEA_SEG` en `main.py` (15) |
