# Tipos da API pública. Como atualizar: python tests/atualizar_stubs.py
from collections.abc import Iterable
from typing import Literal

PASTA_PADRAO: str
JSON_VERSOES: str
URL: str

def plataforma() -> str: ...
def binario_instalado(destino: str = PASTA_PADRAO, plat: str | None = None,
                      completo: bool | Literal["driver"] = False) -> str | None: ...
def instalar(destino: str = PASTA_PADRAO, versao: str | None = None, idiomas: Iterable[str] = ("en-US", "pt-BR"),
             sem_gl: bool = False, plat: str | None = None, completo: bool | Literal["driver"] = False) -> str: ...
def main() -> None: ...
PLATAFORMAS: tuple[str, ...]
ARM64_DESDE: tuple[int, ...]
