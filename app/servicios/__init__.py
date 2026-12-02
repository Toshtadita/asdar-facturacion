"""Servicios: la lógica de negocio que sí usa la base de datos."""


class ErrorNegocio(Exception):
    """Error que se le muestra tal cual al usuario (ej. 'el periodo ya está liquidado')."""
