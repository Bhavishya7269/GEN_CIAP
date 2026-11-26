async function api(path, method='GET', payload) {
  const csrf = document.querySelector('[name=csrfmiddlewaretoken]').value;
  const response = await fetch('/api/v1/'+path,{method, headers:{'Content-Type':'application/json','X-CSRFToken':csrf},body:payload===undefined?undefined:JSON.stringify(payload)});
  if(response.status===204) return null;
  const result = await response.json();
  if(!response.ok) throw Error(typeof result.error.message==='string'?result.error.message:JSON.stringify(result.error.message));
  return result.data;
}
