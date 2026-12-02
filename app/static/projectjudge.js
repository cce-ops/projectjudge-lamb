/* ProjectJudge — flujo de 3 pasos */
(function(){
  var $ = function(id){return document.getElementById(id);};
  var BASE = "/demo";  // en producción: "/tools"
  var R = {rubrica:null, documento:null, refs:[], report:null};
  var cancelado = false;

  function mostrar(paso){
    ["rubrica","documentos","resultados"].forEach(function(p){
      $("panel-"+p).classList.toggle("hidden", p!==paso);
      $("tab-"+p).classList.toggle("active", p===paso);
    });
  }
  function guardarConfig(){
    var k=$("api-key").value.trim();
    $("aviso-key").style.display = k ? "none" : "block";
    $("btn-interpretar").disabled = !k || !$("rubrica-texto").value.trim();
    $("estado-clave").textContent = k ? "" : "Introduce tu clave y pulsa Probar clave.";
  }
  function probarClave(){
    var k=$("api-key").value.trim();
    if(!k){ $("estado-clave").textContent="Introduce tu API key."; return; }
    $("btn-probar").disabled=true;
    $("estado-clave").textContent="Probando…";
    postJSON("/probar-clave",{api_key:k,modelo:$("modelo").value})
      .then(function(d){
        $("estado-clave").textContent = d.ok ? "✓ Clave válida" : "✗ "+(d.error||"Clave no válida");
        $("estado-clave").style.color = d.ok ? "#166534" : "#991b1b";
      })
      .catch(function(e){ $("estado-clave").textContent="✗ "+e.message; $("estado-clave").style.color="#991b1b"; })
      .finally(function(){ $("btn-probar").disabled=false; });
  }
  function error(msg){
    $("error-texto").textContent = msg;
    $("panel-error").classList.remove("hidden");
  }
  function postJSON(path, body){
    return fetch(BASE+path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body||{})})
      .then(function(r){return r.json().then(function(d){if(!r.ok) throw new Error(d.error||("HTTP "+r.status)); return d;});});
  }

  // ---------- Paso 1 ----------
  function subirRubrica(input){
    var f=input.files[0]; if(!f) return;
    var fd=new FormData(); fd.append("file",f);
    fetch(BASE+"/rubrica/archivo",{method:"POST",body:fd})
      .then(function(r){return r.json();})
      .then(function(d){
        if(!d.ok) throw new Error(d.error);
        $("rubrica-texto").value=d.text;
        $("estado-rubrica").textContent=f.name+" lista ("+d.text.length+" caracteres). Revísala en el paso 1.";
        guardarConfig();
      }).catch(function(e){error(e.message);});
  }
  function interpretar(){
    var texto=$("rubrica-texto").value.trim();
    if(!texto) return;
    $("btn-interpretar").disabled=true;
    $("btn-interpretar").textContent="Interpretando…";
    postJSON("/rubrica/interpretar",{text:texto,api_key:$("api-key").value.trim(),modelo:$("modelo").value})
      .then(function(d){
        R.rubrica=d.rubrica;
        $("btn-confirmar").disabled=false;
        $("criterios").innerHTML='<div class="chart-title">Criterios interpretados</div><div class="grid">'+
          (d.rubrica.criteria||[]).map(function(c){
            var w = c.group ? " ("+c.group+(c.weight?" · "+c.weight+"%":"")+")" : "";
            return '<div class="card" style="padding:10px"><strong>'+esc(c.name)+'</strong> ('+c.maxScore+' puntos)'+w+
              '<p class="small">'+esc(c.description||"")+'</p></div>';
          }).join("")+'</div>';
        $("msg-rubrica").textContent="Rúbrica interpretada. Revísala y confirma.";
      })
      .catch(function(e){error(e.message);})
      .finally(function(){
        $("btn-interpretar").textContent="Interpretar rúbrica";
        guardarConfig();
      });
  }
  function confirmar(){
    if(!R.rubrica) return;
    postJSON("/rubrica/confirmar",{rubrica:R.rubrica}).then(function(){
      $("estado-rubrica").textContent="rúbrica confirmada";
      mostrar("documentos");
    }).catch(function(e){error(e.message);});
  }

  // ---------- Paso 2 ----------
  function subirInforme(input){
    var f=input.files[0]; if(!f) return;
    var fd=new FormData(); fd.append("file",f);
    fetch(BASE+"/documento/subir",{method:"POST",body:fd})
      .then(function(r){return r.json();})
      .then(function(d){
        if(!d.ok) throw new Error(d.error);
        R.documento=d.resumen;
        $("resumen-doc").classList.remove("hidden");
        $("resumen-doc-texto").textContent=d.resumen.secciones+" secciones, "+d.resumen.figuras+" figuras, "+d.resumen.palabras+" palabras.";
        $("summary-titulos").textContent="Ver apartados detectados ("+d.resumen.titulos.length+")";
        $("lista-titulos").innerHTML=d.resumen.titulos.map(function(t){
          return '<div style="padding:4px 0;border-bottom:1px solid #f3f4f6">'+
            (t.title?esc(t.title):"(sin título)")+(t.text.trim()?"":" (sin contenido)")+'</div>';
        }).join("");
        $("estimacion").textContent="Estimación: "+d.estimacion.calls+" llamadas a la IA y unos "+d.estimacion.tokens+" tokens.";
      }).catch(function(e){error(e.message);});
  }
  function anadirRef(input){
    var f=input.files[0]; if(!f) return;
    var fd=new FormData(); fd.append("file",f);
    fetch(BASE+"/referencia/anadir",{method:"POST",body:fd})
      .then(function(r){return r.json();})
      .then(function(d){
        if(!d.ok) throw new Error(d.error);
        R.refs.push(f.name); renderRefs();
      }).catch(function(e){error(e.message);});
  }
  function quitarRef(nombre){
    postJSON("/referencia/quitar",{fileName:nombre}).then(function(d){
      R.refs=R.refs.filter(function(x){return x!==nombre;}); renderRefs();
    });
  }
  function renderRefs(){
    $("num-refs").textContent=R.refs.length;
    $("lista-refs").innerHTML=R.refs.map(function(n){
      return '<div style="display:flex;gap:8px;align-items:center;padding:4px 0"><span class="small">'+esc(n)+'</span><button class="btn btn-sm" onclick="quitarRef('+JSON.stringify(n)+')">Quitar</button></div>';
    }).join("");
  }

  function evaluar(){
    cancelado=false;
    if(!$("api-key").value.trim()){ error("Introduce tu API key de Gemini en la barra lateral."); return; }
    $("panel-progreso").classList.remove("hidden");
    $("progreso-texto").textContent="Preparando la evaluación…";
    postJSON("/evaluar",{api_key:$("api-key").value.trim(),modelo:$("modelo").value})
      .then(function(d){
        if(!d.ok) throw new Error(d.error);
        R.report=d.report;
        $("panel-progreso").classList.add("hidden");
        mostrarResultados();
      }).catch(function(e){
        $("panel-progreso").classList.add("hidden");
        error(e.message);
      });
  }
  function cancelar(){ cancelado=true; $("progreso-texto").textContent="Cancelando…"; }

  // ---------- Resultados ----------
  function mostrarResultados(){
    var r=R.report, s=r.synthesis;
    mostrar("resultados");
    $("nombre-informe").textContent=r.document.fileName+" · Evaluado con "+r.model;
    $("btn-docx").href=BASE+"/exportar/docx";
    var color = s.overallAssessment==="Correcto"?"#166534":(s.overallAssessment==="Mejorable"?"#92400e":"#991b1b");
    $("valoracion-global").textContent=s.overallAssessment;
    $("valoracion-global").style.color=color;
    $("resumen-global").textContent=s.summary;

    var pendientes=r.sections.filter(function(x){return !x.evaluated;});
    var evaluadas=r.sections.filter(function(x){return x.evaluated;});
    var titles=evaluadas.map(function(x){return x.title||x.sectionId;});
    $("ficha").innerHTML=
      "<div><strong>Archivo:</strong> "+esc(r.document.fileName)+"</div>"+
      "<div><strong>Rúbrica:</strong> "+esc(r.rubric.source||"Manual")+"</div>"+
      "<div><strong>Modelo y fecha:</strong> "+esc(r.model)+" · "+esc(r.createdAt)+"</div>"+
      "<div><strong>Contenido:</strong> "+r.document.stats.words+" palabras, "+r.document.stats.figuresUsed+" figuras en "+evaluadas.length+" apartados evaluados"+
        (r.document.stats.pages?" ("+r.document.stats.pages+" páginas)":"")+"</div>"+
      (s.about?'<div style="margin-top:8px"><strong>De qué trata:</strong> '+esc(s.about)+'</div>':"")+
      '<details class="ayuda" style="margin-top:8px"><summary>Estructura detectada</summary><div>'+titles.map(esc).join(" · ")+
        (pendientes.length?"… y "+pendientes.length+" apartado"+(pendientes.length>1?"s":"")+" más sin evaluar.":"")+'</div></details>';

    $("apartados").innerHTML=evaluadas.map(function(x){
      return '<div class="card" style="padding:10px;margin-bottom:8px"><strong>'+esc(x.title||x.sectionId)+'</strong>'+
        '<p class="small"><strong>Puntos fuertes: </strong>'+esc((x.strengths||[]).join("; "))+'</p>'+
        '<p class="small"><strong>Mejoras: </strong>'+esc((x.improvements||[]).join("; "))+'</p></div>';
    }).join("")+(pendientes.length?'<details class="ayuda"><summary>Apartados no evaluados ('+pendientes.length+')</summary>'+
      pendientes.map(function(x){return '<div class="small">'+esc(x.title||x.sectionId)+': '+esc(x.error||"sin motivo indicado")+'</div>';}).join("")+'</details>':"");

    var ausentes=r.map.slots.filter(function(x){return !x.present;});
    $("card-ausentes").style.display=ausentes.length?"block":"none";
    $("ausentes").innerHTML=ausentes.map(function(x){
      return '<div style="padding:2px 0">'+esc(x.slot.label)+': no se ha detectado en el documento.</div>';
    }).join("");

    $("card-checks").style.display=(r.checks||[]).length?"block":"none";
    $("checks").innerHTML=(r.checks||[]).map(function(c){
      return '<div style="padding:2px 0">'+(c.passed?"✓":"⚠")+' '+esc(c.message)+'</div>';
    }).join("")+'<p class="small">Comprobaciones mecánicas sobre el documento, sin intervención de la IA.</p>';

    $("card-next").style.display=(s.nextSteps||[]).length?"block":"none";
    $("next-steps").innerHTML=(s.nextSteps||[]).map(function(x){return '<li>'+esc(x)+'</li>';}).join("");
    $("coherencia").innerHTML=(s.coherenceNotes||[]).map(function(x){return '<div>• '+esc(x)+'</div>';}).join("")+
      '<p style="margin-top:6px">'+esc(s.referenceComparison||"")+'</p>';
  }
  function resetear(){
    postJSON("/reset",{}).then(function(){location.reload();});
  }
  function esc(s){return String(s==null?"":s).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}

  // Exponer
  window.mostrar=mostrar; window.guardarConfig=guardarConfig; window.probarClave=probarClave; window.subirRubrica=subirRubrica;
  window.interpretar=interpretar; window.confirmar=confirmar; window.subirInforme=subirInforme;
  window.anadirRef=anadirRef; window.quitarRef=quitarRef; window.evaluar=evaluar;
  window.cancelar=cancelar; window.resetear=resetear;

  document.addEventListener("DOMContentLoaded",function(){guardarConfig();});
})();
