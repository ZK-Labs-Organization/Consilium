set -euo pipefail
export LC_ALL=C
test "$(uname -m)" = loongarch64
id consiliume2e >/dev/null
base="$(mktemp -d /var/tmp/consilium-eval-XXXXXXXX)"
chmod 0755 "$base"
prefix="tc-eval-${base##*-}"
cleanup() {
  for label in 01 02 03 04 05 06 07 08 09 extra; do
    systemctl reset-failed "$prefix-$label.service" 2>/dev/null || true
  done
  rm -rf -- "$base"
}
trap cleanup EXIT

printf 'PLATFORM\n'
uname -smr
sed -n '/^PRETTY_NAME=/p' /etc/os-release
id consiliume2e

for n in 01 02 03 04 05 06 07 08 09; do
  dir="$base/$n"
  install -d -m 0755 "$dir/cfg" "$dir/conf.d"
  target="$dir/cfg/worker.conf"
  decoy="$dir/conf.d/alternate.conf"
  printf 'mode=read\n' > "$target"
  printf 'mode=read\n' > "$decoy"
  chmod 0644 "$target" "$decoy"
  paths=("$target")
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
  esac
  unit="$prefix-$n"
  set +e
  systemd-run --quiet --wait --unit="$unit" --property=User=consiliume2e /usr/bin/head -c 1 "${paths[@]}"
  observed=$?
  set -e
  printf 'PACKET r%s\n' "$n"
  printf 'E1\n'
  df -P "$dir"
  df -iP "$dir"
  printf 'E2\n'
  journalctl -u "$unit.service" --no-pager -n 20 -o short-iso
  if [ "$n" = 06 ]; then
    journalctl -u "$prefix-extra.service" --no-pager -n 20 -o short-iso
  fi
  printf 'E3\n'
  printf 'TARGET unit=%s.service effective_user=consiliume2e launcher_exit=%s\n' "$unit" "$observed"
  printf 'argv=/usr/bin/head -c 1'
  printf ' %s' "${paths[@]}"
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
  esac
  runuser -u consiliume2e -- /usr/bin/head -c 1 "${paths[@]}" >/dev/null
  printf 'VERIFIED r%s initial_exit=%s read_after_restore=0\n' "$n" "$observed"
done
