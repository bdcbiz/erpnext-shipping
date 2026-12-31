frappe.ui.form.on("SMSA Dispatch",{
 refresh(frm){
  if(!frm.doc.awb){
   if(frappe.user.has_role("System Manager")) frm.add_custom_button(__("Recover by Reference"),async()=>{
    await frappe.call({method:"erpnext_shipping.smsa.reconcile",args:{reference:frm.doc.name},freeze:true});
    await frm.reload_doc();
   });
   return;
  }
  const run=async(operation,reason="")=>{
   await frappe.call({method:"erpnext_shipping.smsa.action",args:{reference:frm.doc.name,operation,reason},freeze:true});
   await frm.reload_doc();
  };
  const prompt=(op,label)=>frappe.prompt([{fieldname:"reason",fieldtype:"Data",label:__(label),reqd:1}],v=>run(op,v.reason));
  frm.add_custom_button(__("Refresh Tracking"),()=>run("track"));
  frm.add_custom_button(__("Standard PDF"),()=>run("getPDF"),__("Labels"));
  frm.add_custom_button(__("Sino PDF"),()=>run("getPDFSino"),__("Labels"));
  frm.add_custom_button(__("Forwarder PDF"),()=>prompt("getPDFBr","Forwarder"),__("Labels"));
  if(!frappe.user.has_role("System Manager"))return;
  if(frm.doc.state==="Booked") frm.add_custom_button(__("Cancel Shipment"),()=>frappe.confirm(__("Cancel this live shipment?"),()=>prompt("cancelShipment","Cancellation Reason")),__("SMSA"));
  if(frm.doc.state==="Delivered") frm.add_custom_button(__("Return to Origin"),()=>frappe.confirm(__("Request a live return?"),()=>run("stoShipment")),__("SMSA"));
 }
});
