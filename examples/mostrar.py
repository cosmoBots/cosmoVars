"""Presentación de tablas para los notebooks de ejemplo (solo stdlib).

``mostrar(store)`` devuelve un objeto que Jupyter pinta como tabla HTML y que en texto
plano se ve alineado: una fila por parámetro con su expresión, valor, unidad, tolerancia,
incertidumbre, límites y avisos o error. Las columnas que quedan vacías no se muestran.
"""

from __future__ import annotations

import html
from typing import Any

COLUMNAS = (
    "parámetro", "expresión", "valor", "unidad", "tolerancia", "incertidumbre", "límites",
    "avisos",
)  # fmt: skip


def _numero(valor: Any) -> str:
    if isinstance(valor, bool) or not isinstance(valor, int | float):
        return repr(valor)
    return f"{valor:.6g}"


def _tolerancia(par: tuple[Any, Any] | None) -> str:
    if par is None:
        return ""
    superior, inferior = par
    if superior == -inferior:
        return f"± {_numero(superior)}"
    return f"+{_numero(superior)} / {_numero(inferior)}"


def _limites(minimo: Any, maximo: Any) -> str:
    if minimo is None and maximo is None:
        return ""
    texto_min = "" if minimo is None else _numero(minimo)
    texto_max = "" if maximo is None else _numero(maximo)
    return f"[{texto_min}, {texto_max}]"


class Tabla:
    """Filas ya formateadas; se pinta como texto alineado o como HTML."""

    def __init__(self, filas: list[tuple[str, ...]]) -> None:
        self.filas = filas

    def _visibles(self) -> list[int]:
        return [i for i in range(len(COLUMNAS)) if i < 3 or any(f[i] for f in self.filas)]

    def __repr__(self) -> str:
        visibles = self._visibles()
        anchos = {i: max(len(COLUMNAS[i]), *(len(f[i]) for f in self.filas)) for i in visibles}
        lineas = ["  ".join(COLUMNAS[i].ljust(anchos[i]) for i in visibles).rstrip()]
        lineas.append("  ".join("-" * anchos[i] for i in visibles))
        for fila in self.filas:
            lineas.append("  ".join(fila[i].ljust(anchos[i]) for i in visibles).rstrip())
        return "\n".join(lineas)

    def _repr_html_(self) -> str:
        visibles = self._visibles()
        cabecera = "".join(f"<th>{html.escape(COLUMNAS[i])}</th>" for i in visibles)
        cuerpo = "".join(
            "<tr>" + "".join(f"<td>{html.escape(fila[i])}</td>" for i in visibles) + "</tr>"
            for fila in self.filas
        )
        return f"<table><thead><tr>{cabecera}</tr></thead><tbody>{cuerpo}</tbody></table>"


def mostrar(espacio: Any, *tablas: str) -> Tabla:
    """Parámetros de ``tablas`` (todas si no se indica ninguna) con su valor resuelto."""
    snapshot = espacio.snapshot()
    filas = []
    for nombre in tablas or espacio.tables():
        vista = espacio.table(nombre)
        for parametro in vista.names():
            ref = vista.ref(parametro)
            resuelto = snapshot[ref]
            if resuelto.error is not None:
                valor, avisos = "—", f"error: {resuelto.error}"
            else:
                valor = _numero(resuelto.value)
                avisos = "; ".join(aviso.message for aviso in resuelto.notices)
            filas.append(
                (
                    ref,
                    espacio.parameter(ref).expression,
                    valor,
                    resuelto.unit or "",
                    _tolerancia(resuelto.tolerance),
                    "" if resuelto.uncertainty is None else _numero(resuelto.uncertainty),
                    _limites(resuelto.min, resuelto.max),
                    avisos,
                )
            )
    return Tabla(filas)
