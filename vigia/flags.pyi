# Tipos da API pública. Como atualizar: python tests/atualizar_stubs.py
from collections.abc import Iterable
from typing import Literal

ECO: list[str]

def montar(preset: Literal["seguro", "leve"] = "seguro", js_heap_mb: int | None = None, extra: Iterable[str] = (),
           headless_new: bool = False, bloquear_imagens: bool = False, js_compacto: bool = True,
           sistema: str | None = None, limite_renderizadores: int | None = None) -> list[str]: ...
