"""Parámetros que el maestro escribe una vez por arranque del servicio.

Editar la sección del eje cuyo nombre coincide con AXES en settings.py.
None (o quitar la clave) omite la escritura. El número 0 sí se envía.
VEL y VELSEG: cuentas/muestra. ACEL: cuentas/muestra². UMAX: 0..65535.
ZONA es la zona muerta. ERRORPARAR corresponde a ERRORMAX en el panel.
MINPOS y MAXPOS fijan los destinos permitidos en el ESP32, en cuentas.
None conserva ese extremo de settings.POSITION_LIMITS o el valor leído del ESP32.
"""
AJUSTES = {
    "X": {
        "MINPOS": -200000, "MAXPOS": 200000,
        "KP": 600.4, "KI": 1.5, "KD": 90.0, "IL": 200000.0,
        "UMAX": 55000, "VEL": 30.0, "ACEL": 0.25, "VELSEG": 1.0,
        "RANGO": 400, "MAGNITUD": 2, "ZONA": 0, "ERRORPARAR": 350,
    },
    "Y": {
        "MINPOS": -2000000, "MAXPOS": 2000000,
        "KP": 50.4, "KI": 1.1, "KD": 60.0, "IL": 200000.0,
        "UMAX": 55000, "VEL": 400.0, "ACEL": 2.5, "VELSEG": 1.0,
        "RANGO": 400, "MAGNITUD": 2, "ZONA": 0, "ERRORPARAR": 3500,
    },
    "Z": {
        "MINPOS": None, "MAXPOS": None,
        "KP": None, "KI": None, "KD": None, "IL": None,
        "UMAX": None, "VEL": None, "ACEL": None, "VELSEG": None,
        "RANGO": None, "MAGNITUD": None, "ZONA": None, "ERRORPARAR": None,
    },
    "W": {
        "MINPOS": None, "MAXPOS": None,
        "KP": None, "KI": None, "KD": None, "IL": None,
        "UMAX": None, "VEL": None, "ACEL": None, "VELSEG": None,
        "RANGO": None, "MAGNITUD": None, "ZONA": None, "ERRORPARAR": None,
    },
}
