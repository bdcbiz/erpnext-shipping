frappe.ready(async () => {
 const match=location.pathname.match(/^\/orders\/(.+?)\/?$/);
 const anchor=document.querySelector(".transaction-subheading");
 if(!match || !anchor || frappe.session.user==="Guest" || document.getElementById("smsa-status"))return;
 const {message:info}=await frappe.call({method:"erpnext_shipping.smsa.order_tracking",args:{order:decodeURIComponent(match[1])},type:"POST"});
 if(!info?.awb)return;
 const card=document.createElement("section");
 card.className="card mt-3 p-3";
 card.id="smsa-status";
 card.setAttribute("aria-label",__("SMSA Tracking"));
 const title=document.createElement("strong");
 title.textContent=__("SMSA Tracking");
 card.appendChild(title);
 const line=document.createElement("div");
 line.textContent=[info.awb,info.last_status||__(info.state),info.checked].filter(Boolean).join(" · ");
 card.appendChild(line);
 anchor.after(card);
});
