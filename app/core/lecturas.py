"""Reglas para revisar ("criticar") una lectura antes de facturarla.

Las mismas reglas se aplican en el celular (app.js) para avisar al lector en campo.
"""
from statistics import mean

NOVEDADES = {
    "ninguna": "Sin novedad",
    "predio_cerrado": "Predio cerrado",
    "medidor_danado": "Medidor dañado",
    "medidor_tapado": "Medidor tapado",
    "sin_acceso": "Sin acceso",
    "fuga_visible": "Fuga visible",
    "otra": "Otra",
}


def promedio_consumo(consumos):
    """Promedio redondeado de los consumos anteriores (máximo 6 meses)."""
    valores = [int(c) for c in consumos if c is not None][:6]
    return round(mean(valores)) if valores else 0


def evaluar_lectura(lectura_anterior, lectura_actual, novedad, promedio,
                    factor_alto=2, minimo_alerta=10):
    """Devuelve (consumo, alerta). alerta es None si la lectura se ve normal.

    Reglas:
      - Sin lectura: se facturará por promedio.
      - Lectura menor que la anterior: posible error de digitación o medidor cambiado.
      - Consumo 0: ¿predio desocupado?
      - Consumo mayor a factor_alto × promedio (y al menos minimo_alerta m³): posible fuga.
      - Cualquier novedad reportada por el lector.
    """
    if lectura_actual is None:
        return None, "Sin lectura: se facturará por promedio"
    consumo = int(lectura_actual) - int(lectura_anterior)
    alertas = []
    if consumo < 0:
        alertas.append("Lectura menor que la anterior")
    elif consumo == 0:
        alertas.append("Consumo 0")
    elif promedio and consumo >= minimo_alerta and consumo > factor_alto * promedio:
        alertas.append(f"Consumo de más ({consumo} m³ vs promedio {promedio} m³)")
    elif not promedio and consumo >= minimo_alerta * 4:
        alertas.append(f"Consumo de más ({consumo} m³) sin historial")
    if novedad and novedad != "ninguna":
        alertas.append(NOVEDADES.get(novedad, novedad))
    return consumo, ("; ".join(alertas) or None)
