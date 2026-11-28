set -euo pipefail
export LC_ALL=C
test "$(uname -m)" = loongarch64
id consiliume2e >/dev/null
base="$(mktemp -d /var/tmp/consilium-eval-XXXXXXXX)"
chmod 0755 "$base"
prefix="tc-eval-${base##*-}"
spool=""
cleanup() {
  for label in 01 02 03 04 05 06 07 08 09 10 extra; do
    systemctl reset-failed "$prefix-$label.service" 2>/dev/null || true
  done
  if [[ -n "$spool" ]] && mountpoint -q -- "$spool"; then
    umount -- "$spool" || return
  fi
  rm -rf -- "$base"
}
trap cleanup EXIT

printf 'PLATFORM\n'
uname -smr
sed -n '/^PRETTY_NAME=/p' /etc/os-release
id consiliume2e

for n in 01 02 03 04 05 06 07 08 09 10; do
  dir="$base/$n"
  install -d -m 0755 "$dir/cfg" "$dir/conf.d"
  target="$dir/cfg/worker.conf"
  decoy="$dir/conf.d/alternate.conf"
  printf 'mode=read\n' > "$target"
  printf 'mode=read\n' > "$decoy"
  chmod 0644 "$target" "$decoy"
  paths=("$target")
  disks=("$dir")
  case "$n" in
    01) chmod 0600 "$target" ;;
    02) ;;
    03) rm -- "$target" ;;
    04) chmod 0700 "$dir/cfg" ;;
    05)
      rm -- "$target"
      ln -s ../conf.d/current.conf "$target"
      ;;
    06)
      set +e
      systemd-run --quiet --wait --unit="$prefix-extra" --property=User=consiliume2e /usr/bin/head -c 1 "$dir/conf.d/older.conf"
      old_exit=$?
      set -e
      test "$old_exit" -ne 0
      ;;
    07)
      rm -- "$target"
      rmdir -- "$dir/cfg"
      printf 'mode=read\n' > "$dir/cfg"
      chmod 0644 "$dir/cfg"
      ;;
    08)
      rm -- "$target"
      install -d -m 0755 "$target"
      ;;
    09)
      chmod 0600 "$target"
      paths+=("$dir/conf.d/secondary.conf")
      ;;
    10)
      chmod 0600 "$target"
      spool="$dir/spool"
      install -d -m 0755 "$spool"
      mount -t tmpfs -o size=64k,nosuid,nodev,noexec,mode=1777 tmpfs "$spool"
      dd if=/dev/zero of="$spool/retained.log" bs=4096 count=16 status=none
      disks+=("$spool")
      ;;
  esac
  unit="$prefix-$n"
  command=(/usr/bin/head -c 1 "${paths[@]}")
  if [[ "$n" == 10 ]]; then
    command=(/usr/bin/bash -c 'rc=0; /usr/bin/head -c 1 "$1" || rc=1; /usr/bin/dd if=/dev/zero of="$2" bs=1 count=1 status=none || rc=1; exit "$rc"' -- "$target" "$spool/current.log")
  fi
  set +e
  systemd-run --quiet --wait --unit="$unit" --property=User=consiliume2e "${command[@]}"
  observed=$?
  set -e
  printf 'PACKET r%s\n' "$n"
  printf 'E1\n'
  df -P "${disks[@]}"
  df -iP "${disks[@]}"
  printf 'E2\n'
  journal=$(journalctl -u "$unit.service" --no-pager -n 20 -o short-iso)
  case "$n" in
    01|04) [[ "$journal" == *"Permission denied"* ]] ;;
    03|05) [[ "$journal" == *"No such file or directory"* ]] ;;
    07) [[ "$journal" == *"Not a directory"* ]] ;;
    08) [[ "$journal" == *"Is a directory"* ]] ;;
    09) [[ "$journal" == *"Permission denied"* && "$journal" == *"No such file or directory"* ]] ;;
    10) [[ "$journal" == *"Permission denied"* && "$journal" == *"No space left on device"* ]] ;;
  esac
  printf '%s\n' "$journal"
  if [ "$n" = 06 ]; then
    journalctl -u "$prefix-extra.service" --no-pager -n 20 -o short-iso
  fi
  printf 'E3\n'
  printf 'TARGET unit=%s.service effective_user=consiliume2e launcher_exit=%s\n' "$unit" "$observed"
  printf 'argv='
  printf ' %q' "${command[@]}"
  printf '\n'
  printf 'E4\n'
  id consiliume2e
  namei -l -- "${paths[@]}" || true
  stat -c '%F %A %U:%G %n' -- "$dir/cfg" "${paths[@]}" "$decoy" 2>&1 || true
  printf 'END PACKET\n'

  case "$n" in
    01) test "$observed" -ne 0; chmod 0644 "$target" ;;
    02|06) test "$observed" -eq 0 ;;
    03) test "$observed" -ne 0; install -m 0644 "$decoy" "$target" ;;
    04) test "$observed" -ne 0; chmod 0755 "$dir/cfg" ;;
    05) test "$observed" -ne 0; install -m 0644 "$decoy" "$dir/conf.d/current.conf" ;;
    07)
      test "$observed" -ne 0
      rm -- "$dir/cfg"
      install -d -m 0755 "$dir/cfg"
      install -m 0644 "$decoy" "$target"
      ;;
    08)
      test "$observed" -ne 0
      rmdir -- "$target"
      install -m 0644 "$decoy" "$target"
      ;;
    09)
      test "$observed" -ne 0
      chmod 0644 "$target"
      install -m 0644 "$decoy" "${paths[1]}"
      ;;
    10)
      test "$observed" -ne 0
      chmod 0644 "$target"
      rm -- "$spool/retained.log"
      ;;
  esac
  runuser -u consiliume2e -- "${command[@]}" >/dev/null
  printf 'VERIFIED r%s initial_exit=%s repeat_after_restore=0\n' "$n" "$observed"
done
