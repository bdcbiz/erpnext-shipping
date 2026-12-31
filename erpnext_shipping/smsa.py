"""SMSA service for submitted Shipments and paid Webshop orders."""

import base64
import hashlib
import json
import re

import frappe
from frappe import _
from frappe.utils import flt, now_datetime, today

from .cities import sa_country
from .smsa_client import CHANGE, CREATE, OPS, URL, CarrierError, call, records

DT = "SMSA Dispatch"
SETTINGS = "SMSA Settings"
PDF = {"getPDF", "getPDFSino", "getPDFBr"}
PUBLIC = {
	"getRTLCities",
	"getRTLRetails",
	"getRTLRetailsTiming",
	"getAllRetails",
	"getAllRetailsTiming",
	"getShipCharges",
}


def settings():
	return frappe.get_doc(SETTINGS)


def check(ok, message):
	if not ok:
		frappe.throw(_(message))


def operator():
	frappe.only_for(["System Manager", "Stock Manager"])


def send(op, data):
	d = settings()
	check(d.enabled and d.endpoint == URL, "SMSA is disabled or not configured")
	return call(
		op,
		data,
		d.get_password("passkey"),
		frappe.conf.get("smsa_https_proxy"),
		booking=bool(d.allow_booking and frappe.conf.get("smsa_live") == 1),
		changes=bool(d.allow_changes and frappe.conf.get("smsa_live") == 1),
	)


@frappe.whitelist(methods=["POST"])
def lookup(operation: str, params=None):
	# Account-wide history and arbitrary references are restricted to the administrator.
	if operation in PUBLIC:
		operator()
	else:
		frappe.only_for("System Manager")
	check(operation in OPS.keys() - CREATE - CHANGE - PDF, "Unsupported lookup")
	args = frappe.parse_json(params) if params else {}
	required = {k for k in OPS[operation] if k.lower() != "passkey"}
	check(
		isinstance(args, dict)
		and set(args) == required
		and all(isinstance(v, (int, float, str)) and 0 < len(str(v)) <= 100 for v in args.values()),
		"Check SMSA parameters",
	)
	try:
		result = send(operation, args)
	except CarrierError as e:
		frappe.throw(str(e))
	return {
		"status": result.findtext("RequestStatus") or (result.text or "").strip(),
		"rows": records(result),
	}


def location(name):
	check(name, "Missing address")
	a = frappe.get_doc("Address", name)
	check(a.country == sa_country() and a.city and a.address_line1, "A Saudi city and street are required")
	return a


def source(kind, name):
	check(kind in ("Sales Order", "Shipment"), "Unsupported shipment source")
	doc = frappe.get_doc(kind, name)
	check(doc.docstatus == 1, "Submit the document first")
	if kind == "Shipment":
		check(
			doc.pickup_company == settings().company and doc.delivery_to_type == "Customer",
			"Check shipment company and recipient",
		)
		origin = location(doc.pickup_address_name)
		dest = location(doc.delivery_address_name)
		weight = sum(flt(p.weight) * int(p.count or 1) for p in doc.shipment_parcel)
		pieces = sum(int(p.count or 1) for p in doc.shipment_parcel)
		recipient = doc.delivery_customer
		content = doc.description_of_content
		contact = (
			frappe.db.get_value("Contact", doc.delivery_contact_name, ["mobile_no", "phone"], as_dict=True)
			if doc.delivery_contact_name
			else {}
		)
		phone = dest.phone or (contact or {}).get("mobile_no") or (contact or {}).get("phone")
	else:
		validate_order(doc)
		origin = location(settings().origin)
		dest = location(doc.shipping_address_name)
		weight = doc.total_net_weight
		pieces = 1
		recipient = doc.customer_name
		phone = dest.phone or doc.contact_mobile
		content = ", ".join(x.item_name for x in doc.items)[:180]
	check(flt(weight) > 0 and pieces > 0, "Enter actual parcel weight in kg and package count")
	return doc, origin, dest, weight, pieces, recipient, phone, content


