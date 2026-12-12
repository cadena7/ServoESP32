"""Panel de banco de ServoESP32."""
import csv
import io
from flask import Response, Flask, abort, jsonify, render_template, request

from bench import Bench
from master import Bus, PARAMS, SIM_ONLY
import settings
from autotune.api import install

axes = settings.AXES
if not (1 <= len(axes) <= 4 and all(isinstance(k, str) and k.isalnum() for k in axes)
        and all(type(a) is int and 1 <= a <= 247 for a in axes.values())
        and len(set(axes.values())) == len(axes)):
    raise ValueError("Configure 1–4 ejes con nombres alfanuméricos y direcciones RTU únicas de 1 a 247.")

app = Flask(__name__)
app.config.update(MAX_CONTENT_LENGTH=2048, TRUSTED_HOSTS=["localhost", "127.0.0.1"])
bus = Bus()
bench = Bench(bus, axes)
install(app,bench)


@app.get("/")
def index():
    from ajustes_ejes import AJUSTES
    from autotune.report import startup
    defaults = {}
    for axis,address in axes.items():
        values = {**AJUSTES.get(axis,{}), **startup(axis,address)}
        defaults[axis] = {k:values.get(k) for k in
                          ('VEL','ACEL','IL','ZONA','UMAX','ERRORPARAR')}
    return render_template("panel.html", bank_defaults=defaults, axes=axes, params=PARAMS, poll=settings.POLL_MS,
                           home_offsets=settings.HOME_OFFSETS, port=settings.SERIAL_PORT, baud=settings.BAUDRATE)


@app.get("/api/<axis>/escalon.csv")
def capture_csv(axis):
    with bench.lock:
        if axis not in axes or not bench.records.get(axis):
            abort(404)
        rows = list(bench.records[axis])
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(("t_s", "destino", "XT", "X", "XT-X", "U"))
    writer.writerows(rows)
    return Response(output.getvalue(), mimetype="text/csv", headers={
        "Content-Disposition": f'attachment; filename="escalon-{axis}.csv"'})


@app.route("/api/<axis>", methods=["GET", "POST"])
def axis_api(axis):
    if axis not in axes:
        abort(404)
    try:
        with bench.lock:
            if bench.stopping.is_set():
                return jsonify(error="Cierre en curso."), 503
            if request.method == "GET":
                session = bench.tuning
                if session and session.record['running'] and session.c['mode']=='real':
                    if axis != session.axis:
                        return jsonify(error='Bus reservado para autotuning'),409
                    return jsonify(bench.state(axis, parameters=False))
                return jsonify(bench.state(axis, parameters=True))
            data = request.get_json()
            if not isinstance(data, dict) or not isinstance(data.get("cmd"), str):
                raise ValueError("Se requiere un comando.")
            return jsonify(bench.command(axis, data["cmd"], data.get("value")))
    except (ValueError, OverflowError) as exc:
        return jsonify(error=str(exc)), 400
    except OSError as exc:
        return jsonify(error=str(exc)), 503


if __name__ == "__main__":
    for axis, error in ({} if SIM_ONLY else bench.apply_startup()).items():
        print(f"{axis}: {error}", flush=True)
    try:
        app.run(host="127.0.0.1", port=settings.PORT, threaded=True, use_reloader=False)
    finally:
        if not SIM_ONLY:
            print("Resultado de paro", bench.shutdown(), flush=True)
