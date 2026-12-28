#!/usr/bin/bash
# Compatibility wrapper: CT 100 disk paging now lives in guest-disk-alert.sh.
set -u
export CTIDS="${CTIDS:-100}"
exec /usr/local/sbin/guest-disk-alert.sh
