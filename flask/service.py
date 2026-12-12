"""Control local de una sola instancia en macOS/Linux."""
import json
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
PID = ROOT / ".server.pid"
LOG = ROOT / "server.log"
SCRIPT = str(ROOT / "service.py")


def running():
    # El hijo conserva el bloqueo mientras vive, incluso si el padre termina.
    with PID.open("a+") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.seek(0)
            return int(handle.read())
        return None


def manage(action):
    with (ROOT / ".service.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pid = running()
        if action == "stop":
            if pid:
                try:
                    os.kill(pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass  # Se cerró entre la lectura del PID y la señal.
                from settings import TIMEOUT, AXES
                deadline = time.monotonic() + 12 + len(AXES)*(6*TIMEOUT + 3)
                while time.monotonic() < deadline:
                    if not running():
                        break
                    time.sleep(0.1)
                else:
                    raise SystemExit("Paro sin verificar. Revise server.log y los ejes.")
                try:
                    report = json.loads(LOG.with_suffix(".stop.json").read_text())
                    if report["pid"] != pid:
                        raise ValueError("PID inesperado")
                    results = report["axes"]
                except (ValueError, OSError, KeyError, TypeError):
                    # También cubre actualizar una instancia anterior en ejecución.
                    print("Sin informe de cierre. Comprobando el bus directamente.", file=sys.stderr)
                    from app import bench
                    results = bench.shutdown()
            else:
                from app import bench
                results = bench.shutdown()
            for axis, errors in results.items():
                print(f"{axis}: " + ("; ".join(errors) if errors else "lazo abierto, U=0"))
            if any(results.values()):
                raise SystemExit("Paro incompleto. Revise los ejes indicados.")
            PID.unlink(missing_ok=True)
            print("Todos los lazos abiertos y verificados.")
            return
        from settings import PORT
        if not pid:
            LOG.with_suffix(".stop.json").unlink(missing_ok=True)
            read_fd, write_fd = os.pipe()
            with LOG.open("ab") as log:
                subprocess.Popen([sys.executable, SCRIPT, "serve"], cwd=ROOT,
                                        env={**os.environ, "SERVO_READY_FD": str(write_fd)},
                                        pass_fds=(write_fd,), start_new_session=True,
                                        stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            os.close(write_fd)
            with os.fdopen(read_fd, "rb") as ready:
                if ready.read(1) != b"1":
                    raise SystemExit(f"No se pudo iniciar. Revise {LOG}")
                for axis, error in json.loads(ready.read() or b"{}").items():
                    print(f"{axis}: {error}", file=sys.stderr)
        print(f"Panel disponible en http://127.0.0.1:{PORT}")


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "serve":
        from werkzeug.serving import make_server
        from app import app, bench
        from settings import PORT
        with PID.open("a+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            handle.seek(0)
            handle.truncate()
            handle.write(str(os.getpid()))
            handle.flush()
            server = make_server("127.0.0.1", PORT, app, threaded=True)
            server.timeout = 0.2
            for sig in (signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, lambda *_: bench.stopping.set())
            errors = bench.apply_startup()
            with os.fdopen(int(os.environ["SERVO_READY_FD"]), "wb") as ready:
                ready.write(b"1" + json.dumps(errors).encode())
            try:
                while not bench.stopping.is_set():
                    server.handle_request()
            finally:
                results = bench.shutdown()
                server.server_close()
                LOG.with_suffix(".stop.json").write_text(json.dumps({"pid": os.getpid(), "axes": results}))
                print("Resultado de paro", results, flush=True)
    elif action in ("start", "stop"):
        manage(action)
