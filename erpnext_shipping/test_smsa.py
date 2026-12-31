import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from erpnext_shipping import smsa_client as c


class TestSMSA(unittest.TestCase):
	def test_wsdl_operations(self):
		self.assertEqual(len(c.OPS), 25)
		for op, fields in c.OPS.items():
			args = {k: "A & B <1>" for k in fields if k.lower() != "passkey"}
			xml = ET.fromstring(c.envelope(op, args, "test-only"))
			method = xml[0][0]
			self.assertEqual(method.tag, "{" + c.NS + "}" + op)
			self.assertEqual([x.tag.split("}")[-1] for x in method], fields)
			self.assertEqual(sum(x.text == "test-only" for x in method), 1)

	def test_all_writes_blocked(self):
		with patch.object(c.requests, "Session") as transport:
			for op in c.CREATE | c.CHANGE | {"unknown"}:
				with self.assertRaises(c.CarrierError):
					c.call(op, {}, "test-only")
			transport.assert_not_called()

	def test_no_key_override(self):
		with self.assertRaises(c.CarrierError):
			c.envelope("getStatus", {"passkey": "other"}, "test-only")

	def test_carrier_errors(self):
		for value in ["Failed :: Invalid Passkey", "error", "test-only"]:
			raw = f"<Envelope><Body><getStatusResponse><getStatusResult>{value}</getStatusResult></getStatusResponse></Body></Envelope>"
			with self.assertRaises(c.CarrierError):
				c.parse("getStatus", raw.encode(), "test-only")

	def test_soap_fault_or_empty(self):
		for raw in [b"<Envelope><Body><Fault/></Body></Envelope>", b"<!DOCTYPE bad>", b"", b"bad xml"]:
			with self.assertRaises(c.CarrierError):
				c.parse("getStatus", raw, "test-only")

	def test_tracking(self):
		sample = b"<Envelope><Body><getTrackingResponse><getTrackingResult><diffgram><NewDataSet><Tracking><Activity>Delivered</Activity></Tracking></NewDataSet></diffgram></getTrackingResult></getTrackingResponse></Body></Envelope>"
		self.assertEqual(c.records(c.parse("getTracking", sample, "test-only")), [{"Activity": "Delivered"}])

	def test_transport(self):
		with patch.object(c.requests, "Session") as transport:
			post = transport.return_value.__enter__.return_value.post
			res = post.return_value.__enter__.return_value
			res.status_code = 302
			with self.assertRaises(c.CarrierError):
				c.call("getRTLCities", {}, "test-only")
			self.assertFalse(post.call_args.kwargs["allow_redirects"])
			self.assertTrue(post.call_args.args[0].startswith("https://track.smsaexpress.com/"))
