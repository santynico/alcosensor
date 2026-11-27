"""
AlcoSensor Web - API REST + panel web en tiempo real (prueba de concepto)

- POST /api/lecturas            -> la placa envía la lectura del sensor (escritura)
- GET  /api/lecturas/ultima     -> última lectura (lectura)
- GET  /api/lecturas            -> historial reciente
- POST /api/puerta/comando      -> la web (o Swagger) ordena abrir/cerrar la puerta
- GET  /api/puerta/comando      -> la placa consulta si hay una orden pendiente
- POST /api/puerta/confirmacion -> la placa confirma que ejecutó la orden
- GET  /api/puerta              -> estado actual de la puerta
- GET  /api/estado              -> todo lo que necesita el panel en una sola llamada

Swagger UI: /docs   |   OpenAPI JSON: /openapi.json   |   Panel: /

Sin autenticación y con estado en memoria: es solo para pruebas.
"""

from __future__ import annotations

import threading
from collections import deque
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).parent
MAX_HISTORIAL = 20
PLACA_EN_LINEA_SEG = 15  # si la placa no habla en este tiempo, se muestra "sin conexión"


def ahora() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- Modelos ---

class LecturaIn(BaseModel):
    dispositivo_id: str = Field("placa-01", max_length=50, description="Identificador de la placa")
    alcohol_detectado: bool = Field(..., description="true si el sensor detectó alcohol")
    valor: Optional[float] = Field(None, description="Valor crudo o ppm del sensor (opcional)")
    mensaje: Optional[str] = Field(None, max_length=200, description="Texto libre opcional")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"dispositivo_id": "placa-01", "alcohol_detectado": True, "valor": 812, "mensaje": "Lectura MQ-3"}
            ]
        }
    }


class Lectura(LecturaIn):
    id: int
    recibido_en: datetime


class Accion(str, Enum):
    abrir = "abrir"
    cerrar = "cerrar"


class EstadoComando(str, Enum):
    pendiente = "pendiente"    # creado desde la web, la placa aún no lo recoge
    entregado = "entregado"    # la placa ya lo recibió
    ejecutado = "ejecutado"    # la placa confirmó que lo hizo
    fallido = "fallido"        # la placa reportó error


class EstadoPuerta(str, Enum):
    abierta = "abierta"
    cerrada = "cerrada"
    desconocido = "desconocido"


class ComandoIn(BaseModel):
    accion: Accion = Field(..., description="abrir o cerrar")

    model_config = {"json_schema_extra": {"examples": [{"accion": "abrir"}]}}


class Comando(BaseModel):
    id: int
    accion: Accion
    estado: EstadoComando
    creado_en: datetime
    actualizado_en: datetime


class ConfirmacionIn(BaseModel):
    comando_id: int = Field(..., description="id del comando que se ejecutó")
    exito: bool = Field(True, description="false si la placa no pudo ejecutar la orden")
    estado_puerta: EstadoPuerta = Field(..., description="Estado real de la puerta tras ejecutar")

    model_config = {
        "json_schema_extra": {"examples": [{"comando_id": 1, "exito": True, "estado_puerta": "abierta"}]}
    }


class Puerta(BaseModel):
    estado: EstadoPuerta
    ultimo_comando: Optional[Comando]


class RespuestaLectura(BaseModel):
    lectura: Lectura
    comando_pendiente: Optional[Comando] = Field(
        None, description="Si hay una orden para la puerta, viaja en la misma respuesta (ahorra una llamada)"
    )


class Estado(BaseModel):
    hora_servidor: datetime
    placa_en_linea: bool
    ultimo_contacto_placa: Optional[datetime]
    ultima_lectura: Optional[Lectura]
    historial: list[Lectura]
    puerta: Puerta


# ------------------------------------------------------- Estado en memoria ---

class Almacen:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.lecturas: deque[Lectura] = deque(maxlen=MAX_HISTORIAL)
        self.seq_lectura = 0
        self.seq_comando = 0
        self.comando: Optional[Comando] = None
        self.estado_puerta = EstadoPuerta.desconocido
        self.ultimo_contacto: Optional[datetime] = None

    def tocar_placa(self) -> None:
        self.ultimo_contacto = ahora()

    def entregar_comando_pendiente(self) -> Optional[Comando]:
        """Devuelve la orden pendiente (si hay) y la marca como entregada."""
        if self.comando and self.comando.estado == EstadoComando.pendiente:
            self.comando.estado = EstadoComando.entregado
            self.comando.actualizado_en = ahora()
            return self.comando.model_copy()
        return None


db = Almacen()


# -------------------------------------------------------------------- App ---

tags = [
    {"name": "Sensor", "description": "Lecturas que envía la placa (escritura) y que consulta la web (lectura)."},
    {"name": "Puerta", "description": "Órdenes de abrir/cerrar el garaje y su confirmación por parte de la placa."},
    {"name": "Panel", "description": "Estado consolidado para la página web."},
]