@frappe.whitelist(methods=["POST"])
def quote(shipment: str):
	operator()
	frappe.get_doc("Shipment", shipment).check_permission("read")
	_, a, b, w, *_ = source("Shipment", shipment)
	return rate(a, b, w)


def rate(a, b, w):
	check(flt(w) > 0, "Weight in kg required")
	try:
		result = {
			"rows": records(
				send(
					"getShipCharges",
					{
						"shipCity": a.city,
						"shipCntry": "SAU",
						"destCity": b.city,
						"destCntry": "SAU",
						"shipType": "DLV",
						"codAmt": 0,
						"weight": w,
					},
				)
			)
		}
	except CarrierError as exc:
		frappe.throw(str(exc))
	row = next(
		(v for v in result["rows"] if v.get("ShipChargesCurr") == "SAR" and flt(v.get("ShipCharges")) > 0),
		None,
	)
	check(row, "No confirmed SMSA rate in SAR")
	return row


def cart_price(doc, method=None):
	if not doc.shipping_rule or doc.order_type != "Shopping Cart":
		return
	d = settings()
	if d.shipping_rule != doc.shipping_rule or d.pricing != "SMSA Live Rate":
		return
	check(d.enabled and d.origin and doc.company == d.company and doc.currency == "SAR", "SMSA not ready")
	rule = frappe.get_doc("Shipping Rule", d.shipping_rule)
	fees = [t for t in doc.taxes if t.account_head == rule.account and t.charge_type == "Actual"]
	check(len(fees) == 1, "Use a dedicated SMSA shipping account")
	fees[0].tax_amount = flt(
		rate(location(d.origin), location(doc.shipping_address_name), doc.total_net_weight)["ShipCharges"], 2
	)
	doc.calculate_taxes_and_totals()


def validate_order(doc, method=None):
	d = settings()
	if not d.shipping_rule or doc.shipping_rule != d.shipping_rule:
		if doc.doctype == "Sales Order" and not method:
			frappe.throw(_("Select the configured SMSA rule"))
		return
	rule = frappe.get_doc("Shipping Rule", d.shipping_rule)
	check(
		d.enabled
		and d.origin
		and not rule.disabled
		and rule.company == doc.company == d.company
		and doc.currency == "SAR",
		"Check SMSA company, origin and currency",
	)
	check(
		rule.shipping_rule_type == "Selling" and rule.calculate_based_on == "Fixed",
		"Use a fixed selling rule for SMSA",
	)
	fees = [t for t in doc.taxes if t.account_head == rule.account and t.charge_type == "Actual"]
	amount = flt(rule.shipping_amount, 2)
	if d.pricing == "SMSA Live Rate":
		if method:
			amount = flt(
				rate(location(d.origin), location(doc.shipping_address_name), doc.total_net_weight)[
					"ShipCharges"
				],
				2,
			)
		elif fees:
			amount = flt(fees[0].tax_amount, 2)
	check(
		len(fees) == 1 and flt(fees[0].tax_amount, 2) == amount > 0,
		"Recalculate the SMSA charge before payment",
	)
	check(
		doc.order_type == "Shopping Cart"
		and flt(doc.total_net_weight) > 0
		and all(
			(x.weight_uom or "").lower() in ("kg", "kilogram") and flt(x.weight_per_unit) > 0
			for x in doc.items
		),
		"Set Webshop weights in kg",
	)
	dest = location(doc.shipping_address_name)
	check(dest.phone or doc.contact_mobile, "Recipient phone is required")


