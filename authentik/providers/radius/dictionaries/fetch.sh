#!/usr/bin/env bash
# Fetch the RFC dictionaries included by ./dictionary from FreeRADIUS.
# Uses v3.2.x, as pyrad can't parse the v4 dictionary format.
set -euo pipefail
cd "$(dirname "$0")"
for f in $(grep -oE '^\$INCLUDE dictionary\.rfc[0-9]+' dictionary | cut -d' ' -f2); do
    curl -fsSL -o "$f" "https://raw.githubusercontent.com/FreeRADIUS/freeradius-server/v3.2.x/share/$f"
done
