# SMSA SECOM for ERPNext 16

This fork selects SMSA in the Shipment form and scheduler. Upstream provider modules remain in the repository for migration compatibility. Leave them disabled. No carrier credentials, site URLs or customer records ship with the app.

## Installation

Install on Frappe and ERPNext v16 with Python 3.14. Use the main branch of this fork. Run bench get-app --branch main https://github.com/bdcbiz/erpnext-shipping and bench --site SITE install-app erpnext_shipping. Migrate, build assets and restart the web and worker processes during upgrades. Use the Webshop and HyperPay payments fork only for the automatic payment path. Ensure both sites and background workers use the same installed code.

1. Set Company and Passkey in SMSA Settings as System Manager. The endpoint is fixed to HTTPS. A site may set smsa_https_proxy to an approved outbound proxy. Only track.smsaexpress.com on port 443 is required. The HTTP namespace in SOAP is an XML identifier.
2. Enable queries. Verify cities, retail points, rates and account access independently. A directory response alone cannot confirm merchant permissions. Do not accept an empty result or failed rate as free delivery.
3. Select a Saudi sender Address including telephone. For Webshop, select a Selling Shipping Rule with Saudi Arabia in its countries, a dedicated shipping account, Actual charge, same company and SAR. Use Fixed and a positive approved rate. For SMSA Live Rate the rule must produce an Actual row that the cart replaces using the carrier quote. The order rechecks this amount before submission. Confirm item weights in kg, shipment contact and sender details. The sales order validation applies to the selected rule only. Other checkout flows remain independent.
4. Leave smsa_live absent or zero for staging. Never enable live options during simulation. Once production has been authorized, the site flag smsa_live must be numeric 1 plus explicit switches for booking, auto-booking and cancellations or returns. Ensure the scheduler and workers are active for production. Run bench --site SITE execute erpnext_shipping.smsa.poll for a manual tracking refresh. The hourly job handles up to 30 of the least recently checked open shipments per run. The dispatch form also refreshes individual shipments.
5. Book submitted domestic customer Shipments using the SMSA actions. Automatic Webshop dispatch requires a live Paid HyperPay Transaction after commit, a submitted matching Payment Request, and a submitted receipt allocated to the order or its matching invoice. Test and pending transactions never book. Webshop orders use one parcel and prepaid DLV, with order weight in kg. Use manual Shipment for multipiece dispatch outside this flow. No COD collection is requested for prepaid orders.
6. Open SMSA Dispatch for history, labels, carrier status, recovery and actions. A unique reference is reserved before sending the booking. On ambiguous responses recover by reference or consult the carrier. Never delete a reservation to retry an uncertain booking. A missing label is retrievable separately. A carrier return or cancellation does not refund payments, reverse stock, cancel ERP documents or create accounting entries. Dispatch state and source document status are separate. Customers can see the latest status on their own order page. Raw account-wide reports are restricted to System Manager.
7. For rollback first disable live operations and automatic booking. Retain existing waybills and reconcile open dispatches before removing the app. Do not uninstall with unresolved carrier actions.

## Contract and coverage

[Service directory](https://track.smsaexpress.com/SECOM/SMSAwebService.asmx) and [WSDL](https://track.smsaexpress.com/SECOM/SMSAwebService.asmx?WSDL) define the ordered request fields in erpnext_shipping/smsa_operations.json. The transport supports 25 operations. Account entitlement and data availability vary by operation.

| Purpose | Operations |
|---|---|
| Booking | addShipment, addShip, addShipMPS, addShipPDF, addShipmentDelv |
| Waybill documents | getPDF, getPDFBr, getPDFSino |
| Status and history | getStatus, getStatusByRef, getTracking, getTrackingwithRef, getTrackingByRef, getTrack |
| Account reports | getShipUpdates, getShipmentUpdates, getDeliveredShipments |
| Rates | getShipCharges |
| Cities, pickup points and hours | getRTLCities, getRTLRetails, getRTLRetailsTiming, getAllRetails, getAllRetailsTiming |
| Changes | cancelShipment, stoShipment |

Run python -m unittest erpnext_shipping.test_smsa in the bench environment. Tests validate request structure, key isolation, tracking response parsing and write guards without contacting a carrier. For end-to-end testing use a disposable site, isolate all outbound requests, simulate a paid invoice and duplicate confirmation and verify one dispatch. Never exercise live booking as a connectivity check.

## Saudi city suggestions

Use SMSA Settings → Sync SMSA Cities. This reads getRTLCities and maps each city to the existing Country with code sa. SMSA City is a carrier coverage directory, not a replacement for Address.city. The same route code can identify multiple cities. The sync normalizes whitespace and matches city names case-insensitively, rejects conflicting routes, and reports missing names without deleting them. Re-run on demand. Suggestions are optional for signed-in users in Address and the Webshop address dialog after selecting Saudi Arabia. No address values, field types, country records or sales territories are changed. Existing free-text and Arabic names remain valid. SMSA retail coverage alone does not guarantee delivery availability.

## Persistent container deployment

The app must be present when Gunicorn starts, including when it preloads Frappe. A reload alone may retain an old Python search path. Mount the full versioned checkout read-only at /home/frappe/frappe-bench/apps/erpnext_shipping and add that path to PYTHONPATH for backend and workers. Preserve other paths if already set. Mount the public directory on the frontend. Keep the bench site volume and apps.txt persistent. No manual in-container symlink is required. See deploy/compose.shipping.yaml for a Compose overlay example. Adapt service names to the deployment, and avoid duplicate mounts if these are already defined in the main project.

For each upgrade stage a clean checkout, check compatibility and migrate the target schema as applicable. From the project directory, run sh /path/to/checkout/deploy/check-compose.sh SITE with the same Compose files and environment that will be deployed. This requires an installed app and running database and cache. The check starts a temporary backend, checks the app, settings metadata, order validation hook and HTTP ping, restarts that container and repeats. It binds no public ports. Block rollout on failure. Recreate the app services when changing mounts or image and verify an authenticated page. Retain the previous release and config for rollback.
