# Temporary: tries the packed app on GitHub's Mac. $1 says which part.
set -u
app=/Applications/Lamplighter.app
front="$app/Contents/Helpers/lamplighter"
state="$HOME/Library/Application Support/Lamplighter"
label=io.github.atharv6f.lamplighter.service
id=io.github.atharv6f.lamplighter
say() { echo "==== $(date +%T) $*"; }
pid() { launchctl print "gui/$(id -u)/$label" 2>/dev/null | awk '$1=="pid"{print $3}'; }
running() { "$front" service status --json 2>/dev/null | grep -q '"running":true'; }
wait_for() { # name, tries, command
  name=$1; n=$2; shift 2
  while [ "$n" -gt 0 ]; do # Kills the updater or the app in the middle of each update, and opens the app
# again as its owner would.
cutter() { turn=0
  while sleep 0.05; do a=$(pgrep -x Autoupdate | head -1)
    if [ -n "$a" ]; then turn=$((turn+1)); sleep "0.$((RANDOM % 10))"
      if [ $((turn % 2)) = 0 ]; then kill -9 "$a" && echo "$turn cut Autoupdate"; else pkill -9 -x Lamplighter && echo "$turn cut the app"; fi
      sleep 12; fi
    pgrep -x Lamplighter >/dev/null || pgrep -x Autoupdate >/dev/null || { sleep 2; pgrep -x Lamplighter >/dev/null || open -g "$app"; }
  done; }
cutoffs() { cutter >/tmp/cutter.log 2>&1 & c=$!; updates "$1"; kill $c; cat /tmp/cutter.log; }
# The service reads a guarded folder, and the question is photographed.
question() {
  rm -rf "$app" "$state" "$HOME/.lamplighter"; ditto mac/build/installed/Lamplighter.app "$app"; defaults write $id serviceRuns -bool true
  main=$(ls "$app"/Contents/Resources/service/python/lib/*/site-packages/lamplighter/app/main.py); rm -f "$(dirname "$main")"/__pycache__/main.*
  printf '\nimport threading as _t, os as _o\n_t.Timer(3, lambda: print("documents", _o.listdir(_o.path.expanduser("~/Documents")), flush=True)).start()\n' >> "$main"
  uv run python -c "from pathlib import Path; from scripts.pack import mac_files; mac_files.sign(Path('$app'), 'Lamplighter Try')"
  touch "$HOME/Documents/made-up.txt"; tccutil reset SystemPolicyDocumentsFolder || true
  open -g "$app"; sleep 25; mkdir -p /tmp/shots; screencapture -x /tmp/shots/question.png; ls -la /tmp/shots
  log show --last 2m --style compact --predicate 'subsystem == "com.apple.TCC"' | grep -i "lamplighter" | tail -40
  tail -n 20 "$HOME/Library/Logs/Lamplighter"/*.log; }
"$@" && { say "OK $name"; return 0; }; n=$((n-1)); sleep 1; done
  say "NOT $name"; return 1; }
new_pid() { now=$(pid); [ -n "$now" ] && [ "$now" != "$1" ]; }
fails() { say FAILED; tail -n 40 "$HOME/Library/Logs/Lamplighter"/*.log; launchctl print "gui/$(id -u)/$label" | head -40; exit 1; }
identity() {
  cd /tmp && cat > c.cnf <<'C'
[req]
distinguished_name=d
x509_extensions=v
prompt=no
[d]
CN=Lamplighter Try
[v]
keyUsage=critical,digitalSignature
extendedKeyUsage=critical,codeSigning
basicConstraints=critical,CA:false
C
  openssl req -x509 -newkey rsa:2048 -nodes -keyout k.pem -out c.pem -days 30 -config c.cnf 2>/dev/null
  openssl pkcs12 -export -legacy -inkey k.pem -in c.pem -out c.p12 -passout pass:try 2>/dev/null || openssl pkcs12 -export -inkey k.pem -in c.pem -out c.p12 -passout pass:try
  security create-keychain -p try try.keychain
  security unlock-keychain -p try try.keychain
  security set-keychain-settings try.keychain
  security import c.p12 -k try.keychain -P try -T /usr/bin/codesign
  security set-key-partition-list -S apple-tool:,apple: -s -k try try.keychain >/dev/null
  security list-keychains -d user -s try.keychain "$(security default-keychain | tr -d ' "')"
  sudo security add-trusted-cert -d -r trustRoot -p codeSign -k /Library/Keychains/System.keychain c.pem
  security find-identity -v -p codesigning; }
service() {
  ditto mac/build/installed/Lamplighter.app "$app"
  defaults write $id serviceRuns -bool true
  say first open; open -g "$app"
  wait_for "the app started its service" 60 running || fails
  wait_for "the version is written down as working" 60 test -s "$state/accepted" || fails
  wait_for "a copy of the app is kept" 30 test -d "$state/last-good-app"
  cat "$state/accepted"; old=$(pid); say kill "$old"; kill -9 "$old"
  wait_for "macOS started it again" 30 new_pid "$old" || fails
  wait_for "it serves again" 40 running || fails
  say quit the app; osascript -e "tell application id \"$id\" to quit" || pkill -x Lamplighter; sleep 3
  pgrep -lx Lamplighter; running && say "OK the service outlives the app" || fails
  say stop by the front program; "$front" service stop; "$front" service status --json
  say open again; open -g "$app"; wait_for "it serves" 40 running
  say in the Trash; pkill -x Lamplighter; sleep 1
  mkdir -p "$HOME/.Trash"; mv "$app" "$HOME/.Trash/"; sleep 5
  launchctl print "gui/$(id -u)/$label" | grep -E "state|pid|program|path|last exit"; old=$(pid)
  say "serves from the Trash?"; "$HOME/.Trash/Lamplighter.app/Contents/Helpers/lamplighter" service status --json
  kill -9 "$old"; sleep 20
  launchctl print "gui/$(id -u)/$label" | grep -E "state|pid|program|path|last exit"
  say put it back; mv "$HOME/.Trash/Lamplighter.app" "$app"; open -g "$app"
  wait_for "it serves after it came back" 60 running || fails
  say dragged over; pkill -x Lamplighter; sleep 1; rm -rf "$app"; ditto mac/build/installed/Lamplighter.app "$app"; sleep 3
  launchctl print "gui/$(id -u)/$label" | grep -E "state|pid|last exit"
  open -g "$app"; sleep 5; wait_for "it serves after a copy was dragged over" 60 running || fails
  pkill -x Lamplighter; launchctl bootout "gui/$(id -u)/$label"; rm -rf "$app" "$state" "$HOME/.lamplighter"; }
updates() {
  pkill -x Lamplighter; launchctl bootout "gui/$(id -u)/$label"; sleep 2; rm -rf "$state" "$HOME/.lamplighter" "$HOME/update-try.log"
  uv run python scripts/pack/try_updates.py make "$1" || exit 1
  (cd /tmp/site && python3 -m http.server 8123 --bind 127.0.0.1 >/tmp/server.log 2>&1 &) 
  rm -rf "$app"; ditto /tmp/first/Lamplighter.app "$app"; defaults write $id serviceRuns -bool true
  open -g "$app"; last=$((9 + $1)); n=$((60 * $1 + 240))
  while [ $n -gt 0 ]; do grep -q "^[^ ]* $last still here" "$HOME/update-try.log" 2>/dev/null && [ -s "$state/failed" ] && break
    n=$((n-5)); sleep 5; done
  cat "$HOME/update-try.log"; cat /tmp/server.log | tail -50
  for f in accepted failed trial; do echo "$f: $(cat "$state/$f" 2>/dev/null)"; done
  plutil -extract CFBundleVersion raw "$app/Contents/Info.plist"; running && say "OK serves at the end"
  codesign --verify --deep --strict "$app" && say "OK whole"; ls "$state" "$HOME/.lamplighter"
  log show --last 30m --style compact --predicate 'process == "Autoupdate" OR subsystem CONTAINS "parkle"' | tail -60
  tail -n 60 "$HOME/Library/Logs/Lamplighter"/*.log; }
# Kills the updater or the app in the middle of each update, and opens the app
# again as its owner would.
cutter() { turn=0
  while sleep 0.05; do a=$(pgrep -x Autoupdate | head -1)
    if [ -n "$a" ]; then turn=$((turn+1)); sleep "0.$((RANDOM % 10))"
      if [ $((turn % 2)) = 0 ]; then kill -9 "$a" && echo "$turn cut Autoupdate"; else pkill -9 -x Lamplighter && echo "$turn cut the app"; fi
      sleep 12; fi
    pgrep -x Lamplighter >/dev/null || pgrep -x Autoupdate >/dev/null || { sleep 2; pgrep -x Lamplighter >/dev/null || open -g "$app"; }
  done; }
cutoffs() { cutter >/tmp/cutter.log 2>&1 & c=$!; updates "$1"; kill $c; cat /tmp/cutter.log; }
# The service reads a guarded folder, and the question is photographed.
question() {
  rm -rf "$app" "$state" "$HOME/.lamplighter"; ditto mac/build/installed/Lamplighter.app "$app"; defaults write $id serviceRuns -bool true
  main=$(ls "$app"/Contents/Resources/service/python/lib/*/site-packages/lamplighter/app/main.py); rm -f "$(dirname "$main")"/__pycache__/main.*
  printf '\nimport threading as _t, os as _o\n_t.Timer(3, lambda: print("documents", _o.listdir(_o.path.expanduser("~/Documents")), flush=True)).start()\n' >> "$main"
  uv run python -c "from pathlib import Path; from scripts.pack import mac_files; mac_files.sign(Path('$app'), 'Lamplighter Try')"
  touch "$HOME/Documents/made-up.txt"; tccutil reset SystemPolicyDocumentsFolder || true
  open -g "$app"; sleep 25; mkdir -p /tmp/shots; screencapture -x /tmp/shots/question.png; ls -la /tmp/shots
  log show --last 2m --style compact --predicate 'subsystem == "com.apple.TCC"' | grep -i "lamplighter" | tail -40
  tail -n 20 "$HOME/Library/Logs/Lamplighter"/*.log; }
"$@"
