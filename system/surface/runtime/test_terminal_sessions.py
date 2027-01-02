#!/usr/bin/env python3
"""Prova das sessões do terminal no host (native_host_server.py).

Roda na cópia de desenvolvimento, sem subir servidor nenhum:
- os ajudantes de sessão guardam um cwd por sessão, sem vazar entre
  abas nem para a sessão legada (atributo histórico);
- diretório sumido cai honestamente para a raiz de estado;
- fechar a sessão esquece o diretório dela;
- o executor (run_owner_terminal) mantém o cd dentro da cadeia de
  cwd que a sessão carrega — duas cadeias, dois diretórios.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import native_host_server as nhs


class FakeServer:
    pass


def main():
    root = Path("/tmp")
    server = FakeServer()

    # Sessão legada: nasce na raiz de estado e usa o atributo histórico.
    assert nhs._terminal_session_cwd(server, None, root) == str(root)
    nhs._terminal_session_remember(server, None, "/srv")
    assert server.owner_terminal_cwd == "/srv"
    assert nhs._terminal_session_cwd(server, None, root) == "/srv"

    # Sessões nomeadas: cada uma com o seu diretório.
    nhs._terminal_session_remember(server, "tab-1", "/srv")
    nhs._terminal_session_remember(server, "tab-2", "/ordax")
    assert nhs._terminal_session_cwd(server, "tab-1", root) == "/srv"
    assert nhs._terminal_session_cwd(server, "tab-2", root) == "/ordax"
    # A legada não se mexeu com as nomeadas.
    assert nhs._terminal_session_cwd(server, None, root) == "/srv"
    assert server.owner_terminal_cwds == {"tab-1": "/srv", "tab-2": "/ordax"}

    # Diretório que sumiu: cai para a raiz de estado, sem inventar.
    nhs._terminal_session_remember(server, "tab-9", "/nao/existe/de-verdade")
    assert nhs._terminal_session_cwd(server, "tab-9", root) == str(root)

    # Fechar esquece só a sessão fechada.
    nhs._terminal_session_close(server, "tab-1")
    assert nhs._terminal_session_cwd(server, "tab-1", root) == str(root)
    assert nhs._terminal_session_cwd(server, "tab-2", root) == "/ordax"
    nhs._terminal_session_close(server, None)
    assert not hasattr(server, "owner_terminal_cwd")

    # Formato do id de sessão aceito pelo handler.
    assert nhs._TERMINAL_SESSION_ID_RE.fullmatch("tab-1")
    assert nhs._TERMINAL_SESSION_ID_RE.fullmatch("cmd_9-x")
    assert not nhs._TERMINAL_SESSION_ID_RE.fullmatch("")
    assert not nhs._TERMINAL_SESSION_ID_RE.fullmatch("com espaco")
    assert not nhs._TERMINAL_SESSION_ID_RE.fullmatch("x" * 65)

    # Executor: o cd persiste dentro da cadeia da sessão e não vaza
    # para a cadeia de outra.
    first = nhs.run_owner_terminal("cd /srv && pwd", cwd="/")
    assert first["cwd"] == "/srv", first
    second = nhs.run_owner_terminal("pwd", cwd=first["cwd"])
    assert second["stdout"].strip() == "/srv", second
    other = nhs.run_owner_terminal("pwd", cwd="/")
    assert other["stdout"].strip() == "/", other

    print("TODOS OS TESTES DO BACKEND PASSARAM")


if __name__ == "__main__":
    main()