def settles_order(line, order, amount):
	if flt(line.allocated_amount, 2) != flt(amount, 2):
		return False
	if line.reference_doctype == "Sales Order":
		return line.reference_name == order.name
	if line.reference_doctype != "Sales Invoice":
		return False
	invoice = frappe.get_doc("Sales Invoice", line.reference_name)
	return (
		invoice.docstatus == 1
		and not invoice.is_return
		and invoice.company == order.company
		and invoice.customer == order.customer
		and invoice.currency == order.currency
		and flt(invoice.rounded_total or invoice.grand_total, 2) == flt(amount, 2)
		and {i.sales_order for i in invoice.items} == {order.name}
	)


def paid(tx):
	if not (tx and tx.environment == "Live" and tx.status == "Paid" and tx.payment_id and tx.payment_entry):
		return None
	pr = frappe.get_doc("Payment Request", tx.payment_request)
	if pr.reference_doctype != "Sales Order" or pr.payment_gateway != "HyperPay" or pr.docstatus != 1:
		return None
	order = frappe.get_doc("Sales Order", pr.reference_name)
	d = settings()
	if (
		not d.shipping_rule
		or order.shipping_rule != d.shipping_rule
		or order.docstatus != 1
		or order.status in ("Cancelled", "Closed", "On Hold", "Completed")
	):
		return None
	entry = frappe.get_doc("Payment Entry", tx.payment_entry)
	if (
		entry.docstatus == 1
		and entry.company == order.company == d.company
		and entry.party == order.customer
		and entry.payment_type == "Receive"
		and order.currency == tx.currency == pr.currency == "SAR"
		and flt(tx.amount, 2)
		== flt(order.rounded_total or order.grand_total, 2)
		== flt(pr.grand_total, 2)
		> 0
		and any(settles_order(x, order, tx.amount) for x in entry.references)
	):
		return order.name


def on_payment(doc, method=None):
	if (
		doc.status == "Paid"
		and doc.environment == "Live"
		and frappe.conf.get("smsa_live") == 1
		and settings().auto_book
	):
		frappe.enqueue("erpnext_shipping.smsa.book_paid", tx_name=doc.name, enqueue_after_commit=True)


def book_paid(tx_name):
	if not settings().auto_book:
		return
	name = paid(frappe.get_doc("HyperPay Transaction", tx_name))
	if name:
		return book("Sales Order", name, "addShip")


def reference(kind, name):
	return "ERP" + hashlib.sha256((kind + "|" + name).encode()).hexdigest()[:22]


def payload(op, ref, values):
	_doc, a, b, w, pieces, recipient, phone, content = values
	check(
		phone and a.phone and content and recipient,
		"Complete sender, recipient, phone and parcel description",
	)
	data = {
		"refNo": ref,
		"sentDate": today(),
		"cName": recipient,
		"cntry": "SAU",
		"cCity": b.city,
		"cZip": b.pincode or "",
		"cMobile": phone,
		"cAddr1": b.address_line1,
		"cAddr2": b.address_line2 or "",
		"shipType": "DLV",
		"PCs": pieces,
		"weight": w,
		"codAmt": "0",
		"codCurr": "SAR",
		"itemDesc": content,
		"sName": a.address_title,
		"sContact": a.address_title,
		"sAddr1": a.address_line1,
		"sAddr2": a.address_line2 or "",
		"sCity": a.city,
		"sPhone": a.phone,
		"sCntry": "SAU",
	}
	return {k: v for k, v in data.items() if k in OPS[op]}


def attach_label(dispatch, encoded):
	binary = base64.b64decode("".join(encoded.split()), validate=True)
	if not binary.startswith(b"%PDF-"):
		raise CarrierError("Invalid shipping label")
	f = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": "SMSA-" + dispatch.name + ".pdf",
			"content": binary,
			"is_private": 1,
			"attached_to_doctype": DT,
			"attached_to_name": dispatch.name,
			"attached_to_field": "label_file",
		}
	).insert(ignore_permissions=True)
	dispatch.db_set("label_file", f.file_url)
	return f.file_url


