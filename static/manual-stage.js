let manualStage = null;

const manualNormalize = value => value.normalize("NFD").replace(/[\u0300-\u036f]/g, "")
  .toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, "").replace(/\s+/g, " ").trim();

function manualButton(text, action) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "btn btn-outline";
  button.textContent = text;
  button.addEventListener("click", action);
  return button;
}

function manualCamp() {
  return state.data.championships.find(c => c.id === manualStage.campId);
}

function manualStatus() {
  const camp = manualCamp();
  const etapa = Number(document.getElementById("manualStage").value);
  document.getElementById("manualStatus").textContent = camp.subdivisoes.map(({ subdivisao }) =>
    `${subdivisao} ${(camp.resultados[subdivisao] || []).some(r => r.etapa === etapa) ? "✓" : "pendente"}`
  ).join(" · ");
}

function openManualStage() {
  const camp = state.data.championships.find(c => c.id === state.selectedCampId);
  if (!camp || !camp.subdivisoes.length) {
    alert("Configure as subdivisões do campeonato antes de lançar.");
    return;
  }
  manualStage = { campId: camp.id, order: [], history: [], newPilots: [], extra: [] };
  document.getElementById("manualCampName").textContent = camp.nome;
  const stages = document.getElementById("manualStage");
  stages.replaceChildren();
  for (let i = 1; i <= camp.etapas; i++) stages.add(new Option(`Etapa ${i}`, i));
  const next = Array.from({ length: camp.etapas }, (_, i) => i + 1).find(n =>
    camp.subdivisoes.some(s => !(camp.resultados[s.subdivisao] || []).some(r => r.etapa === n)));
  stages.value = next || camp.etapas;
  const subs = document.getElementById("manualSub");
  subs.replaceChildren();
  camp.subdivisoes.forEach(s => subs.add(new Option(s.subdivisao, s.subdivisao)));
  subs.value = camp.subdivisoes.some(s => s.subdivisao === state.selectedSubdiv) ? state.selectedSubdiv : camp.subdivisoes[0].subdivisao;
  document.getElementById("manualSubGroup").classList.toggle("hidden", camp.subdivisoes.length === 1);
  document.getElementById("manualDate").value = camp.datas_das_etapas[Number(stages.value) - 1] || "";
  document.getElementById("manualSearch").value = "";
  document.getElementById("manualError").classList.add("hidden");
  document.getElementById("manualEntry").classList.remove("hidden");
  document.getElementById("manualReviewPanel").classList.add("hidden");
  ["manualStage", "manualSub", "manualDate"].forEach(id => { document.getElementById(id).disabled = false; });
  manualStage.stage = stages.value;
  manualStage.sub = subs.value;
  loadExistingManual();
  renderManual();
  openModal("modalManualStage");
}

function manualExistingResult() {
  return (manualCamp().resultados[manualStage.sub] || []).find(r => r.etapa === Number(manualStage.stage));
}

function loadExistingManual() {
  const existing = manualExistingResult();
  document.getElementById("manualExisting").classList.toggle("hidden", !existing);
  manualStage.loaded = existing ? [...existing.ordem_de_chegada] : [];
  if (!existing) return;
  manualStage.order = [...existing.ordem_de_chegada];
  manualStage.extra = [...existing.ordem_de_chegada];
  if (existing.data) document.getElementById("manualDate").value = existing.data;
}

async function deleteManual() {
  const camp = manualCamp();
  const etapa = Number(manualStage.stage);
  const sub = manualStage.sub;
  const existing = manualExistingResult();
  if (!existing) return;
  if (!confirm(`Apagar o resultado de ${sub} na etapa ${etapa} (${existing.ordem_de_chegada.length} pilotos)? A exclusão fica registrada na auditoria.`)) return;
  const button = document.getElementById("manualDelete");
  button.disabled = true;
  try {
    const response = await fetch("/api/stages/delete-result", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ championship_id: camp.id, etapa, subdivisao: sub, resultado_conferido: existing.ordem_de_chegada })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Não foi possível apagar.");
    state.selectedSubdiv = sub;
    state.isSimulating = false;
    closeModal("modalManualStage");
    await loadInitialData();
    alert(`Resultado de ${sub} na etapa ${etapa} apagado.`);
  } catch (error) {
    const target = document.getElementById("manualError");
    target.textContent = error.message;
    target.classList.remove("hidden");
  } finally {
    button.disabled = false;
  }
}

