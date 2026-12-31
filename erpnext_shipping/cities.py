"""Carrier coverage for Saudi addresses. Never write to Address, Country or Territory."""

import re
import unicodedata

import frappe

from .smsa_client import call, records

DT = "SMSA City"


def normalize(value):
	return " ".join(unicodedata.normalize("NFC", value).split()).casefold()


def sa_country():
	matches = frappe.get_all("Country", filters={"code": "sa"}, pluck="name")
	if len(matches) != 1:
		frappe.throw("Expected one Saudi Arabia record in Country")
	return matches[0]


def parse_rows(rows):
	result = {}
	for r in rows:
		city = " ".join(r.get("rCity", "").split())
		code = r.get("routCode", "").strip().upper()
		if not re.fullmatch(r"[A-Za-z][A-Za-z .'-]{0,119}", city) or not re.fullmatch("[A-Z0-9]{3,8}", code):
			frappe.throw("Unexpected SMSA city or route")
		key = normalize(city)
		if key in result and result[key][1] != code:
			frappe.throw("Conflicting routes for the same SMSA city")
		result[key] = (city, code)
	if not result:
		frappe.throw("Empty SMSA city response")
	return result


@frappe.whitelist(methods=["POST"])
def sync():
	frappe.only_for("System Manager")
	country = sa_country()
	d = frappe.get_doc("SMSA Settings")
	if not d.enabled:
		frappe.throw("Enable SMSA queries first")
	rows = records(call("getRTLCities", {}, d.get_password("passkey"), frappe.conf.get("smsa_https_proxy")))
	source = parse_rows(rows)
	existing = frappe.get_all(DT, filters={"country": country}, fields=["name", "city_name", "route_code"])
	index = {normalize(r.city_name): r for r in existing}
	if len(index) != len(existing):
		frappe.throw("Duplicate SMSA city names")
	added = updated = 0
	for key, (city, code) in source.items():
		old = index.get(key)
		if not old:
			frappe.get_doc(dict(doctype=DT, country=country, city_name=city, route_code=code)).insert(
				ignore_permissions=True
			)
			added += 1
		elif old.route_code != code:
			frappe.db.set_value(DT, old.name, "route_code", code)
			updated += 1
	return {
		"received": len(source),
		"added": added,
		"updated": updated,
		"missing_from_source": len(index.keys() - source.keys()),
	}


@frappe.whitelist()
def suggestions():
	if frappe.session.user == "Guest":
		raise frappe.PermissionError
	country = sa_country()
	return {
		"country": country,
		"cities": frappe.get_all(
			DT, filters={"country": country}, pluck="city_name", order_by="city_name asc"
		),
	}
