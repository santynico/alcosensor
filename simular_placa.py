"""
Simulador de la placa: envía lecturas aleatorias y obedece las órdenes de la puerta.
Sirve para probar el panel sin hardware.

Uso:
    python simular_placa.py                                  # contra http://localhost:8000
    python simular_placa.py https://tu-app.onrender.com      # contra la URL pública

Solo usa la librería estándar de Python.
"""

import json
import random
import sys
import time
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
CADA_LECTURA_SEG = 5
CADA_CONSULTA_SEG = 1


def llamar(metodo, ruta, cuerpo=None):
    data = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(BASE + ruta, data=data, method=metodo,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        texto = r.read().decode()
        return r.status, (json.loads(texto) if texto else None)


def ejecutar(comando):
    accion = comando["accion"]
    print(f"   -> Orden recibida: {accion} (id {comando['id']}). Moviendo motor...")
    time.sleep(2)  # simula el tiempo que tarda la puerta
    estado = "abierta" if accion == "abrir" else "cerrada"
    llamar("POST", "/api/puerta/confirmacion",
           {"comando_id": comando["id"], "exito": True, "estado_puerta": estado})
    print(f"   -> Puerta {estado}. Confirmado al servidor.")


def main():
    print(f"Simulando placa contra {BASE}  (Ctrl+C para salir)")
    proxima_lectura = 0
    while True:
        try:
            if time.time() >= proxima_lectura:
                alcohol = random.random() < 0.3
                valor = random.randint(600, 950) if alcohol else random.randint(80, 300)
                _, r = llamar("POST", "/api/lecturas", {
                    "dispositivo_id": "placa-sim", "alcohol_detectado": alcohol,
                    "valor": valor, "mensaje": "Lectura simulada"})
                print(f"Lectura enviada: alcohol={alcohol} valor={valor}")
                proxima_lectura = time.time() + CADA_LECTURA_SEG
                if r and r.get("comando_pendiente"):
                    ejecutar(r["comando_pendiente"])
                    continue

            status, comando = llamar("GET", "/api/puerta/comando")
            if status == 200 and comando:
                ejecutar(comando)
        except Exception as e:  # red caída, servidor despertando, etc.
            print("Error de conexión:", e)
            time.sleep(3)
        time.sleep(CADA_CONSULTA_SEG)


if __name__ == "__main__":
    main()