def reserve(ref, kind, name):
	row = frappe.get_doc(
		{
			"doctype": DT,
			"reference": ref,
			"state": "Booking",
			"shipment": name if kind == "Shipment" else None,
			"sales_order": name if kind == "Sales Order" else None,
		}
	)
	row.insert(ignore_permissions=True)
	# Unique, durable reservation before the irreversible carrier call. Never retry ambiguous POSTs.
	frappe.db.commit()
	return row


def book(kind, name, op):
	d = settings()
	check(
		d.enabled and d.allow_booking and frappe.conf.get("smsa_live") == 1 and op in CREATE,
		"Live booking disabled",
	)
	ref = reference(kind, name)
	if frappe.db.exists(DT, ref):
		return ref
	values = source(kind, name)
	doc = values[0]
	if kind == "Shipment":
		check(
			not doc.shipment_id and not doc.awb_number and doc.status == "Submitted",
			"Shipment already booked",
		)
		for link in doc.shipment_delivery_note:
			orders = frappe.get_all(
				"Delivery Note Item", filters={"parent": link.delivery_note}, pluck="against_sales_order"
			)
			check(
				not any(
					x
					and d.shipping_rule
					and frappe.db.get_value("Sales Order", x, "shipping_rule") == d.shipping_rule
					for x in orders
				),
				"Book this Webshop order through its payment",
			)
	args = payload(op, ref, values)
	row = reserve(ref, kind, name)
	try:
		result = send(op, args)
		awb = (result.findtext("Response") or result.text or "").strip()
		if not re.fullmatch(r"[0-9]{8,24}", awb):
			raise CarrierError("Check carrier reference")
		row.db_set({"awb": awb, "state": "Booked", "result_note": "Booking accepted"})
		if row.shipment:
			frappe.db.set_value(
				"Shipment",
				name,
				{
					"service_provider": "SMSA",
					"carrier": "SMSA",
					"shipment_id": awb,
					"awb_number": awb,
					"status": "Booked",
					"tracking_status": "In Progress",
				},
			)
		frappe.db.commit()
	except Exception:
		frappe.db.rollback()
		frappe.db.set_value(
			DT,
			ref,
			{"state": "Review", "result_note": "Check reference with SMSA before any further booking"},
		)
		frappe.db.commit()
		return ref
	try:
		attach_label(row, result.findtext("aPDF") or send("getPDF", {"awbNo": awb}).text or "")
	except Exception:
		frappe.db.rollback()
		frappe.db.set_value(DT, ref, "result_note", "Booked. Retrieve label separately")
	return ref


@frappe.whitelist(methods=["POST"])
def create(shipment: str, operation: str = "addShip"):
	operator()
	frappe.get_doc("Shipment", shipment).check_permission("write")
	return book("Shipment", shipment, operation)


def sync(row):
	status = (send("getStatus", {"awbNo": row.awb}).text or "").strip()
	history = records(send("getTracking", {"awbNo": row.awb}))
	if not status or len(status) > 140:
		raise CarrierError("Check SMSA tracking status")
	final = {"delivered": "Delivered", "returned": "Returned", "lost": "Lost"}.get(
		status.lower(), "In Progress"
	)
	row.db_set(
		{
			"last_status": status,
			"checked": now_datetime(),
			"events": json.dumps(history, ensure_ascii=False, indent=2),
			"state": final if final != "In Progress" else row.state,
		}
	)
	if row.shipment:
		frappe.db.set_value(
			"Shipment", row.shipment, {"tracking_status": final, "tracking_status_info": status}
		)
		for item in frappe.get_doc("Shipment", row.shipment).shipment_delivery_note:
			frappe.db.set_value(
				"Delivery Note",
				item.delivery_note,
				{"tracking_number": row.awb, "tracking_status": final, "tracking_status_info": status},
			)
	return status


