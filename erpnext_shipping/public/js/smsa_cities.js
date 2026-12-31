// Native suggestions only. Never replace the Address field or assign its value.
(() => {
 let loading;
 let seq=0;
 document.addEventListener("focusin", async (event) => {
  const city=event.target;
  if (!(city instanceof HTMLInputElement) || city.dataset.fieldname!=="city") return;
  const scope=city.closest(".modal, .form-layout");
  if (!scope || (scope.classList.contains("form-layout") && window.cur_frm?.doctype!=="Address")) return;
  const country=scope.querySelector('input[data-fieldname="country"]');
  if (!country || (city.hasAttribute("list") && !city.dataset.smsaList)) return;
  if (city.dataset.smsaList) city.removeAttribute("list");
  if (!country.value || frappe.session.user==="Guest") return;
  try {
   loading ||= frappe.call({method:"erpnext_shipping.cities.suggestions",type:"GET"});
   const {message:result}=await loading;
   if(!city.isConnected || country.value!==result.country || !result.cities.length) return;
   if(!city.dataset.smsaList){
    const list=document.createElement("datalist");
    list.id="smsa-city-options-"+(++seq);
    for(const value of result.cities)list.append(new Option(value,value));
    city.after(list);
    city.dataset.smsaList=list.id;
    country.addEventListener("input",()=>city.removeAttribute("list"));
    country.addEventListener("change",()=>city.removeAttribute("list"));
   }
   city.setAttribute("list",city.dataset.smsaList);
  }catch{loading=null;}
 });
})();
