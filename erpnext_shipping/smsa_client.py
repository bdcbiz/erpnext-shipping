"""SMSA SECOM client. Operation names and ordered parameters from the provider WSDL."""

import json
from pathlib import Path
from xml.etree import ElementTree as ET

import requests

URL = "https://track.smsaexpress.com/SECOM/SMSAwebService.asmx"
NS = "http://track.smsaexpress.com/secom/"
SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
OPS = json.loads(Path(__file__).with_name("smsa_operations.json").read_text())
CREATE = {name for name in OPS if name.startswith("add")}
CHANGE = {"stoShipment", "cancelShipment"}
MAX_SIZE = 12 * 1024 * 1024


class CarrierError(Exception):
	pass


def envelope(op, params, key):
	fields = OPS[op]
	if not key or set(params) - {k for k in fields if k.lower() != "passkey"}:
		raise CarrierError("Invalid SMSA parameters")
	root = ET.Element(f"{{{SOAP}}}Envelope")
	body = ET.SubElement(root, f"{{{SOAP}}}Body")
	call = ET.SubElement(body, op, xmlns=NS)
	for k in fields:
		value = key if k.lower() == "passkey" else params.get(k)
		if value is not None:
			ET.SubElement(call, k).text = str(value)
	return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def parse(op, raw, key):
	if len(raw) > MAX_SIZE or b"<!DOCTYPE" in raw.upper():
		raise CarrierError("Invalid SMSA XML")
	try:
		root = ET.fromstring(raw)
	except ET.ParseError:
		raise CarrierError("Invalid SMSA response") from None
	for node in root.iter():
		node.tag = node.tag.split("}")[-1]
		if node.text and key in node.text:
			raise CarrierError("Unexpected SMSA response")
	result = root.find(f"Body/{op}Response/{op}Result")
	if result is None:
		raise CarrierError("Missing SMSA result")
	status = (result.findtext("RequestStatus") or result.text or "").strip()
	if "invalid pass" in status.lower():
		raise CarrierError("SMSA rejected the passkey for this operation")
	if status.lower().startswith(("fail", "error", "invalid")):
		raise CarrierError("SMSA rejected the request")
	return result


def call(op, params, key, proxy=None, *, booking=False, changes=False):
	if op not in OPS or (op in CREATE and not booking) or (op in CHANGE and not changes):
		raise CarrierError("SMSA operation disabled")
	try:
		with requests.Session() as session:
			session.trust_env = False
			with session.post(
				URL,
				data=envelope(op, params, key),
				headers={"SOAPAction": f'"{NS}{op}"', "Content-Type": "text/xml; charset=utf-8"},
				proxies={"https": proxy} if proxy else {},
				timeout=(6, 25),
				allow_redirects=False,
				stream=True,
			) as res:
				if res.status_code != 200:
					raise CarrierError("SMSA HTTP error")
				buf = bytearray()
				for block in res.iter_content(65536):
					buf.extend(block)
					if len(buf) > MAX_SIZE:
						raise CarrierError("Response too large")
		return parse(op, bytes(buf), key)
	except requests.RequestException:
		raise CarrierError("SMSA transport error") from None


def records(result):
	return [
		{e.tag: e.text or "" for e in row}
		for row in result.iter()
		if len(row) and all(not len(e) for e in row) and row.tag not in ("sequence", "schema", "choice")
	]