app = FastAPI(
    title="AlcoSensor API",
    version="1.0.0",
    description=(
        "API de prueba para un sensor de alcohol y una puerta de garaje.\n\n"
        "**Flujo de la placa:** envía lecturas con `POST /api/lecturas`; la respuesta incluye "
        "`comando_pendiente` si alguien pulsó Abrir/Cerrar. También puede consultar "
        "`GET /api/puerta/comando` cada 1-2 s. Tras ejecutar, confirma con `POST /api/puerta/confirmacion`.\n\n"
        "Sin autenticación: solo para pruebas."
    ),
    openapi_tags=tags,
)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# ----- Sensor

@app.post("/api/lecturas", response_model=RespuestaLectura, status_code=status.HTTP_201_CREATED,
          tags=["Sensor"], summary="Registrar lectura del sensor (la llama la placa)")
def crear_lectura(body: LecturaIn) -> RespuestaLectura:
    with db.lock:
        db.seq_lectura += 1
        lectura = Lectura(id=db.seq_lectura, recibido_en=ahora(), **body.model_dump())
        db.lecturas.appendleft(lectura)
        db.tocar_placa()
        comando = db.entregar_comando_pendiente()
    return RespuestaLectura(lectura=lectura, comando_pendiente=comando)


@app.get("/api/lecturas/ultima", response_model=Lectura, tags=["Sensor"], summary="Última lectura recibida",
         responses={404: {"description": "Aún no hay lecturas"}})
def ultima_lectura() -> Lectura:
    with db.lock:
        if not db.lecturas:
            raise HTTPException(status_code=404, detail="Aún no hay lecturas")
        return db.lecturas[0]


@app.get("/api/lecturas", response_model=list[Lectura], tags=["Sensor"], summary="Historial reciente (máx. 20)")
def listar_lecturas() -> list[Lectura]:
    with db.lock:
        return list(db.lecturas)


# ----- Puerta

@app.post("/api/puerta/comando", response_model=Comando, status_code=status.HTTP_202_ACCEPTED,
          tags=["Puerta"], summary="Ordenar abrir o cerrar (lo llama el botón de la web)")
def crear_comando(body: ComandoIn) -> Comando:
    with db.lock:
        db.seq_comando += 1
        t = ahora()
        # Solo existe una orden vigente: una nueva reemplaza a la anterior si no se había entregado.
        db.comando = Comando(id=db.seq_comando, accion=body.accion, estado=EstadoComando.pendiente,
                             creado_en=t, actualizado_en=t)
        return db.comando


@app.get("/api/puerta/comando", response_model=Comando, tags=["Puerta"],
         summary="Consultar orden pendiente (lo llama la placa en bucle)",
         responses={204: {"description": "No hay órdenes pendientes"}})
def obtener_comando_pendiente():
    with db.lock:
        db.tocar_placa()
        comando = db.entregar_comando_pendiente()
    if comando is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    return comando


@app.post("/api/puerta/confirmacion", response_model=Puerta, tags=["Puerta"],
          summary="Confirmar ejecución de la orden (lo llama la placa)")
def confirmar(body: ConfirmacionIn) -> Puerta:
    with db.lock:
        db.tocar_placa()
        if not db.comando or db.comando.id != body.comando_id:
            raise HTTPException(status_code=404, detail="No existe un comando vigente con ese id")
        db.comando.estado = EstadoComando.ejecutado if body.exito else EstadoComando.fallido
        db.comando.actualizado_en = ahora()
        db.estado_puerta = body.estado_puerta
        return Puerta(estado=db.estado_puerta, ultimo_comando=db.comando)


@app.get("/api/puerta", response_model=Puerta, tags=["Puerta"], summary="Estado actual de la puerta")
def estado_puerta() -> Puerta:
    with db.lock:
        return Puerta(estado=db.estado_puerta, ultimo_comando=db.comando)


# ----- Panel

@app.get("/api/estado", response_model=Estado, tags=["Panel"], summary="Estado consolidado para la web")
def estado() -> Estado:
    with db.lock:
        t = ahora()
        en_linea = bool(db.ultimo_contacto and (t - db.ultimo_contacto).total_seconds() < PLACA_EN_LINEA_SEG)
        return Estado(
            hora_servidor=t,
            placa_en_linea=en_linea,
            ultimo_contacto_placa=db.ultimo_contacto,
            ultima_lectura=db.lecturas[0] if db.lecturas else None,
            historial=list(db.lecturas),
            puerta=Puerta(estado=db.estado_puerta, ultimo_comando=db.comando),
        )


@app.get("/salud", include_in_schema=False)
def salud():
    return {"ok": True}


# ----- Página web

app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(BASE_DIR / "static" / "index.html")
