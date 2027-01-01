#!/usr/bin/env python3
"""Liga este computador direto ao chat do Claude, sem passar pelo Forge.

Usa o Desktop Commander Remote, programa publico que so atende a conta que
aprovar o codigo. Baixa o Node feito para a base do OrdaX (musl), instala na
pasta pessoal e deixa rodando. Nao mexe no sistema.

  python3 conectar.py          instala, liga e mostra como esta
  python3 conectar.py parar    desliga
"""
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
import zipfile

NODE = ("https://files.pythonhosted.org/packages/18/01/"
        "22d97ca72213f66cc386ee638db30c2e62757fdf761c6029074bced83d1c/"
        "nodejs_wheel_binaries-24.19.0-py2.py3-none-musllinux_1_2_x86_64.whl")
NODE_SHA = "28d078b2ced9e2069516e652dc4b1380e7a1a7f2d3934eccd1611586d283ba4c"
PROGRAMA = "@wonderwhy-er/desktop-commander@0.3.9"
ESPACO = 900 << 20
ESPERA = 22  # o Terminal do OrdaX corta um comando em 30 s

CASA = os.path.join(os.path.expanduser("~"), ".conectar")
NO = os.path.join(CASA, "node")
APP = os.path.join(CASA, "app")
LOG = os.path.join(CASA, "conectar.log")
PID = os.path.join(CASA, "pid")
ENTRADA = os.path.join(APP, "node_modules/@wonderwhy-er/desktop-commander/dist/index.js")


def diz(texto):
    print(texto, flush=True)


def ambiente():
    env = dict(os.environ, HOME=os.path.expanduser("~"), PUPPETEER_SKIP_DOWNLOAD="1")
    env["PATH"] = os.path.join(NO, "nodejs_wheel/bin") + ":" + env.get("PATH", "/usr/bin:/bin")
    return env


def node():
    return os.path.join(NO, "nodejs_wheel/bin/node")


def instala_node():
    if os.path.exists(node()):
        return
    diz("ETAPA baixando o motor (60 MB)")
    pacote, soma, partes = os.path.join(CASA, "node.zip"), hashlib.sha256(), NO + ".novo"
    with urllib.request.urlopen(NODE, timeout=60) as r, open(pacote, "wb") as f:
        while bloco := r.read(1 << 20):
            soma.update(bloco)
            f.write(bloco)
    if soma.hexdigest() != NODE_SHA:
        os.remove(pacote)
        raise RuntimeError("o motor chegou com defeito")
    shutil.rmtree(partes, ignore_errors=True)
    with zipfile.ZipFile(pacote) as z:
        z.extractall(partes)
    os.remove(pacote)
    os.chmod(os.path.join(partes, "nodejs_wheel/bin/node"), 0o755)
    os.rename(partes, NO)


def instala_programa():
    pronto = os.path.join(CASA, "pronto")
    if os.path.exists(ENTRADA) and os.path.exists(pronto) and open(pronto).read() == PROGRAMA:
        return
    diz("ETAPA instalando o conector (1 a 5 minutos)")
    npm = os.path.join(NO, "nodejs_wheel/lib/node_modules/npm/bin/npm-cli.js")
    cache = os.path.join(CASA, "cache")
    os.makedirs(APP, exist_ok=True)
    subprocess.run([node(), npm, "install", "--prefix", APP, "--cache", cache, "--no-audit", "--no-fund",
                    "--omit=dev", "--ignore-scripts", "--libc=musl", "--loglevel=error", PROGRAMA],
                   env=ambiente(), cwd=APP, stdin=subprocess.DEVNULL, check=True)
    shutil.rmtree(cache, ignore_errors=True)
    with open(pronto, "w") as f:
        f.write(PROGRAMA)


def trabalha():
    """Fica vivo: se a ligacao cair, religa."""
    try:
        instala_node()
        instala_programa()
    except Exception as erro:  # noqa: BLE001 - a pessoa precisa ler o motivo
        diz(f"ERRO {erro}")
        return
    espera = 5
    while True:
        diz("ETAPA ligando")
        inicio = time.monotonic()
        subprocess.run([node(), ENTRADA, "remote"], env=ambiente(), cwd=os.path.expanduser("~"),
                       stdin=subprocess.DEVNULL, check=False)
        espera = 5 if time.monotonic() - inicio > 600 else min(espera * 2, 300)
        diz("ETAPA a ligacao caiu; tentando de novo")
        time.sleep(espera)


def vivo():
    """O numero do programa ligado. Confere o nome, porque numeros sao reusados."""
    try:
        pid = int(open(PID).read())
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return pid if b"--trabalha" in f.read() else 0
    except (OSError, ValueError):
        return 0


def situacao():
    """(terminou, texto) a partir do que o programa escreveu desde a ultima ligacao."""
    try:
        texto = open(LOG, encoding="utf-8", errors="replace").read()
    except OSError:
        return False, "Comecando..."
    texto = re.sub(r"(?m)^\[\d\d:\d\d:\d\d\] ", "", re.sub(r"\x1b\[[0-9;]*m", "", texto))
    etapas = [l for l in texto.splitlines() if l.startswith(("ETAPA ", "ERRO "))]
    if etapas and etapas[-1].startswith("ERRO "):
        return True, "NAO DEU CERTO: " + etapas[-1][5:] + "\n\n" + texto[-1500:]
    trecho = texto.rsplit("ETAPA ligando", 1)[1] if etapas and etapas[-1] == "ETAPA ligando" else ""
    if "✅ Device ready:" in trecho:
        return True, "PRONTO. Este computador esta ligado. Volte ao chat e avise."
    link = re.search(r"https://\S+", trecho.split("Verify this device", 1)[1]) if "Verify this device" in trecho else None
    if link and "Device verified" not in trecho:
        codigo = re.search(r"code matches:\s+(\S+)", trecho)
        return True, ("FALTA SO VOCE APROVAR.\n\n1. Abra este endereco (neste computador, no PC ou no celular):\n\n"
                      f"{link.group(0)}\n\n2. Confira se o codigo e: {codigo.group(1) if codigo else '(veja na pagina)'}"
                      "\n\n3. Aprove e rode este comando de novo.")
    motivo = re.findall(r"(?m)^.*❌\s*(.+)$", texto)
    return False, ("Andando: " + (etapas[-1][6:] if etapas else "comecando") + "."
                   + (f"\nUltimo aviso: {motivo[-1]}" if motivo and etapas[-1].startswith("ETAPA a ligacao") else ""))


def para():
    pid = vivo()
    if pid:
        os.killpg(pid, signal.SIGTERM)
    diz("Desligado." if pid else "Ja estava desligado.")


def principal():
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        sys.exit("Este conector e para o notebook com OrdaX (Linux x86_64).")
    if "parar" in sys.argv:
        return para()
    os.makedirs(CASA, mode=0o700, exist_ok=True)
    if "--trabalha" in sys.argv:
        return trabalha()
    if not vivo():
        if not os.path.exists(ENTRADA) and shutil.disk_usage(CASA).free < ESPACO:
            sys.exit("Falta espaco: preciso de 900 MB livres.")
        descritor = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        filho = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--trabalha"], stdin=subprocess.DEVNULL,
                                 stdout=descritor, stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
        with open(PID, "w") as f:
            f.write(str(filho.pid))
    fim = time.monotonic() + ESPERA
    while True:
        terminou, texto = situacao()
        if terminou or time.monotonic() > fim:
            break
        time.sleep(1)
    diz(texto)
    if not terminou:
        diz("\nEspere 1 minuto e rode o mesmo comando de novo para ver como esta.")


if __name__ == "__main__":
    principal()
