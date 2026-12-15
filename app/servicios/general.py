"""Parámetros del sistema, auditoría y consecutivos."""
from decimal import Decimal

from flask import g, session

from .. import db


def parametros() -> dict:
    if "parametros" not in g:
        g.parametros = {f["clave"]: f["valor"] for f in db.todos("SELECT clave, valor FROM parametro")}
    return g.parametros


def param(clave, defecto=None):
    return parametros().get(clave, defecto)


def param_int(clave, defecto=0):
    """Un parámetro mal escrito nunca debe tumbar una pantalla: se usa el valor por defecto."""
    v = param(clave, defecto)
    try:
        return int(Decimal(str(v).strip()))
    except (ArithmeticError, ValueError, TypeError):
        return int(REGLAS_PARAMETROS[clave][3] if clave in REGLAS_PARAMETROS else defecto)


def param_dec(clave, defecto="0"):
    v = param(clave, defecto)
    try:
        return Decimal(str(v).strip())
    except (ArithmeticError, ValueError, TypeError):
        return Decimal(str(REGLAS_PARAMETROS[clave][3]) if clave in REGLAS_PARAMETROS else defecto)


# Parámetros numéricos: (tipo, mínimo, máximo, valor por defecto si llegara a quedar mal guardado)
REGLAS_PARAMETROS = {
    "meses_para_aviso": ("entero", 1, 36, 3),
    "dia_vencimiento": ("entero", 1, 28, 15),
    "dias_recargo": ("entero", 0, 90, 15),
    "consumo_minimo_alerta": ("entero", 0, 1000, 10),
    "suspension_habilitada": ("entero", 0, 1, 0),
    "siguiente_numero_factura": ("entero", 1, 999999999, 1),
    "siguiente_numero_recibo": ("entero", 1, 999999999, 1),
    "diferencia_minima_factura": ("pesos", 0, 100000000, 10000),
    "valor_medidor": ("pesos", 0, 100000000, 0),
    "valor_reconexion": ("pesos", 0, 100000000, 0),
    "factor_consumo_alto": ("decimal", 1, 50, 2),
    "factor_factura_alta": ("decimal", 1, 50, Decimal("1.5")),
    "porcentaje_minimo_reconexion": ("decimal", 0, 100, 50),
    "tasa_mora_mensual": ("decimal", 0, 10, 0),
    "cuotas_medidor": ("lista_cuotas", 1, 36, "6,12"),
}


def validar_parametro(clave, texto):
    """Devuelve el valor ya normalizado para guardar, o lanza ErrorNegocio explicando qué escribir."""
    from ..core.numeros import leer_numero, leer_pesos
    from . import ErrorNegocio
    regla = REGLAS_PARAMETROS.get(clave)
    texto = (texto or "").strip()
    if not regla:
        return texto
    tipo, minimo, maximo, _ = regla
    nombre = clave.replace("_", " ")
    if not texto:
        raise ErrorNegocio(f"El parámetro «{nombre}» no puede quedar vacío (entre {minimo} y {maximo}).")
    if tipo == "lista_cuotas":
        partes = [p.strip() for p in texto.replace(" ", ",").split(",") if p.strip()]
        if not partes or not all(p.isdigit() and minimo <= int(p) <= maximo for p in partes):
            raise ErrorNegocio(f"«{nombre}»: escriba los plazos en meses separados por coma, por ejemplo 6,12.")
        return ",".join(str(int(p)) for p in partes)
    if tipo == "pesos":
        v = leer_pesos(texto)
    elif tipo == "entero":
        v = leer_numero(texto)
        if v is not None and v != v.to_integral_value():
            raise ErrorNegocio(f"«{nombre}» debe ser un número entero (escribió {texto}).")
        v = int(v) if v is not None else None
    else:
        v = leer_numero(texto)
    if v is None:
        raise ErrorNegocio(f"«{nombre}»: no se entiende «{texto}». Escriba un número.")
    if not minimo <= v <= maximo:
        raise ErrorNegocio(f"«{nombre}» debe estar entre {minimo} y {maximo} (escribió {texto}).")
    return format(v.normalize(), "f") if isinstance(v, Decimal) else str(v)


def usuario_id():
    return session.get("usuario_id") or g.get("usuario_api_id")


def auditar(accion, detalle):
    db.ejecutar("INSERT INTO auditoria (usuario_id, accion, detalle) VALUES (%s, %s, %s)",
                (usuario_id(), accion, str(detalle)[:500]))


def siguiente_consecutivo(clave):
    """Toma el siguiente número (factura o recibo) bloqueando la fila para que
    dos personas nunca obtengan el mismo número. Debe llamarse dentro de una transacción."""
    fila = db.uno("SELECT valor FROM parametro WHERE clave = %s FOR UPDATE", (clave,))
    numero = int(fila["valor"])
    db.ejecutar("UPDATE parametro SET valor = %s WHERE clave = %s", (str(numero + 1), clave))
    g.pop("parametros", None)
    return numero
