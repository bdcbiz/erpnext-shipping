frappe.ui.form.on("Sales Order",{
 refresh(frm){
  if(frm.doc.docstatus===1 && frm.doc.shipping_rule)frm.add_custom_button(__("SMSA Tracking"),async()=>{
   const {message}=await frappe.call({method:"erpnext_shipping.smsa.order_tracking",args:{order:frm.doc.name}});
   frappe.msgprint(message?frappe.utils.escape_html([message.awb,message.state,message.last_status,message.checked].filter(Boolean).join(" · ")):__("No SMSA dispatch yet."));
  });
 }
});