function changeManualSelection(event) {
  const changed = manualStage.order.length && manualStage.order.join("|") !== (manualStage.loaded || []).join("|");
  if (changed && !confirm("Alterar a etapa ou subdivisão limpará a ordem de chegada. Continuar?")) {
    event.target.value = event.target.id === "manualStage" ? manualStage.stage : manualStage.sub;
    return;
  }
  manualStage.order = [];
  manualStage.history = [];
  manualStage.extra = [];
  manualStage.stage = document.getElementById("manualStage").value;
  manualStage.sub = document.getElementById("manualSub").value;
  if (event.target.id === "manualStage") {
    document.getElementById("manualDate").value = manualCamp().datas_das_etapas[Number(manualStage.stage) - 1] || "";
  }
  loadExistingManual();
  renderManual();
}

function manualChange(next) {
  manualStage.history.push([...manualStage.order]);
  manualStage.order = next;
  renderManual();
}

function renderManual() {
  manualStatus();
  const camp = manualCamp();
  const sub = document.getElementById("manualSub").value;
  const grid = document.getElementById("manualGrid");
  grid.replaceChildren();
  state.data.pilots.filter(p => manualStage.extra.includes(p.nome) || p.provas.some(pr => pr.categoria === camp.categoria && pr.subdivisao === sub))
    .filter(p => !manualStage.order.includes(p.nome))
    .forEach(p => grid.appendChild(manualButton(p.nome, () => manualChange([...manualStage.order, p.nome]))));
  const list = document.getElementById("manualOrder");
  list.replaceChildren();
  manualStage.order.forEach((name, i) => {
    const row = document.createElement("div");
    row.className = "manual-order-row";
    const label = manualButton(`${i + 1}º ${name}`, () => manualChange(manualStage.order.filter((_, n) => n !== i)));
    label.classList.add("manual-name");
    const move = delta => {
      const next = [...manualStage.order];
      [next[i], next[i + delta]] = [next[i + delta], next[i]];
      manualChange(next);
    };
    const up = manualButton("↑", () => move(-1));
    const down = manualButton("↓", () => move(1));
    up.disabled = i === 0;
    down.disabled = i === manualStage.order.length - 1;
    row.append(label, up, down, manualButton("✕", () => manualChange(manualStage.order.filter((_, n) => n !== i))));
    list.appendChild(row);
  });
  document.getElementById("manualUndo").disabled = !manualStage.history.length;
  renderManualSearch();
}

function renderManualSearch() {
  const query = document.getElementById("manualSearch").value.trim();
  const normalized = manualNormalize(query);
  const container = document.getElementById("manualSearchResults");
  container.replaceChildren();
  if (!normalized) return;
  const matches = state.data.pilots.filter(p =>
    [p.nome, ...p.apelidos_no_blog].some(n => manualNormalize(n).includes(normalized)));
  matches.filter(p => !manualStage.order.includes(p.nome)).forEach(p =>
    container.appendChild(manualButton(p.nome, () => {
      if (!manualStage.extra.includes(p.nome)) manualStage.extra.push(p.nome);
      manualChange([...manualStage.order, p.nome]);
      document.getElementById("manualSearch").value = "";
      renderManualSearch();
    })));
  if (!matches.length) container.appendChild(manualButton(`+ Cadastrar "${query}" nesta subdivisão`, () => createManualPilot(query)));
}

function similarity(a, b) {
  const x = manualNormalize(a), y = manualNormalize(b);
  const previous = Array.from({ length: y.length + 1 }, (_, i) => i);
  for (let i = 1; i <= x.length; i++) {
    let diagonal = previous[0];
    previous[0] = i;
    for (let j = 1; j <= y.length; j++) {
      const old = previous[j];
      previous[j] = Math.min(previous[j] + 1, previous[j - 1] + 1, diagonal + (x[i - 1] === y[j - 1] ? 0 : 1));
      diagonal = old;
    }
  }
  return 1 - previous[y.length] / Math.max(x.length, y.length, 1);
}

