import frappe
from frappe.model.document import Document
from erpnext_shipping.smsa_client import URL


class SMSASettings(Document):
	def validate(self):
		self.endpoint = URL
		if self.enabled and (not self.passkey or not self.company):
			frappe.throw("Company and SMSA Passkey required")
		if (self.allow_booking or self.allow_changes or self.auto_book) and frappe.conf.get("smsa_live") != 1:
			frappe.throw("Live SMSA operations are disabled on this site")
		if self.auto_book and not (
			self.shipping_rule and self.origin and self.allow_booking and self.enabled
		):
			frappe.throw("Set SMSA shipping rule, sender and booking permissions")
