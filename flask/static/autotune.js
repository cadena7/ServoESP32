"use strict";
for (const box of document.querySelectorAll(".tune")) {
  const q = selector => box.querySelector(selector), form = q("form"), f = form.elements;
  const op = action => q('[data-op="'+action+'"]');
  const num = x => Number(x.toPrecision(5)).toString();
  const weights = {precision:[25,20,15,20,10,5,5],equilibrado:[25,15,25,10,10,10,5],
    rapido:[20,10,45,10,5,5,5],conservador:[15,30,10,10,20,5,10]};
  const fixedStop = document.createElement("button");
  fixedStop.type = "button";
  fixedStop.className = "tune-stop";
  fixedStop.hidden = true;
  fixedStop.textContent = "PARO · "+box.closest("article").dataset.axis+" · cancelar y poner a cero";
  fixedStop.onclick = () => {box.open=true; op("stop").click();};
  document.body.append(fixedStop);
  let owner = "", running = false, timer, pending = false;
  form.onsubmit = event => {event.preventDefault(); event.stopPropagation();};
  f.profile.onchange = () => f.weights.value = weights[f.profile.value].join(",");
  const bank = JSON.parse(box.dataset.bank);
  const fields = {vel:"VEL",acel:"ACEL",il:"IL",zona:"ZONA",pwm:"UMAX",error:"ERRORPARAR"};
  function caps() {
    const pwm = f.pwm.valueAsNumber;
    q("[data-caps]").textContent = Number.isFinite(pwm) && pwm>0 && pwm<=65535 ?
      "UMIN = −"+pwm+" · Máximo "+(100*pwm/65535).toFixed(1)+" % del PWM" : "UMAX · 1 a 65535";
  }
  function defaults(real) {
    for (const [key,param] of Object.entries(fields))
      f[key].value = real ? (bank[param] ?? "") : f[key].defaultValue;
    caps();
  }
  q("[data-defaults]").onclick = () => defaults(true);
  f.pwm.oninput = caps;
  caps();
  f.mode.onchange = () => {
    const real = f.mode.value==="real";
    q(".physical").hidden = op("read").hidden = !real;
    q(".actual").textContent = "";
    f.loads.checked=false;
    f.loads.parentElement.hidden=real;
    for (const input of q(".physical").querySelectorAll("input")) input.checked = false;
    for (const key of ["inertia","backlash","friction"]) f[key].parentElement.hidden = real;
    q("[data-defaults]").hidden = !real;
    defaults(real);
    for (const key of ["center","low","high","amp","tol"])
      f[key].value = real ? "" : f[key].defaultValue;
    q(".hint").textContent = real ?
      "Movimiento real. Cada tramo retira el par. Usa el paro físico ante cualquier riesgo. El PID validado queda en RAM. Mantén esta sección visible." :
      "Simulación local. Este ensayo no escribe en el ESP32.";
    op("start").textContent = real ? "Iniciar en banco" : "Iniciar simulación";
  };
  function payload(action) {
    const data = {action};
    for (const input of f) if (input.name)
      data[input.name] = input.type==="checkbox" ? input.checked :
        input.type==="number" ? input.valueAsNumber : input.value;
    data.weights = f.weights.value.split(",").map(Number);
    return data;
  }
  async function api(body) {
    const headers = {};
    if (owner && (body || (box.open && !document.hidden))) headers["X-Supervisor"] = owner;
    if (body) headers["Content-Type"]="application/json";
    const response = await fetch(box.dataset.tune,{method:body?"POST":"GET",headers,
      cache:"no-store",body:body?JSON.stringify(body):undefined});
    const r = await response.json();
    if (!response.ok) throw new Error(r.error || "Solicitud rechazada");
    return r;
  }
  function plot(title,series,unit) {
    const all = series.flat(), y = all.map(pt=>pt[1]);
    if (!all.length) return;
    const lo=Math.min(...y), hi=Math.max(...y), end=Math.max(1,...all.map(pt=>pt[0]));
    const label=document.createElement("small");
    label.textContent=title+" · "+num(lo)+" … "+num(hi)+" "+unit+" · 0–"+end+(unit==="J"?" pruebas":" ms");
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
    svg.setAttribute("viewBox","0 0 400 88");
    series.forEach((points,i)=>{
      const line=document.createElementNS(svg.namespaceURI,"polyline");
      line.setAttribute("points",points.map(([t,v])=>[5+390*t/end,81-73*(v-lo)/(hi-lo||1)].join(",")).join(" "));
      line.setAttribute("fill","none"); line.setAttribute("stroke",["#6ee2cd","#ffbe68","#9ba6ff"][i]);
      line.setAttribute("stroke-width","1.8"); svg.append(line);
    });
    q(".plots").append(label,svg);
  }
  function show(r) {
    if (!r.config) return;
    running = r.running;
    fixedStop.hidden = !running || r.config.mode!=="real";
    q(".results").hidden = false;
    q("fieldset").disabled = running;
    for (const key of ["pause","resume","stop"]) op(key).disabled = !running;
    const second = !!r.config.cgain;
    q(".phase").textContent = (second?"CGAIN · ":"PID puro · ")+(r.config.mode==="sim"?"Simulación":"Banco físico")+" · "+r.phase;
    q("progress").max=r.config.budget; q("progress").value=r.iteration;
    q(".stats").textContent = [r.iteration+" / "+r.config.budget+" propuestas",r.elapsed+" s",
      running && r.eta ? "≈ "+r.eta+" s restantes":"",running ? "Destino "+(r.goal??"—"):"",
      r.discarded+" descartadas",r.best?"Mejor ensayo "+r.best.label:""].filter(Boolean).join(" · ");
    q(".reason").textContent=r.reason;
    q(".current").textContent=running && r.current ?
      ["KP","KI","KD","IL","ZONA","VEL","ACEL","RANGO","MAGNITUD","UMAX","ERRORPARAR"].map(k=>k+" "+num(r.current[k])).join(" · ") :
      "Topes del ensayo · PWM "+r.config.pwm+" · Error "+r.config.error+" ct";
    if (r.characterization && !running) {
      const rows=r.characterization.rows;
      q(".current").textContent+=" · Retardo inicial + / − en ms: "+[rows[0],rows[2]].map(x=>num(1000*x.delay)).join(" / ");
    }
    q(".downloads").hidden=running;
    const real=r.config.mode==="real" && owner && r.approved && !running;
    op("apply").hidden=!real||r.applied; op("save").hidden=!real||!r.applied||r.saved;
    op("restore").hidden=!real||!r.applied;
    op("cgain").hidden=running||!owner||second||!r.approved||(r.config.mode==="real"&&!r.applied);
    op("pure").hidden=running||!owner||!second||r.cancelled;
    op("restore").hidden=op("restore").hidden||second;
    q(".pid-file").hidden=running||!r.approved;
    q(".ram").textContent=running ? "" : r.config.mode==="sim" ? "Simulación · sin escritura en RAM" :
      r.applied ? "Escritura verificada en RAM · lazo abierto. Guardar al arranque es opcional." :
      r.phase==="Interrumpido" ? "Verifica el estado del eje antes de continuar." :
      second ? "Se conserva el PID puro. Vuelve a la primera etapa para descargarlo." :
      "Se conservan los parámetros originales.";
    if (r.cancelled) {
      q(".note").textContent = r.phase;
      q(".ram").textContent = r.restored ? "Ajustes anteriores al autotuning recuperados en RAM." : "";
    }
    q(".plots").replaceChildren();
    const tr=r.traces, a=tr.winner||tr.latest||[], b=tr.winner?tr.reference:[];
    plot("X · XT · original", [a.map(v=>[v[0],v[1]]),a.map(v=>[v[0],v[2]]),(b||[]).map(v=>[v[0],v[1]])],"ct");
    plot("Error XT − X",[a.map(v=>[v[0],v[2]-v[1]])],"ct");
    plot("Mando",[a.map(v=>[v[0],v[3]])],"PWM");
    plot("Costo",[r.scores.map((v,i)=>[i,v])],"J");
    const table=q("table"); table.replaceChildren();
    const row=(...values)=>{const line=table.insertRow(); for (const v of values)
      line.insertCell().textContent=typeof v==="number"?num(v):v;};
    if (r.best) {
      row("Parámetro",second?"PID puro":"Inicial",r.applied?"RAM verificada":r.approved?"Validado":"Candidato");
      for (const k of ["KP","KI","KD","IL","ZONA","VEL","ACEL","RANGO","MAGNITUD","UMAX","ERRORPARAR"]) row(k,String(r.original[k]),String((r.applied?r.confirmed:r.best.params)[k]));
      row("Costo J",r.scores[0],r.best.score);
      row("Mejora %",0,100*(1-r.best.score/r.scores[0]));
      const v=r.validation.at(-1);
      if (v) {
        const avg=(a,k)=>a.rows.reduce((sum,x)=>sum+x[k],0)/a.rows.length;
        for (const [k,label] of Object.entries({settling:"Establecimiento · s",overshoot:"Exceso · ct",final:"Error final · ct",rmse:"RMSE · ct",vibration:"Vibración · ct",pwm:"PWM medio",delay:"Retardo · s"}))
          row(label,avg(v.original,k),avg(v.proposal,k));
      }
    }
    q(".checks").textContent=r.validation.map(v=>"Validación "+Math.round(v.scale*100)+" % · carga ×"+v.load+" · J "+num(v.original.score)+" → "+num(v.proposal.score)).join(" / ")+(r.saved?" · Guardado":"");
  }
  async function poll() {
    clearTimeout(timer);
    if ((!box.open && !running) || pending) return;
    pending=true;
    try {show(await api());} catch(e) {q(".note").textContent=e.message;}
    finally {pending=false; if (box.open || running) timer=setTimeout(poll,running?450:2200);}
  }
  box.ontoggle=poll;
  box.addEventListener("click",async event=>{
    const btn=event.target.closest("[data-op]");
    if (!btn) return;
    const action=btn.dataset.op;
    if (["check","start"].includes(action) && !form.reportValidity()) return;
    if (action==="start" && f.mode.value==="real" && !confirm("¿Iniciar movimientos reales en "+box.querySelector("summary").textContent+"? Cada parada retira el par. Al validar, se escribe el PID puro en RAM con CGAIN 0, 0.")) return;
    if (action==="cgain" && !confirm("¿Optimizar RANGO y MAGNITUD con el PID validado? Se repetirá el ensayo con el entorno y los límites de la primera etapa. En banco habrá movimientos reales y se aplicará en RAM solo si mejora.")) return;
    if (action==="pure" && !confirm("¿Volver al PID puro? Se descartará la sesión CGAIN. Exporta antes si deseas conservar sus datos.")) return;
    if (["apply","restore","save"].includes(action) && !confirm(btn.textContent+" · incluye los topes de PWM y error del ensayo. ¿Continuar?")) return;
    if (action==="stop") q(".note").textContent="Solicitando paro…";
    btn.disabled=true;
    try {
      const r=await api(["check","start"].includes(action)?payload(action):{action,confirm:action==="cgain"});
      if (r.owner) {
        owner=r.owner;
        running=true;
        op("stop").disabled=false;
        fixedStop.hidden=f.mode.value!=="real";
        for (const input of q(".physical").querySelectorAll("input")) input.checked = false;
      }
      if (r.params) {
        f.center.value=r.center;
        for (const [key,param] of Object.entries(fields))
          if (f[key].value==="") f[key].value=r.params[param];
        caps();
        q(".actual").textContent=Object.entries(r.params).map(([k,v])=>k+" "+num(v)).join(" · ");
      }
      q(".note").textContent=r.message||"";
      await poll();
    } catch(e) {q(".note").textContent=e.message;}
    finally {btn.disabled=action==="stop" && !running;}
  });
}
