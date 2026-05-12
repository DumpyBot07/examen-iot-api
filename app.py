from flask import Flask, request, jsonify
from flask_cors import CORS
from datetime import datetime

app = Flask(__name__)
CORS(app)  # Permite que Node-RED y el browser hagan requests sin errores

# ── ALMACENAMIENTO EN MEMORIA ────────────────────────────────
# No necesitamos base de datos, todo vive aquí mientras el servidor corre

ultima_lectura = {}          # El JSON más reciente del ESP32
historial = []               # Lista de todas las lecturas con timestamp
comandos_pendientes = []     # Comandos que Node-RED aún no ha ejecutado
estado_actuadores = {        # Estado actual de cada actuador
    "riego": "OFF",
    "ventilador": "OFF"
}
modo = "automatico"          # "automatico" o "manual"

# ── POST /datos ──────────────────────────────────────────────
# Node-RED llama a este endpoint cada 5 segundos con los datos del ESP32
# Guarda la lectura y la agrega al historial
@app.route("/datos", methods=["POST"])
def recibir_datos():
    global ultima_lectura
    data = request.get_json()
    if not data:
        return jsonify({"error": "JSON inválido"}), 400

    # Agregar timestamp al momento de recibirlo
    data["timestamp"] = datetime.utcnow().isoformat() + "Z"
    ultima_lectura = data

    # Guardar en historial (máximo 100 registros)
    historial.append(data)
    if len(historial) > 100:
        historial.pop(0)

    print(f"[POST /datos] {data}")
    return jsonify({"ok": True}), 200

# ── GET /estado ──────────────────────────────────────────────
# Devuelve la última lectura + estado de actuadores + modo actual
# El browser lo llama para ver qué está pasando ahora mismo
@app.route("/estado", methods=["GET"])
def get_estado():
    sensores = {
        "temp": ultima_lectura.get("temp"),
        "hum":  ultima_lectura.get("hum"),
        "co2":  ultima_lectura.get("co2")
    }
    return jsonify({
        "sensores":      sensores,
        "actuadores":    estado_actuadores,
        "modo":          modo,
        "ultimo_update": ultima_lectura.get("timestamp")
    })

# ── GET /historial ───────────────────────────────────────────
# Devuelve las últimas N lecturas con timestamp
# Se puede llamar con ?limit=10 para pedir solo 10 registros
@app.route("/historial", methods=["GET"])
def get_historial():
    limit = request.args.get("limit", 20, type=int)
    return jsonify(historial[-limit:])

# ── POST /control ────────────────────────────────────────────
# Recibe un comando para un actuador y lo encola
# Node-RED lo recogerá en el siguiente polling y lo mandará al ESP32
@app.route("/control", methods=["POST"])
def post_control():
    global modo
    data = request.get_json()
    if not data or "actuador" not in data or "accion" not in data:
        return jsonify({"error": "Faltan campos actuador o accion"}), 400

    actuador = data["actuador"]   # "riego" o "ventilador"
    accion   = data["accion"]     # "ON" o "OFF"

    # Cuando alguien manda un comando manual, el modo cambia a manual
    modo = "manual"

    # Agregar a la cola de pendientes
    comandos_pendientes.append({
        "actuador":   actuador,
        "accion":     accion,
        "timestamp":  datetime.utcnow().isoformat() + "Z",
        "entregado":  False
    })

    print(f"[POST /control] {actuador} -> {accion}")
    return jsonify({"ok": True, "actuador": actuador, "accion": accion, "modo": modo})

# ── GET /comandos/pendientes ─────────────────────────────────
# Node-RED llama a este endpoint cada 5 segundos
# Devuelve los comandos no ejecutados y los marca como entregados
# para que no se repitan en el siguiente polling
@app.route("/comandos/pendientes", methods=["GET"])
def get_comandos_pendientes():
    pendientes = [c for c in comandos_pendientes if not c["entregado"]]

    # Marcarlos como entregados para que no se repitan
    for c in comandos_pendientes:
        if not c["entregado"]:
            c["entregado"] = True

    # Actualizar estado de actuadores con los comandos entregados
    for c in pendientes:
        if c["actuador"] in estado_actuadores:
            estado_actuadores[c["actuador"]] = c["accion"]

    print(f"[GET /comandos/pendientes] {len(pendientes)} comandos entregados")
    return jsonify(pendientes)

# ── Inicio ───────────────────────────────────────────────────
if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=8082)