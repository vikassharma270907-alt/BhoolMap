"use strict"
const $ = sel => document.querySelector(sel)
function el(tag, text, cls){
  const node=document.createElement(tag)
  if(text!=null) node.textContent=text
  if(cls) node.className=cls
  return node
}
let state, timer, busy=false
async function api(path,data){
  const response=await fetch("/api/"+path, data ? {method:"POST", headers:{"Content-Type":"application/json"},body:JSON.stringify(data)} : {cache:"no-store"})
  const result=await response.json()
  if(!response.ok) throw new Error(typeof result.detail==="string"?result.detail:"Check your entries and try again.")
  return result
}
async function run(message,task){
  if(busy) return
  clearTimeout(timer)
  busy=true
  $("#error").hidden=true
  $("#status").textContent=message
  if(message) $("#status").scrollIntoView({block:"nearest"})
  document.querySelectorAll("button").forEach(b=>b.disabled=true)
  try{ await task() }
  catch(error){
    $("#error span").textContent=error instanceof TypeError?"Connection lost. Reload to check your notebook.":error.message
    $("#error").hidden=false
    $("#error").scrollIntoView({block:"nearest"})
  }finally{
    busy=false
    $("#status").textContent=""
    document.querySelectorAll("button").forEach(b=>b.disabled=false)
  }
}
function show(id){
  document.querySelectorAll("main>section").forEach(node=>node.hidden=node.id!==id)
}
async function refresh(){
  state=await api("state")
  $("#name").textContent=state.name||""
  $("#user").hidden=!state.name
  if(!state.name){
    show("welcome")
    if(state.hosted) $("#login p").textContent="Choose a learner or enter chalk for the teacher view. Your demo class stays in this browser for seven days. Use fictional answers only."
    $("#login").reset()
    $("#exercise").reset()
    for(const selector of ["#history","#why div","#reasoning","#diagram","#help p","#help strong","#prompt","#expression"]){
      $(selector).replaceChildren()
    }
    return
  }
  if(state.status!=="ready"){
    show("sync")
    const pending=state.status==="pending"
    $("#sync h1").textContent=pending?"Learning from your work…":"Sync needs a retry"
    $("#sync p").textContent=pending?"Waiting for Geniffy to finish. This page updates automatically.":"Personalised practice is paused until your notes are available."
    $("#retry").hidden=pending
    if(pending) timer=setTimeout(()=>run("",async()=>{
      if(state.hosted) await api("sync",{})
      await refresh()
    }),state.hosted?650:3000)
    return
  }
  if(state.teacher){renderBatch();return}
  show("practice")
  renderPractice()
}
function action(message,path,data={}){
  run(message,async()=>{await api(path,data);show("");await refresh()})
}
$("#reload").onclick=()=>run("Opening notebook…",refresh)
$("#retry").onclick=()=>action("Retrying…","retry")
$("#login").onsubmit=e=>{
  e.preventDefault()
  action("Opening notebook…","login",{code:$("#code").value.trim()})
}
$("#demo").onclick=e=>{
  if(e.target.tagName==="BUTTON") action("Opening notebook…","login",{code:e.target.textContent.toLowerCase()})
}
$("#logout").onclick=()=>action("Signing out…","logout")
function reasoning(){
  const group=el("fieldset")
  group.append(el("legend","How did you get there?"))
  const prompt=el("p","What happened to the bottom numbers? Pick the closest match or leave it open.")
  const confirm=el("label",null,"choice")
  const check=el("input")
  check.type="checkbox"
  check.name="confirmed"
  const summary=el("span")
  confirm.append(check,summary)
  prompt.hidden=confirm.hidden=true
  const labels={KEEP:"keeping the larger denominator",SCALE:"changing only the denominator",ADD:"adding both denominators"}
  for(const [code,text] of Object.entries({...state.reasons,"":"Another method or I’m unsure"})){
    const label=el("label",null,"choice")
    const radio=el("input")
    Object.assign(radio,{type:"radio",value:code,required:true,name:"code"})
    radio.onchange=()=>{
      prompt.hidden=!!code
      confirm.hidden=!code
      check.required=!!code
      check.checked=false
      summary.textContent="My method was "+labels[code]+". Save this reason."
    }
    label.append(radio,el("span",text))
    group.append(label)
  }
  const words=el("label","Your own explanation (optional)")
  const custom=el("textarea")
  custom.name="words"
  custom.maxLength=300
  custom.placeholder="Only fictional maths work. No personal details."
  words.append(custom)
  group.append(prompt,...(state.hosted?[]:[words]),confirm)
  return group
}
function dateLabel(value){
  const date=new Date(value)
  return isNaN(date) ? value : date.toLocaleString("en-IN",{dateStyle:"medium",timeStyle:"short",timeZone:"Asia/Kolkata"})+" IST"
}
function renderPractice(){
  const q=state.question
  const form=$("#exercise")
  form.reset()
  $("#prompt").textContent=q.prompt
  $("#expression").replaceChildren()
  $("#expression").setAttribute("aria-label",q.expression)
  for(const token of q.expression.split(" ")){
    const term=el("span",token)
    if(token.includes("/")){
      term.className="frac"
      term.replaceChildren(...token.split("/").map(n=>el("span",n)))
    }
    $("#expression").append(term)
  }
  // Only the authored server-side bank supplies SVG. Memory is always plain text.
  $("#diagram").innerHTML=q.svg
  $("#help").hidden=true
  $("#hint").hidden=false
  $("#reasoning").replaceChildren()
  if(q.id==="initial") $("#reasoning").append(reasoning())
  const why=$("#why div")
  const a=state.active
  why.replaceChildren()
  if(a){
    why.append(el("p",dateLabel(a.day)+" · You answered "+a.answer),el("p",a.reason))
    const rules={KEEP:"Put both fractions in equal units before adding.",SCALE:"Scale both numbers by the same factor.",ADD:"Keep the denominator when the pieces are the same size."}
    why.append(el("strong",rules[a.code]))
    const change=el("button","Edit explanation","link")
    const edit=el("form")
    const save=el("button","Update explanation","primary")
    edit.append(reasoning(),save)
    edit.hidden=true
    change.onclick=()=>{
      edit.hidden=!edit.hidden
      change.textContent=edit.hidden?"Edit explanation":"Cancel edit"
      if(!edit.hidden) edit.querySelector("input").focus()
    }
    edit.onsubmit=e=>{
      e.preventDefault()
      const data=new FormData(edit)
      const code=data.get("code")
      action("Updating your explanation…","dispute",{code,reason:data.get("words").trim()||state.reasons[code]||"",confirmed:data.has("confirmed"),token:q.token})
    }
    why.append(el("div"),change,edit,el("p",state.streak+" of 2 independent checks. Answer two different questions correctly in a row without hints to finish this practice."))
  }else why.append(el("p",q.id==="initial"?"Start with a short sum. Your explanation helps us choose what to practise next.":"Your next topic is comparing fractions. Use the two strips to help you."))
  const list=$("#history")
  list.replaceChildren()
  if(!state.history.length) list.append(el("p","Your attempts will appear here."))
  for(const item of state.history){
    const row=el("article")
    row.append(el("small",dateLabel(item.day)),el("div",item.expression+" → "+item.answer),el("strong",item.correct===null?"Explanation updated":item.correct?"Correct":"Try again",item.correct===null?"":item.correct?"good":"bad"))
    if(item.hinted) row.append(el("small"," · Guided attempt"))
    if(item.reason) row.append(el("p",item.reason))
    list.append(row)
  }
  $("#prompt").focus({preventScroll:true})
  window.scrollTo(0,0)
}
$("#hint").onclick=()=>run("Finding your lesson…",async()=>{
  const result=await api("hint",{token:state.question.token})
  $("#help strong").textContent=result.hint
  $("#help p").textContent="From the shared lesson · "+result.note
  $("#help").hidden=false
  $("#hint").hidden=true
})
$("#exercise").onsubmit=e=>{
  e.preventDefault()
  const fields=new FormData(e.target)
  const code=fields.get("code")||""
  action("Recording your answer…","attempt",{token:state.question.token,answer:$("#answer").value.trim(),code,reason:fields.get("words")?.trim()||state.reasons?.[code]||"",confirmed:fields.has("confirmed")})
}
$("#update").onclick=()=>run("Refreshing the batch…",refresh)
function renderBatch(){
  show("batch")
  $("#lastSync").textContent=(state.synced?"Last sync "+dateLabel(state.synced):"No sync yet")+" · "+state.pending+" pending"
  const ranks=$("#ranks div")
  const plan=$("#teach div")
  ranks.replaceChildren()
  plan.replaceChildren()
  const labels={KEEP:"Keeping the larger denominator",SCALE:"Changing only the denominator",ADD:"Adding both denominators"}
  const rows=state.rows.filter(row=>row.count>0).sort((a,b)=>b.count-a.count)
  if(!rows.length){
    ranks.append(el("p","No confirmed needs to rank yet."))
    plan.append(el("p","Ask learners to solve 1/2 + 1/4 and explain their method."))
    return
  }
  const leading=rows.filter(r=>r.count===rows[0].count)
  if(leading.length>1) plan.append(el("p","The top needs are tied. Choose one activity."))
  for(const row of rows){
    const item=el("article")
    const bar=el("progress")
    bar.max=state.total
    bar.value=row.count
    bar.setAttribute("aria-label",labels[row.code])
    item.append(el("strong",labels[row.code]),el("div",row.count+" of "+state.total+" learners"),bar)
    ranks.append(item)
    if(leading.includes(row)) plan.append(el("strong",labels[row.code]),el("p",row.activity))
  }
}
run("Opening BhoolMap…",refresh)
