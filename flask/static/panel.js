"use strict";
function testValues(form) {
  const data = Object.fromEntries(new FormData(form));
  data.auto_vel = form.elements.auto_vel.checked;
  for (const name of ["amplitude","interval","frequency","factor","phase"]) {
    if (name in data) data[name] = Number(data[name]);
  }
  return data;
}
const groupButtons = document.querySelectorAll("[data-start-group]");
for (const button of groupButtons) button.addEventListener("click", async () => {
  const status = button.parentElement.querySelector("[data-group-status]");
  const plans = {}; let url;
  for (const control of groupButtons) control.disabled = true;
  try {
    for (const box of document.querySelectorAll("[data-group]:checked")) {
      const panel = box.closest("article"), form = panel.querySelector('[data-action="ensayo"]');
      if (box.disabled || panel.querySelector("fieldset.controls").disabled) throw Error("Eje sin comunicación.");
      if (!form.reportValidity()) return;
      plans[panel.dataset.axis] = {...testValues(form), mode:"SENO"};
      url = panel.dataset.url;
    }
    if (!url) throw Error("Seleccione al menos un eje.");
    const res = await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({cmd:"ensayo_grupo",value:plans})});
    const data = await res.json();
    status.textContent = data.error || data.message;
  } catch (e) {status.textContent = e.message;}
  finally {for (const control of groupButtons) control.disabled = false;}
});
for (const panel of document.querySelectorAll("article")) {
  const find = selector => panel.querySelector(selector);
  const field = (name, value) => { find('[data-field="'+name+'"]').textContent = value; };
  const controls = find("fieldset.controls");
  const status = find(".status");
  const feedback = find(".feedback");
  const testForm = find('[data-action="ensayo"]');
  const group = find(".group");
  function showTestFields() {
    const sine = testForm.elements.mode.value === "SENO";
    for (const input of testForm.querySelectorAll("[data-modes]")) {
      const visible = input.dataset.modes.split(" ").includes(testForm.elements.mode.value)
        && (input.name !== "factor" || testForm.elements.auto_vel.checked);
      input.disabled = !visible;
      input.closest("label").hidden = !visible;
    }
    if (group) {
      group.hidden = !sine;
      if (!sine) group.querySelector("[data-group]").checked = false;
    }
  }
  testForm.addEventListener("change", showTestFields);
  showTestFields();
  const samples = [];
  let online = false, writing = false;
  const canvas = find("canvas");
  function draw() {
    const w = canvas.clientWidth, h = canvas.clientHeight, ratio = window.devicePixelRatio || 1;
    canvas.width = w * ratio; canvas.height = h * ratio;
    const ctx = canvas.getContext("2d");
    ctx.scale(ratio, ratio);
    const now = performance.now();
    while (samples.length && now - samples[0].t > 60000) samples.shift();
    const values = samples.filter(s => s.x != null).flatMap(s => [s.x, s.xt]);
    if (!values.length) return;
    const lo = Math.min(...values), hi = Math.max(...values);
    const y = v => hi === lo ? h/2 : 12+(h-24)*(hi-v)/(hi-lo);
    ctx.font = "11px monospace"; ctx.fillStyle = "#abbfc7";
    const left = Math.max(32,ctx.measureText(String(lo)).width+8,ctx.measureText(String(hi)).width+8);
    for (const v of new Set([lo, hi])) {
      ctx.fillText(String(v), 2, y(v)+3);
      ctx.strokeStyle = "#344652"; ctx.beginPath(); ctx.moveTo(left,y(v)); ctx.lineTo(w,y(v)); ctx.stroke();
    }
    for (const [key,color] of [["xt","#efb96e"],["x","#66ddcb"]]) {
      ctx.strokeStyle = color; ctx.setLineDash(key === "x" ? [4,2] : []);
      ctx.beginPath(); let gap = true;
      for (const s of samples) {
        if (s.x == null) { gap = true; continue; }
        const x = w - 2 - (w-left-2)*(now-s.t)/60000;
        if (gap) ctx.moveTo(x,y(s[key])); else ctx.lineTo(x,y(s[key]));
        gap = false;
      }
      ctx.stroke();
    }
  }
  new ResizeObserver(draw).observe(canvas);
  function lamps(selector, bits) {
    panel.querySelectorAll(selector).forEach((el,i) => {
      const level = bits == null ? "—" : String((bits >> i) & 1);
      el.dataset.level = level; el.querySelector("b").textContent = level;
    });
  }
  function render(s) {
    for (const key of ["x","xt","u","target"]) field(key,s?.[key] ?? "—");
    lamps("[data-input]",s?.inputs); lamps("[data-output]",s?.outputs);
    field("mode", s ? `Lazo ${s.hab&1?"cerrado":"abierto"} · Integral ${s.hab&2?"activa":"inactiva"} · Seguimiento ${s.tracking?"activo":"inactivo"}` : "Estado desconocido");
    field("limits", s ? "Límites · "+([[1,"negativo activo"],[2,"positivo activo"],[4,"paro negativo"],[8,"paro positivo"]].filter(([mask])=>s.limits&mask).map(([,name])=>name).join(", ") || "libres") : "Límites · —");
    field("home", s ? `${["Inactiva","Esperando flanco","Inicio capturado"][s.bi]} · ${s.home===4?"Índice Z":"ENT"+(s.home || 1)}${s.bi===2?" · POSINI "+s.posini:""} · Z ${s.z&1?"nivel "+((s.z>>1)&1):"deshabilitado"}${s.z&4?" · captura "+s.zpos:""}` : "Inicio · —");
    field("bounds",s ? (s.has_bounds ? "Destinos permitidos en ESP32 · " : "Destinos permitidos solo en el maestro · ")+s.bounds.join(" a ")+" cuentas" : "Recorrido desconocido");
    field("pattern",s ? "Modo · "+s.pattern : "Modo desconocido");
    field("param_status", s ? (s.has_parameters ? "" : "Este firmware no admite lectura de parámetros.") : "Sin lectura del ESP32.");
    panel.querySelectorAll("[data-active]").forEach(el => {
      const value = s?.active?.[el.dataset.active];
      let display = value;
      // Mostrar el decimal más corto que reproduce la misma lectura float32.
      if (Number.isFinite(value) && !Number.isInteger(value)) {
        for (let digits = 1; digits <= 9; digits++) {
          const candidate = Number(value.toPrecision(digits));
          if (Math.fround(candidate) === value) { display = candidate; break; }
        }
      }
      el.textContent = display ?? "—";
      el.title = value == null ? "" : String(value);
    });
    panel.querySelectorAll("[data-sent]").forEach(el=>el.textContent=(el.dataset.sent === "VEL" ? s?.last_vel : s?.sent?.[el.dataset.sent]) ?? "—");
    for (const name of ["MINPOS","MAXPOS"]) find('[data-action="'+name+'"] button').disabled = !s;
    find("[data-export]").disabled = !s?.has_bounds || !s?.has_parameters;
    const speed = find('[data-action="seguir_con_velocidad"] input');
    if (s?.sent?.VELSEG != null) speed.placeholder = "Enviado: " + s.sent.VELSEG;
    if (s?.startup_error) status.textContent += " · " + s.startup_error;
    field("velocity", "VEL base enviada · "+(s?.sent?.VEL ?? "—")+" | Última VEL escrita · "+(s?.last_vel ?? "—")+" cuentas/muestra");
    field("home_phase", [s?.home_phase,s?.notice].filter(Boolean).join(" · "));
    find("[data-csv]").hidden = !s?.capture;
    const mode = find("[data-home-mode]");
    mode.disabled = !s || !!s.home_phase;
    mode.options[2].disabled = !s?.protected_home;
    if (s && !s.protected_home && mode.value === "protected") mode.value = "auto";
    for (const start of panel.querySelectorAll('[data-action^="inicio"] button')) start.disabled = !s || !!s.home_phase;
    const source = find('[data-action="inicio"] select');
    for (const n of [2,3]) source.options[n].disabled = !s?.protected_home;
    source.options[4].disabled = !(s?.z & 1);
    if (source.selectedOptions[0].disabled) source.value = "0";
    samples.push({t:performance.now(),x:s?.x,xt:s?.xt}); draw();
  }
  async function poll() {
    try {
      const res = await fetch(panel.dataset.url,{cache:"no-store"});
      const s = await res.json(); if (!res.ok) throw Error(s.error);
      online = true; status.textContent = "En línea · "+new Date().toLocaleTimeString();
      render(s);
    } catch (e) {
      online = false; status.textContent = "Sin comunicación · "+e.message; render(null);
    }
    status.classList.toggle("online", online);
    controls.disabled = !online || writing;
  }
  async function tick() {
    await poll();
    setTimeout(tick, Number(document.body.dataset.poll));
  }
  function post(cmd,value) {
    return fetch(panel.dataset.url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({cmd,value})});
  }
  async function send(cmd,value) {
    if (writing || !online) return;
    if (cmd==="restablecer" && !confirm("¿Abrir el lazo y poner a cero el encoder de "+find("h2").textContent+"?")) return;
    writing = true; controls.disabled = true; feedback.textContent = "Enviando…";
    try {
      const res = await post(cmd,value);
      const data = await res.json(); if (!res.ok) throw Error(data.error);
      feedback.textContent = cmd+" · "+data.message;
    } catch(e) { feedback.textContent = "Error · "+e.message; }
    finally { writing = false; controls.disabled = !online; }
  }
  find("[data-export]").addEventListener("click", async () => {
    const status = find("[data-export-status]");
    try {
      const fields = find('[data-action="inicio_auto"]').elements;
      const read = name => {
        if (fields[name].validity.badInput) throw Error("Revise el campo de búsqueda: " + name);
        return fields[name].value === "" ? null : fields[name].valueAsNumber;
      };
      const search = {
        modo: find("[data-home-mode]").value,
        fuente_seleccionada: Number(find('[data-action="inicio"] select').value),
        paso_cuentas: read("step"), recorrido_maximo_cuentas: read("travel"),
        offset_cuentas: read("offset"), tolerancia_cuentas: read("tolerance"),
        tiempo_maximo_s: read("timeout")
      };
      const response = await fetch(panel.dataset.url, {cache:"no-store"});
      const state = await response.json();
      if (!response.ok || state.active?.MINPOS == null || state.active?.MAXPOS == null)
        throw Error(state.error || "No se obtuvo la lectura completa del ESP32.");
      const date = new Date().toISOString();
      const axis = panel.dataset.axis;
      const record = {eje:axis, direccion_modbus:Number(panel.dataset.address), fecha_utc:date,
                      origen:state.simulated ? "simulacion" : "ESP32", entonacion:state.active,
                      busqueda_inicio:{formulario:search, ultima_automatica_iniciada:state.last_search ?? null}};
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([JSON.stringify(record,null,2)+"\n"], {type:"application/json"}));
      link.download = "ServoESP32-"+axis+"-"+date.replace(/:/g,"-")+".json";
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      status.textContent = "JSON generado para el eje " + axis + ".";
    } catch (error) { status.textContent = error.message; }
  });
  panel.addEventListener("click",e=>{
    const flip = e.target.closest("[data-flip-sign]");
    if (flip) {
      const input = flip.form.elements.namedItem("value");
      if (Number.isFinite(input.valueAsNumber)) input.valueAsNumber = -input.valueAsNumber;
      input.focus();
      return;
    }
    const btn=e.target.closest("[data-cmd]");
    if(btn) send(btn.dataset.cmd,btn.dataset.value ? Number(btn.dataset.value) : null);
  });
  panel.addEventListener("submit",e=>{
    e.preventDefault(); const f=e.target;
    const action=f.dataset.action;
    if (action === "ensayo") send(e.submitter?.value || action,testValues(f));
    else if (action === "inicio") send(action,{source:Number(f.elements.value.value),mode:find("[data-home-mode]").value});
    else if (action === "relativo") send(f.elements.base.value,Number(f.elements.value.value));
    else if (action === "inicio_auto" || action === "limites") {
      const data=Object.fromEntries(new FormData(f));
      if (action === "inicio_auto") {
        if (!Number(data.travel) || Math.sign(Number(data.step)) !== Math.sign(Number(data.travel))) {
          feedback.textContent = "Paso y recorrido deben ser distintos de cero y llevar el mismo signo.";
          f.elements.travel.focus();
          return;
        }
        if (e.submitter?.value === "inicio_offset" && data.offset === "") {
          feedback.textContent = "Indique el offset desde la marca en cuentas.";
          f.elements.offset.focus();
          return;
        }
      }
      for (const key of Object.keys(data)) if(key !== "mode") data[key]=Number(data[key]);
      if (action === "inicio_auto") {
        data.source = Number(find('[data-action="inicio"] select').value);
        data.mode = find("[data-home-mode]").value;
      }
      send(action === "inicio_auto" ? (e.submitter?.value || "inicio_marca") : action,data);
    } else send(action,Number(f.elements.value.value));
  });
  tick();
}
