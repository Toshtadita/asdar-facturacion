"""Lectura de valores escritos por las personas (pesos, tarifas, factores) sin ambigüedad.

Regla única para toda la aplicación (formato colombiano, con lo que no se presta a confusión):
    19800 · 19.800 · 19.800,00 · $ 19.800 · 19800,00 · 1600.00 · 1.600,50 · 1,600.50
Lo dudoso se rechaza para que la persona lo corrija, nunca se adivina:
    19,800 (¿diecinueve mil ochocientos o diecinueve coma ocho?) · 1.98.00 · 19.8000
"""
import re
from decimal import Decimal

_FORMAS = (
    (re.compile(r"\d+"), None, None),
    (re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?"), ".", ","),   # 19.800 · 19.800,50
    (re.compile(r"\d+,\d{1,2}"), None, ","),                       # 19800,50
    (re.compile(r"\d+\.\d{1,2}"), None, "."),                      # 1600.00 (con 1 o 2 cifras no es de miles)
    (re.compile(r"\d{1,3}(?:,\d{3})+\.\d{1,2}"), ",", "."),        # 1,600.50
)


def leer_numero(texto):
    """Devuelve un Decimal, o None si está vacío o el formato es dudoso."""
    t = str(texto if texto is not None else "").replace("$", "").replace(" ", "").replace(" ", "").strip()
    if not t:
        return None
    for patron, miles, decimal in _FORMAS:
        if patron.fullmatch(t):
            if miles:
                t = t.replace(miles, "")
            if decimal:
                t = t.replace(decimal, ".")
            return Decimal(t)
    return None


def leer_pesos(texto):
    """Pesos enteros (pagos, cargos, valor del medidor). Con centavos distintos de cero devuelve None."""
    v = leer_numero(texto)
    if v is None or v != v.to_integral_value():
        return None
    return int(v)
