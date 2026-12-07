"use strict";

const form = document.querySelector("#planner-form");
const fields = document.querySelector("#trip-fields");
const cityInput = document.querySelector("#trip-city");
const budgetInput = document.querySelector("#trip-budget");
const promptInput = document.querySelector("#trip-prompt");
const exampleButton = document.querySelector("#fill-example");
const createLabel = document.querySelector("#create-label");
const createError = document.querySelector("#create-error");
const approvalError = document.querySelector("#approval-error");
const statusBadge = document.querySelector("#plan-status");
const resultPanel = document.querySelector("#result-panel");
const resultTitle = document.querySelector("#result-title");
const emptyState = document.querySelector("#empty-state");
const emptyTitle = document.querySelector("#empty-title");
const emptyNote = document.querySelector("#empty-note");
const planOutput = document.querySelector("#plan-output");
const planContent = document.querySelector("#plan-content");
const decisionNote = document.querySelector("#decision-note");
const resultActions = document.querySelector("#result-actions");
const approveButton = document.querySelector("#approve-plan");
const approveLabel = document.querySelector("#approve-label");
const moneyFormat = new Intl.NumberFormat("ko-KR");

const statusLabels = {
  DRAFT: "초안",
  WAITING_APPROVAL: "승인 대기",
  CONFIRMED: "일정 확정",
  ROLLED_BACK: "복원된 일정",
};

let activePlan = null;
let busy = false;

function showError(element, message = "") {
  element.textContent = message;
  element.hidden = !message;
}

function setBusy(value) {
  busy = value;
  fields.disabled = value;
  exampleButton.disabled = value;
  approveButton.disabled = value;
  resultPanel.setAttribute("aria-busy", String(value));
}

function showStatus(plan) {
  statusBadge.hidden = false;
  statusBadge.dataset.status = plan.status;
  statusBadge.textContent = statusLabels[plan.status] || plan.status;
  resultActions.hidden = plan.status !== "WAITING_APPROVAL" || !plan.is_interrupted;
}

function focusResult() {
  resultTitle.focus({preventScroll: true});
  if (window.matchMedia("(max-width: 635px)").matches) {
    resultPanel.scrollIntoView({block: "start"});
  }
}

function textElement(tag, text) {
  const element = document.createElement(tag);
  element.textContent = text.replace(/\*\*([^*]+)\*\*/g, "$1");
  return element;
}

function renderTable(lines) {
  const wrapper = document.createElement("div");
  wrapper.className = "table-scroll";
  const table = document.createElement("table");
  const header = table.createTHead().insertRow();
  const body = table.createTBody();
  const splitCells = (line) => line.replace(/^\|\s*|\s*\|$/g, "").split("|");

  for (const cell of splitCells(lines[0])) {
    const heading = textElement("th", cell.trim());
    heading.scope = "col";
    header.append(heading);
  }
  for (const line of lines.slice(2)) {
    const row = body.insertRow();
    for (const cell of splitCells(line)) row.append(textElement("td", cell.trim()));
  }
  wrapper.append(table);
  return wrapper;
}

function renderItinerary(source) {
  const fragment = document.createDocumentFragment();
  for (const block of source.trim().split(/\n\s*\n/)) {
    const lines = block.split(/\r?\n/).map((line) => line.trim());
    if (lines[0].includes("|") && /^\|?\s*:?-{3,}[-|:\s]*$/.test(lines[1] || "")) {
      fragment.append(renderTable(lines));
      continue;
    }
    let list = null;
    for (const line of lines) {
      const heading = line.match(/^#{1,6}\s+(.+)$/);
      const bullet = line.match(/^[-*+]\s+(.+)$/);
      if (bullet) {
        if (!list) {
          list = document.createElement("ul");
          fragment.append(list);
        }
        list.append(textElement("li", bullet[1]));
        continue;
      }
      list = null;
      if (heading) fragment.append(textElement("h3", heading[1]));
      else if (line) fragment.append(textElement("p", line));
    }
  }
  planContent.replaceChildren(fragment);
}

async function postJson(url, payload) {
  let response;
  try {
    response = await fetch(url, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload),
    });
  } catch {
    throw new Error("서버에 연결할 수 없어요. 연결 상태를 확인한 뒤 다시 시도해 주세요.");
  }
  const result = await response.json().catch(() => null);
  if (!response.ok || !result?.success || typeof result.data?.current_plan !== "string") {
    throw new Error(result?.message || "요청 처리 중 오류가 발생했어요. 다시 시도해 주세요.");
  }
  return result.data;
}

exampleButton.addEventListener("click", () => {
  cityInput.value = "강릉";
  budgetInput.value = "250000";
  promptInput.value = "해안 드라이브와 바다가 보이는 식당을 포함한 당일치기 일정을 짜 주세요. 날씨와 예상 비용도 확인해 주세요.";
  showError(createError);
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;

  const city = cityInput.value.trim();
  const prompt = promptInput.value.trim();
  const budget = budgetInput.valueAsNumber;
  showError(createError);
  showError(approvalError);
  if (!city || !prompt || !Number.isFinite(budget) || budget <= 0) {
    showError(createError, "목적지와 여행 요청을 입력하고 예산은 1원 이상으로 설정해 주세요.");
    (city ? promptInput : cityInput).focus();
    return;
  }

  setBusy(true);
  createLabel.textContent = "일정을 만드는 중";
  if (!activePlan) {
    emptyTitle.textContent = "일정을 만드는 중이에요";
    emptyNote.textContent = "여행 조건에 맞춰 방문 순서와 비용을 정리하고 있어요.";
  }

  try {
    const threadId = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
      byte.toString(16).padStart(2, "0")).join("");
    const plan = await postJson(form.dataset.createUrl, {
      thread_id: threadId,
      city,
      max_budget: budget,
      prompt,
    });
    renderItinerary(plan.current_plan);
    activePlan = plan;
    document.querySelector("#result-city").textContent = city;
    document.querySelector("#result-budget").textContent = moneyFormat.format(budget) + "원";
    emptyState.hidden = true;
    planOutput.hidden = false;
    decisionNote.hidden = true;
    showStatus(plan);
    focusResult();
  } catch (error) {
    showError(createError, error.message);
  } finally {
    emptyTitle.textContent = "여행 조건을 입력해 주세요";
    emptyNote.textContent = "일정을 만들면 여기에서 검토하고 승인할 수 있어요.";
    createLabel.textContent = "일정 만들기";
    setBusy(false);
  }
});

approveButton.addEventListener("click", async () => {
  if (busy || !activePlan?.is_interrupted) return;
  const url = form.dataset.approvalUrl.replace("__thread_id__", encodeURIComponent(activePlan.thread_id));
  showError(approvalError);
  setBusy(true);
  approveLabel.textContent = "승인 중…";
  try {
    activePlan = await postJson(url, {action: "APPROVE"});
    showStatus(activePlan);
    if (activePlan.status === "CONFIRMED") {
      decisionNote.textContent = "승인이 완료됐어요. 이 일정으로 여행을 준비할 수 있어요.";
      decisionNote.hidden = false;
    }
    focusResult();
  } catch (error) {
    showError(approvalError, error.message);
  } finally {
    approveLabel.textContent = "일정 승인";
    setBusy(false);
  }
});
