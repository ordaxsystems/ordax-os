#!/bin/sh
# Abre o notebook para o PC da casa, direto pela rede local. Nada passa pela internet.
# So entra a chave que o PC ja tem (a mesma do envio de arquivos), e so de dentro da rede da casa.
#   sh ponte.sh          abre e mostra como esta
#   sh ponte.sh parar    fecha
D=${PONTE_PASTA:-/ordax/state/ordax/lan-recebe}
PORTA=17660
CHAVE='ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAINhBFhsbKS0tEbCaINJ4A2rPOmO4Fm/YlXY64d8ivWOH pc-para-notebook-ordax'
SSHD=$(command -v sshd || echo /usr/sbin/sshd)
aberta() { [ -f "$D/ponte.pid" ] && grep -q sshd "/proc/$(cat "$D/ponte.pid")/cmdline" 2>/dev/null; }
if [ "$1" = parar ]; then
  aberta && kill "$(cat "$D/ponte.pid")"; rm -f "$D/ponte.pid"; echo "FECHADA"; exit 0
fi
umask 077
mkdir -p "$D" || { echo "ERRO: nao consegui usar $D"; exit 1; }
[ -x "$SSHD" ] || { echo "ERRO: este sistema nao tem o sshd"; exit 1; }
[ -s "$D/host_ed25519" ] || ssh-keygen -q -t ed25519 -N '' -C ordax-notebook -f "$D/host_ed25519" || exit 1
echo "from=\"${PONTE_REDE:-192.168.0.0/16}\",no-agent-forwarding,no-port-forwarding,no-X11-forwarding $CHAVE" > "$D/ponte.chaves"
cat > "$D/ponte.conf" <<F
Port $PORTA
AddressFamily inet
HostKey $D/host_ed25519
PidFile $D/ponte.pid
AuthorizedKeysFile $D/ponte.chaves
AuthenticationMethods publickey
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
StrictModes no
MaxAuthTries 2
LoginGraceTime 15
DisableForwarding yes
PermitUserRC no
Subsystem sftp internal-sftp
F
"$SSHD" -t -f "$D/ponte.conf" || { echo "ERRO: a configuracao foi recusada"; exit 1; }
if ! aberta; then
  "$SSHD" -f "$D/ponte.conf" -E "$D/ponte.log" </dev/null >/dev/null 2>&1
  sleep 1
  aberta || { echo "ERRO: nao abriu"; tail -5 "$D/ponte.log"; exit 1; }
fi
echo "PONTE ABERTA"
echo "endereco: $( (ip -4 -o addr 2>/dev/null || ifconfig 2>/dev/null) | grep -oE '192\.168\.[0-9]+\.[0-9]+' | grep -v '\.255$' | head -1)"
echo "chave: $(cut -d' ' -f2 "$D/host_ed25519.pub")"
