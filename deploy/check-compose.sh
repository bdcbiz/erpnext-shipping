#!/bin/sh
# Run from the Compose project directory. No host ports and no scheduler.
set -eu
site=${1:?Specify the Frappe site}
case "$site" in *[!a-zA-Z0-9.-]*) exit 2;; esac
name="shipping-preflight-$$"
docker compose config -q
docker compose run --rm -T --no-deps -d --name "$name" backend >/dev/null
trap 'docker rm -f "$name" >/dev/null 2>&1 || true' EXIT
check_web() {
 docker exec -i "$name" env/bin/python - "$site" <<'PY'
import http.client
import json
import os
import sys
import time

import erpnext_shipping
import erpnext_shipping.smsa
import frappe

site = sys.argv[1]
os.chdir('sites')
frappe.init(site,sites_path='.')
frappe.connect()
try:
    assert 'erpnext_shipping' in frappe.get_installed_apps()
    assert frappe.get_meta('SMSA Settings').has_field('enabled')
    assert 'erpnext_shipping.smsa.validate_order' in frappe.get_hooks('doc_events')['Sales Order']['before_submit']
finally:
    frappe.destroy()
for attempt in range(35):
    try:
        conn=http.client.HTTPConnection('127.0.0.1',8000,timeout=5)
        conn.request('GET','/api/method/ping',headers={'Host':site,'X-Frappe-Site-Name':site})
        response=conn.getresponse()
        if response.status == 200 and json.loads(response.read()).get('message') == 'pong':
            print('Shipping import, site hooks and web startup verified',response.status)
            break
    except OSError:
        pass
    time.sleep(1)
else:
    raise SystemExit('Web startup check failed')
PY
}
check_web
docker restart "$name" >/dev/null
check_web
