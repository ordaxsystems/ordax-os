#!/bin/sh
# Instala na memória interna. Uso: instalar.sh <pasta das ferramentas>
set -eu; T=$1; D=/dev/mmcblk1; S=/sys/block/mmcblk1
R=/run/ordax/runtime/native-surface/rootfs; L=/run/instalar; A=$R/tmp/orig; B=$R/tmp/dest
para() { echo "PAROU: $*"; exit 1; }
[ "$(cat $S/device/name | tr -d ' ')" = Biwin ] && [ "$(cat $S/device/serial)" = 0x000017b9 ] && [ "$(cat $S/removable)" = 0 ] || para "nao e a memoria interna esperada"
[ "$(awk '$2=="/"{print $1;exit}' /proc/mounts)" = /dev/sdb2 ] && [ "$(cat /sys/block/sdb/removable)" = 1 ] || para "o sistema nao roda pelo pendrive"
grep -q "^$D" /proc/mounts && para "memoria interna em uso"
blkid ${D}p1 | grep -qE 'LABEL="(ORDAXBOOT|ORDAX-ESP)"' && blkid ${D}p2 | grep -qE 'LABEL="(ORDAXROOT|ORDAX)"' || para "conteudo inesperado"
grep -q 'ordax.root' /workspace/ordax/system/entrypoint || para "a versao com suporte ainda nao chegou"
(cd $T && sha256sum -c soma.txt) || para "ferramentas alteradas"
echo "== nomes"; cp $T/nomes_gpt.py $R/tmp/; busybox chroot $R python3 /tmp/nomes_gpt.py $D
echo "== formatar"; mkdosfs -n ORDAX-ESP ${D}p1 >/dev/null; $T/mke2fs -q -F -t ext4 -L ORDAX ${D}p2
mkdir -p $A $B; mount /dev/sdb2 $A; mount -t ext4 ${D}p2 $B
echo "== copiar"; date; busybox chroot $R nice -n 10 rsync -aHAX --numeric-ids --stats /tmp/orig/ /tmp/dest/ | grep -E "files transferred|total size" || para "copia"
sync; busybox chroot $R rsync -aHAX --numeric-ids --delete /tmp/orig/ /tmp/dest/ || echo "aviso: arquivos mudaram durante a 2a copia"; date
echo "== boot"; E=/tmp/esp-int; P=/tmp/esp-usb; mkdir -p $E $P; mount -t vfat ${D}p1 $E; mount -t vfat -o ro /dev/sdb1 $P
mkdir -p $E/EFI/BOOT $E/EFI/systemd $E/ordax $E/loader/entries
cp $P/EFI/BOOT/BOOTX64.EFI $E/EFI/BOOT/; cp $P/EFI/BOOT/BOOTX64.EFI $E/EFI/systemd/systemd-bootx64.efi; cp $P/ordax/vmlinuz $E/ordax/; cp $T/initrd.gz $E/ordax/
cp $T/loader.conf $E/loader/; cp $T/ordax-dev.conf $T/ordax-dev-recovery.conf $E/loader/entries/
sync; umount $B $A $E; echo 3 >/proc/sys/vm/drop_caches
echo "== conferir"; $T/e2fsck -fn ${D}p2 >/tmp/fsck-int.txt 2>&1 || para "disco com erro"; tail -1 /tmp/fsck-int.txt
mount -t vfat -o ro ${D}p1 $E; cmp $E/ordax/vmlinuz $P/ordax/vmlinuz; cmp $E/ordax/initrd.gz $T/initrd.gz; cmp $E/EFI/BOOT/BOOTX64.EFI $P/EFI/BOOT/BOOTX64.EFI; cat $E/loader/entries/ordax-dev.conf; umount $E $P
mount -t ext4 -o ro ${D}p2 $B; mount -o ro /dev/sdb2 $A 2>/dev/null || mount /dev/sdb2 $A
busybox chroot $R rsync -aHAXnc --numeric-ids --delete --out-format='%n' /tmp/orig/ /tmp/dest/ | grep -v '/$' >/tmp/dif.txt || true
echo "diferentes: $(wc -l </tmp/dif.txt)"; head -15 /tmp/dif.txt; df -h $B | tail -1; umount $B $A; echo "== PRONTO"
