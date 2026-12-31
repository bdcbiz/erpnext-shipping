frappe.ui.form.on("Shipment", {
 refresh(frm) {
  if(frm.doc.docstatus!==1) return;
  const group=__("SMSA");
  const open=name=>frappe.set_route("Form","SMSA Dispatch",name);
  if(frm.doc.service_provider==="SMSA" || !frm.doc.shipment_id){
   frm.add_custom_button(__("Open Dispatch"),async ()=>{
    const {message}=await frappe.db.get_value("SMSA Dispatch",{shipment:frm.doc.name},"name");
    if(message?.name)open(message.name); else frappe.msgprint(__("No SMSA dispatch yet."));
   },group);
  }
  if(frm.doc.shipment_id) return;
  frm.add_custom_button(__("Get SMSA Rate"),async ()=>{
   const {message}=await frappe.call({method:"erpnext_shipping.smsa.quote",args:{shipment:frm.doc.name},freeze:true});
   frappe.msgprint(format_currency(Number(message.ShipCharges),"SAR"));
  },group);
  frm.add_custom_button(__("Book Shipment"),()=>frappe.prompt([
   {fieldname:"operation",label:__("Service"),fieldtype:"Select",options:"addShip\naddShipMPS\naddShipPDF\naddShipment\naddShipmentDelv",reqd:1}
  ],values=>frappe.confirm(__("Create a live SMSA shipment?"),async ()=>{
   const {message}=await frappe.call({method:"erpnext_shipping.smsa.create",args:{shipment:frm.doc.name,...values},freeze:true});
   open(message);
  }),__("SMSA booking")),group);
 }
});
