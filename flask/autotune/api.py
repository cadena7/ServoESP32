import math
import secrets
import threading
import time

from flask import request, jsonify, Response

from .manager import Session, configure, prepare, apply
from .experiments import Physical
from .report import export, save


def install(app,b):
    sessions = {}
    def active():
        return next((s for s in sessions.values() if s.record['running']),None)

    @app.route('/tune/<axis>',methods=['GET','POST'])
    def tune(axis):
        if axis not in b.axes:
            return jsonify(error='Eje desconocido'),404
        try:
            with b.lock:
                s = sessions.get(axis)
                if request.method=='GET':
                    if not s:
                        return jsonify({})
                    fmt = request.args.get('export')
                    if fmt=='params':
                        r = s.record
                        if r['running'] or not r['approved']:
                            raise ValueError('Sin resultado validado')
                        data = dict(eje=axis,direccion_modbus=b.axes[axis],
                                    etapa='CGAIN' if s.parent else 'PID puro',
                                    origen=s.c['mode'],fecha_utc=r['started_utc'],
                                    entonacion=r['confirmed'] if r['applied'] else r['best']['params'])
                        response = jsonify(data)
                        response.headers['Content-Disposition'] = (
                            f'attachment; filename="PID-{b.axes[axis]}-{s.c["mode"]}.json"')
                        return response
                    if fmt in ('csv','json','md'):
                        if s.record['running']:
                            raise ValueError('Espere al final del ensayo')
                        content,mime = export(s.snapshot(True),fmt)
                        return Response(content,mimetype=mime,headers={
                            'Content-Disposition':f'attachment; filename="autotune-{b.axes[axis]}.{fmt}"'})
                    if request.headers.get('X-Supervisor')==s.owner:
                        s.seen = time.monotonic()
                    snap = s.snapshot()
                    if snap['running']:
                        snap['elapsed'] = round(time.monotonic()-s.started)
                    return jsonify(snap)
                raw = request.get_json()
                if not isinstance(raw,dict) or b.stopping.is_set():
                    raise ValueError('Solicitud no disponible')
                action = raw.get('action')
                if action in ('stop','pause','resume'):
                    if not s or not s.record['running']:
                        raise ValueError('Sin ensayo en curso')
                    if action=='stop':
                        s.request_stop()
                        return jsonify(message='Paro solicitado. Espera la verificación del resultado.')
                    elif action=='pause':
                        s.pause.set()
                    elif request.headers.get('X-Supervisor')==s.owner:
                        s.pause.clear()
                    else:
                        raise ValueError('Retome desde la ventana supervisora')
                    return jsonify(message='Solicitud registrada')
                if active() or b.tests or b.homes:
                    raise ValueError('Finalice el ensayo o la búsqueda actual')
                if action=='read':
                    rig = Physical(b,axis)
                    return jsonify(center=rig.start,params=rig.base)
                if action in ('check','start'):
                    c = configure(raw)
                    if c['mode']=='real' and axis in b.startup_errors:
                        raise ValueError('Corrija primero el error de arranque del eje')
                    rig = prepare(b,axis,c)
                    if action=='check':
                        return jsonify(message=f"Ventana {c['left']} … {c['right']} · condiciones verificadas")
                    s = Session(b,axis,c,rig)
                    s.record.update(axis=axis,address=b.axes[axis])
                    s.owner = secrets.token_hex(16)
                    sessions[axis] = s
                    b.tuning = s
                    threading.Thread(target=s.run,daemon=True).start()
                    return jsonify(owner=s.owner)
                if not s or request.headers.get('X-Supervisor')!=s.owner:
                    raise ValueError('Se requiere la sesión original')
                if action=='cgain':
                    if s.c['mode']=='real' and raw.get('confirm') is not True:
                        raise ValueError('Confirme los nuevos movimientos')
                    child = s.second_stage()
                    child.record.update(axis=axis,address=b.axes[axis])
                    child.owner = s.owner
                    sessions[axis] = b.tuning = child
                    threading.Thread(target=child.run,daemon=True).start()
                    return jsonify(message='Segunda etapa iniciada')
                if action=='pure' and s.parent and not s.record.get('cancelled'):
                    if s.record['applied']:
                        apply(b,s,True)
                    if s.c['mode']=='real':
                        current = Physical(b,axis).base
                        if current!=s.rig.base:
                            raise ValueError('No se confirmó el PID puro en RAM')
                    sessions[axis] = b.tuning = s.parent
                    return jsonify(message='PID puro seleccionado')
                if action in ('apply','restore'):
                    apply(b,s,action=='restore')
                elif action=='save' and s.record['applied']:
                    values = dict(s.record['best']['params'],UMAX=s.c['pwm'],ERRORPARAR=s.c['error'])
                    current = Physical(b,axis).base
                    if not all(math.isclose(current[k],v,rel_tol=1e-6) for k,v in values.items()):
                        raise ValueError('Los ajustes aplicados cambiaron')
                    save(axis,b.axes[axis],values)
                    s.record['saved'] = True
                else:
                    raise ValueError('Acción no disponible')
                return jsonify(message='Operación confirmada')
        except (ValueError,OSError,OverflowError,TypeError,KeyError) as exc:
            return jsonify(error=str(exc)),400