async function createManualPilot(name) {
  if (manualStage.creating) return;
  const similar = state.data.pilots.map(p => ({ p, score: Math.max(...[p.nome, ...p.apelidos_no_blog].map(n => similarity(name, n))) }))
    .filter(x => x.score >= 0.75).sort((a, b) => b.score - a.score)[0];
  if (similar && confirm(`É o piloto ${similar.p.nome}? OK para usar este cadastro; Cancelar para cadastrar outro.`)) {
    if (!manualStage.extra.includes(similar.p.nome)) manualStage.extra.push(similar.p.nome);
    if (!manualStage.order.includes(similar.p.nome)) manualChange([...manualStage.order, similar.p.nome]);
    return;
  }
  const camp = manualCamp();
  const sub = manualStage.sub;
  manualStage.creating = true;
  document.getElementById("manualReview").disabled = true;
  document.getElementById("manualStage").disabled = true;
  document.getElementById("manualSub").disabled = true;
  try {
    const response = await fetch("/api/pilots/manual", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nome: name, provas: [{ categoria: camp.categoria, subdivisao: sub }] })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Não foi possível cadastrar o piloto.");
    state.data.pilots.push({ id: data.id, nome: name, apelidos_no_blog: [], provas: [{ categoria: camp.categoria, subdivisao: sub }] });
    manualStage.newPilots.push(name);
    manualChange([...manualStage.order, name]);
    document.getElementById("manualSearch").value = "";
    renderManualSearch();
  } catch (error) {
    alert(error.message);
  } finally {
    manualStage.creating = false;
    document.getElementById("manualReview").disabled = false;
    document.getElementById("manualStage").disabled = false;
    document.getElementById("manualSub").disabled = false;
  }
}

function reviewManual() {
  const camp = manualCamp();
  const etapa = Number(document.getElementById("manualStage").value);
  const table = state.data.scoring_tables.find(t => t.nome === camp.tabela_pontuacao);
  if (!manualStage.order.length || !document.getElementById("manualDate").value || !table) {
    alert("Informe a data, pelo menos um piloto e confira a tabela de pontuação do campeonato.");
    return;
  }
  const multiplier = etapa === camp.etapas && camp.ultima_etapa_em_dobro ? 2 : 1;
  document.getElementById("manualReviewTitle").textContent = `Etapa ${etapa} · ${manualStage.sub} · ${manualStage.order.length} pilotos${multiplier === 2 ? " · ×2" : ""}`;
  const list = document.getElementById("manualReviewList");
  list.replaceChildren();
  manualStage.order.forEach((name, i) => {
    const row = document.createElement("p");
    row.textContent = `${i + 1}º ${name}${manualStage.newPilots.includes(name) ? " · NOVO" : ""} — ${(table.pontos_por_posicao[i] || 0) * multiplier} pontos`;
    list.appendChild(row);
  });
  document.getElementById("manualEntry").classList.add("hidden");
  document.getElementById("manualReviewPanel").classList.remove("hidden");
  ["manualStage", "manualSub", "manualDate"].forEach(id => { document.getElementById(id).disabled = true; });
}

async function saveManual() {
  const camp = manualCamp();
  const etapa = Number(manualStage.stage);
  const sub = manualStage.sub;
  const previous = (camp.resultados[sub] || []).find(r => r.etapa === etapa);
  const existing = !!previous;
  if (existing && !confirm(`Já existe resultado em ${sub}, etapa ${etapa}. Substituir?`)) return;
  const button = document.getElementById("manualSave");
  button.disabled = true;
  try {
    const response = await fetch("/api/stages/save-results", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        championship_id: camp.id, etapa, data: document.getElementById("manualDate").value,
        resultados_por_subdivisao: { [sub]: manualStage.order }, origem: "manual",
        lancamento_manual: true, substituir_existentes: existing,
        resultado_conferido: previous ? previous.ordem_de_chegada : null,
        pilotos_novos: manualStage.newPilots
      })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Não foi possível gravar.");
    state.selectedSubdiv = sub;
    state.isSimulating = false;
    closeModal("modalManualStage");
    await loadInitialData();
    alert(`Resultado gravado. ${manualCamp().subdivisoes.map(s => `${s.subdivisao} ${(manualCamp().resultados[s.subdivisao] || []).some(r => r.etapa === etapa) ? "✓" : "pendente"}`).join(" · ")}`);
  } catch (error) {
    const target = document.getElementById("manualError");
    target.textContent = error.message;
    target.classList.remove("hidden");
  } finally {
    button.disabled = false;
  }
}