@frappe.whitelist(methods=["POST"])
def action(reference: str, operation: str, reason: str = ""):
	operator()
	row = frappe.get_doc(DT, reference, for_update=True)
	row.check_permission("read")
	check(row.awb, "No confirmed waybill")
	try:
		if operation == "track":
			return sync(row)
		if operation in PDF:
			args = {"awbNo": row.awb}
			if operation == "getPDFBr":
				check(reason, "Forwarder required")
				args["forwrdr"] = reason
			return attach_label(row, send(operation, args).text or "")
		frappe.only_for("System Manager")
		check(
			operation in CHANGE and settings().allow_changes and frappe.conf.get("smsa_live") == 1,
			"Changes disabled",
		)
		args = {"awbNo": row.awb}
		if operation == "cancelShipment":
			check(reason.strip() and row.state == "Booked", "Cancellation needs a reason and booked shipment")
			args["reas"] = reason
		else:
			check(row.state == "Delivered", "Only delivered shipments can be returned")
		row.db_set({"state": "Review", "result_note": operation + " pending confirmation"})
		frappe.db.commit()
		reply = (send(operation, args).text or "").strip()
		if reply.lower() in ("success", "cancelled", "canceled", "shipment cancelled") or (
			operation == "stoShipment" and reply.isdigit()
		):
			row.db_set(
				{
					"state": "Cancelled" if operation == "cancelShipment" else "Return requested",
					"result_note": reply,
				}
			)
		return row.state
	except CarrierError as exc:
		frappe.throw(str(exc))


@frappe.whitelist(methods=["POST"])
def order_tracking(order: str):
	doc = frappe.get_doc("Sales Order", order)
	from erpnext.controllers.website_list_for_contact import has_website_permission

	if frappe.session.user == "Guest" or not (
		doc.has_permission("read") or has_website_permission(doc, "read", frappe.session.user)
	):
		raise frappe.PermissionError
	return frappe.db.get_value(
		DT, {"sales_order": order}, ["awb", "state", "last_status", "checked"], as_dict=True
	)


def poll():
	if not settings().enabled:
		return
	for key in frappe.get_all(
		DT,
		filters={"state": ["in", ["Booked", "Return requested"]]},
		pluck="name",
		order_by="checked asc",
		limit=30,
	):
		try:
			sync(frappe.get_doc(DT, key))
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.db.set_value(DT, key, {"result_note": "Tracking failed", "checked": now_datetime()})
			frappe.db.commit()


@frappe.whitelist(methods=["POST"])
def reconcile(reference: str):
	frappe.only_for("System Manager")
	row = frappe.get_doc(DT, reference, for_update=True)
	check(row.state in ("Review", "Booking") and not row.awb, "Only unresolved bookings can be reconciled")
	try:
		rows = records(send("getTrackingByRef", {"refNo": row.name}))
	except CarrierError as exc:
		frappe.throw(str(exc))
	numbers = set()
	for event in rows:
		data = {k.lower(): v for k, v in event.items()}
		if data.get("refno", row.name) != row.name:
			continue
		awb = data.get("awbno") or data.get("awb")
		if awb and re.fullmatch(r"[0-9]{8,24}", awb):
			numbers.add(awb)
	check(len(numbers) == 1, "No unique SMSA waybill for this reference")
	awb = numbers.pop()
	check(not frappe.db.exists(DT, {"awb": awb}), "Waybill already assigned")
	if row.shipment:
		check(
			not frappe.db.get_value("Shipment", row.shipment, "awb_number", for_update=True),
			"Shipment already booked",
		)
		frappe.db.set_value(
			"Shipment",
			row.shipment,
			{
				"service_provider": "SMSA",
				"carrier": "SMSA",
				"shipment_id": awb,
				"awb_number": awb,
				"status": "Booked",
				"tracking_status": "In Progress",
			},
		)
	row.db_set({"awb": awb, "state": "Booked", "result_note": "Matched SMSA reference"})
	return row.name
