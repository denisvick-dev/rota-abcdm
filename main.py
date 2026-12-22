"""Compatibilidade: o entrypoint do portal é ``streamlit_app.py``.

Este módulo apenas reexporta ``main`` para scripts antigos; a arquitetura
atual espelha o Painel TOTALE (``config/``, ``components/``, ``pages/`` e
``services/``).
"""

from streamlit_app import main

__all__ = ["main"]

if __name__ == "__main__":
    main()