function renderBlogManualComparison() {
  const target = document.getElementById("wizardManualComparison");
  target.replaceChildren();
  const camp = state.data.championships.find(c => c.id === state.wizardCampId);
  const etapa = Number(document.getElementById("wizardEtapaNum").value);
  camp.subdivisoes.forEach(({ subdivisao: sub }) => {
    const result = (camp.resultados[sub] || []).find(r => r.etapa === etapa && isManualResult(camp, sub, r));
    const selects = [...document.querySelectorAll(`.wizard-pilot-select[data-sub="${sub}"]`)];
    if (!result || !selects.length) return;
    const blog = selects.map(s => s.value === "__NEW__" ? s.dataset.nomeBlog : s.value);
    const section = document.createElement("div");
    section.className = "card-option";
    const title = document.createElement("h4");
    title.textContent = `${sub}: comparar resultado manual e blog`;
    section.appendChild(title);
    for (let i = 0; i < Math.max(blog.length, result.ordem_de_chegada.length); i++) {
      const row = document.createElement("p");
      const manual = result.ordem_de_chegada[i] || "—";
      const imported = blog[i] || "—";
      row.textContent = `${i + 1}º Manual: ${manual} · Blog: ${imported}`;
      if (manualNormalize(manual) !== manualNormalize(imported)) row.className = "manual-difference";
      section.appendChild(row);
    }
    const choice = document.createElement("select");
    choice.id = `blogDecision_${sub}`;
    choice.className = "form-control";
    choice.setAttribute("aria-label", `Decisão para ${sub}`);
    choice.add(new Option("Escolha uma decisão", ""));
    choice.add(new Option("Manter resultado manual", "manter"));
    choice.add(new Option("Substituir pelo blog", "substituir"));
    section.appendChild(choice);
    target.appendChild(section);
  });
}

function isManualResult(camp, sub, result) {
  if ("origem" in result) return result.origem === "manual";
  const audit = camp.auditoria[String(result.etapa)] || {};
  if (audit.origem !== "manual") return false;
  const details = audit.por_subdivisao || {};
  const divisions = Object.keys(camp.resultados).filter(name =>
    camp.resultados[name].some(item => item.etapa === result.etapa));
  return sub in details || (!Object.keys(details).length && divisions.length === 1 && divisions[0] === sub);
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("btnManualStage").addEventListener("click", openManualStage);
  document.getElementById("manualStage").addEventListener("change", changeManualSelection);
  document.getElementById("manualSub").addEventListener("change", changeManualSelection);
  document.getElementById("manualSearch").addEventListener("input", renderManualSearch);
  document.getElementById("manualUndo").addEventListener("click", () => {
    manualStage.order = manualStage.history.pop();
    renderManual();
  });
  document.getElementById("manualReview").addEventListener("click", reviewManual);
  document.getElementById("manualBack").addEventListener("click", () => {
    ["manualStage", "manualSub", "manualDate"].forEach(id => { document.getElementById(id).disabled = false; });
    document.getElementById("manualReviewPanel").classList.add("hidden");
    document.getElementById("manualEntry").classList.remove("hidden");
  });
  document.getElementById("manualSave").addEventListener("click", saveManual);
  document.getElementById("manualDelete").addEventListener("click", deleteManual);
  document.getElementById("wizardSubdivisionsContainer").addEventListener("change", event => {
    if (event.target.classList.contains("wizard-pilot-select")) renderBlogManualComparison();
  });
});
