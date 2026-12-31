var smsaLookups = {
  "getTracking": [
    "awbNo"
  ],
  "getTrackingwithRef": [
    "awbNo"
  ],
  "getStatus": [
    "awbNo"
  ],
  "getStatusByRef": [
    "refNo"
  ],
  "getTrackingByRef": [
    "refNo"
  ],
  "getShipUpdates": [
    "rowId"
  ],
  "getTrack": [
    "awbNo"
  ],
  "getShipmentUpdates": [
    "rowId"
  ],
  "getRTLCities": [],
  "getRTLRetails": [
    "cityCode"
  ],
  "getAllRetails": [],
  "getRTLRetailsTiming": [
    "cityCode"
  ],
  "getAllRetailsTiming": [],
  "getDeliveredShipments": [
    "fromDate",
    "ToDate"
  ],
  "getShipCharges": [
    "shipCity",
    "shipCntry",
    "destCity",
    "destCntry",
    "shipType",
    "codAmt",
    "weight"
  ]
};
frappe.ui.form.on("SMSA Settings",{
 refresh(frm){
  if(!frm.doc.enabled)return;
  frm.add_custom_button(__("Sync SMSA Cities"),async()=>{
   const {message:r}=await frappe.call({method:"erpnext_shipping.cities.sync",freeze:true});
   frappe.msgprint(__("Received {0}, added {1}, updated {2}, missing from source {3}",[r.received,r.added,r.updated,r.missing_from_source]));
  });
  Object.entries(smsaLookups).forEach(([operation,names])=>{
   const run=async(params)=>{
    const {message}=await frappe.call({method:"erpnext_shipping.smsa.lookup",args:{operation,params:JSON.stringify(params)},freeze:true});
    const rows=message.rows,keys=[...new Set(rows.flatMap(r=>Object.keys(r)))];
    const esc=v=>frappe.utils.escape_html(String(v??""));
    const d=new frappe.ui.Dialog({title:__(operation),size:"extra-large",fields:[{fieldtype:"Data",fieldname:"search",label:__("Filter")},{fieldtype:"HTML",fieldname:"results"}]});
    function render(){
     const q=(d.get_value("search")||"").toLowerCase();
     const data=rows.filter(r=>Object.values(r).join(" ").toLowerCase().includes(q));
     d.fields_dict.results.$wrapper.html("<p>"+esc(message.status)+" · "+data.length+"</p><div style='overflow:auto;max-height:55vh'><table class='table table-bordered'><tr>"+keys.map(k=>"<th>"+esc(k)+"</th>").join("")+"</tr>"+data.slice(0,500).map(r=>"<tr>"+keys.map(k=>"<td>"+esc(r[k])+"</td>").join("")+"</tr>").join("")+"</table></div>");
    }
    d.show();d.fields_dict.search.$input.on("input",render);render();
   };
   frm.add_custom_button(__(operation),()=>names.length?frappe.prompt(names.map(fieldname=>({fieldname,label:__(fieldname),fieldtype:"Data",reqd:1})),run,__(operation)):run({}),__("SMSA Queries"));
  });
 }
});
