#!/bin/sh
# Fails when something that must not be public is in a tracked file: a key, a password, a WireGuard file, or the
# address of a real network. Run before every push; CI runs it too.
#
# Addresses allowed in examples: 10.8.0.x and 10.9.0.x (a VPN), 192.168.1.x (a home network), 192.168.246.x (GL's
# own USB networking), and names under example.com.
set -u
cd "$(dirname "$0")/.." || exit 2
bad=0
files=$(git ls-files | grep -vE '(^|/)go\.sum$|^tools/check-public\.sh$')
hit() { echo "NOT PUBLIC: $1"; echo "$2" | sed 's/^/    /'; bad=1; }

f=$(git ls-files | grep -E '\.(conf|key|pem|env)$|(^|/)\.env|(^|/)secrets/' || true)
[ -z "$f" ] || hit "a file that holds keys or passwords is tracked" "$f"

# shellcheck disable=SC2086
m=$(grep -nIE '[A-Za-z0-9+/]{43}=' $files || true)
[ -z "$m" ] || hit "something shaped like a WireGuard key" "$m"

# shellcheck disable=SC2086
m=$(grep -nIiE '(PrivateKey|PresharedKey|Passphrase|password)[[:space:]]*[=:][[:space:]]*[^[:space:]$<"`]{8,}' $files \
    | grep -vE 'the-(home|office)-password|\$\{?[a-z0-9_]+\}?|%s' || true)
[ -z "$m" ] || hit "a key or a password with a value" "$m"

# shellcheck disable=SC2086
m=$(grep -nIoE '\b(10\.[0-9]+\.[0-9]+\.[0-9]+|192\.168\.[0-9]+\.[0-9]+|172\.(1[6-9]|2[0-9]|3[01])\.[0-9]+\.[0-9]+)\b' $files \
    | grep -vE ':(10\.[89]\.0\.[0-9]+|192\.168\.1\.[0-9]+|192\.168\.246\.[0-9]+)$' || true)
[ -z "$m" ] || hit "a private address that is not one of the example ones" "$m"

# shellcheck disable=SC2086
m=$(grep -nIiE 'glddns|ddns\.net|duckdns|\.local\b' $files | grep -vE 'glkvm\.local' || true)
[ -z "$m" ] || hit "the name of a real host" "$m"

[ $bad = 0 ] && echo "check-public: nothing private found in $(echo "$files" | wc -l | tr -d ' ') files"
exit $bad
