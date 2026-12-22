import { TEMPLATES } from "./automation/templates.js";
import { formatResultCsv, parseCsv } from "./lib/csv.js";

const templateSelect = document.getElementById("template");
const csvInput = document.getElementById("csv");
const columnsParagraph = document.getElementById("columns");
const settingsSection = document.getElementById("settings");
const countSpan = document.getElementById("count");
const concurrencyInput = document.getElementById("concurrency");
const timeoutInput = document.getElementById("timeout");
const runButton = document.getElementById("run");
const downloadButton = document.getElementById("download");
const copyButton = document.getElementById("copy");
const cancelButton = document.getElementById("cancel");
const rowsTable = document.getElementById("rows");

let fileName = "";
let cancel = () => {};
let header = [];
let records = [];
let results = [];
let resultColumns = [];

const renderRows = () => {
  rowsTable.replaceChildren();

  const headRow = rowsTable.createTHead().insertRow();
  for (const name of [...header, ...resultColumns, "status"]) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = name;
    headRow.appendChild(cell);
  }

  const body = rowsTable.createTBody();
  records.forEach((record, index) => {
    const row = body.insertRow();
    for (const name of header) {
      row.insertCell().textContent = record[name];
    }
    const result = results[index];
    for (const name of resultColumns) {
      row.insertCell().textContent = result.values[name] ?? "";
    }
    const status = row.insertCell();
    status.className = result.status;
    status.textContent = result.error || result.status;
  });
};

const renderColumns = () => {
  const template = TEMPLATES[templateSelect.value];
  const missing = template.columns.filter((name) => !header.includes(name));
  resultColumns = template.resultColumns;
  const failed = fileName !== "" && missing.length > 0;
  columnsParagraph.className = failed ? "failed" : "";
  columnsParagraph.textContent = failed
    ? `CSV header must include: ${missing.join(", ")} (found: ${header.map((name) => JSON.stringify(name)).join(", ")})`
    : `Columns: ${[...template.columns, ...template.optionalColumns].join(", ")}`;
  runButton.disabled = missing.length > 0;
  renderRows();
};

const loadCsv = (name, content) => {
  fileName = name;
  ({ header, records } = parseCsv(content));
  results = records.map(() => ({ status: "pending", values: {}, error: "" }));
  countSpan.textContent = String(records.length);
  settingsSection.hidden = false;
  downloadButton.disabled = true;
  copyButton.disabled = true;
  renderColumns();
};

csvInput.addEventListener("change", async () => {
  const file = csvInput.files[0];
  if (file === undefined) {
    return;
  }
  loadCsv(file.name, await file.text());
});

const selectTemplate = () => {
  const template = TEMPLATES[templateSelect.value];
  timeoutInput.value =
    template.timeout === undefined ? "" : String(template.timeout);
  renderColumns();
};

templateSelect.addEventListener("change", selectTemplate);

runButton.addEventListener("click", async () => {
  const template = TEMPLATES[templateSelect.value];
  const concurrency = Math.max(1, Number(concurrencyInput.value));
  const timeout =
    timeoutInput.value.trim() === ""
      ? null
      : Math.max(1, Number(timeoutInput.value));

  results = records.map(() => ({ status: "pending", values: {}, error: "" }));
  renderColumns();
  runButton.disabled = true;
  csvInput.disabled = true;
  templateSelect.disabled = true;
  downloadButton.disabled = true;
  copyButton.disabled = true;
  cancelButton.disabled = false;

  const port = chrome.runtime.connect({ name: "automation" });
  cancel = () => port.postMessage({ type: "automation:cancel" });
  const automationError = await new Promise((resolve) => {
    port.onDisconnect.addListener(() =>
      resolve("Automation connection closed"),
    );
    port.onMessage.addListener((message) => {
      if (message.type === "automation:progress") {
        results[message.index] = message.result;
        renderRows();
      } else if (message.type === "automation:done") {
        port.disconnect();
        resolve(message.error);
      }
    });
    port.postMessage({
      type: "automation:run",
      template: template.id,
      fileName,
      header,
      records,
      concurrency,
      timeout,
    });
  });
  cancel = () => {};
  if (automationError !== undefined) {
    columnsParagraph.className = "failed";
    columnsParagraph.textContent = automationError;
  }
  runButton.disabled = false;
  csvInput.disabled = false;
  templateSelect.disabled = false;
  downloadButton.disabled = false;
  copyButton.disabled = false;
  cancelButton.disabled = true;
});

cancelButton.addEventListener("click", () => {
  cancelButton.disabled = true;
  cancel();
});

downloadButton.addEventListener("click", () => {
  const anchor = document.createElement("a");
  anchor.href = URL.createObjectURL(
    new Blob([`﻿${formatResultCsv(header, resultColumns, records, results)}`], {
      type: "text/csv",
    }),
  );
  anchor.download = fileName.replace(/\.csv$/i, "-result.csv");
  anchor.click();
  URL.revokeObjectURL(anchor.href);
});

copyButton.addEventListener("click", () => {
  navigator.clipboard.writeText(
    formatResultCsv(header, resultColumns, records, results),
  );
});

TEMPLATES.forEach((template, index) => {
  templateSelect.add(new Option(template.name, index));
});
const parameters = new URLSearchParams(window.location.search);
const initialIndex = TEMPLATES.findIndex(
  (template) => template.id === parameters.get("template"),
);
if (initialIndex !== -1) {
  templateSelect.value = String(initialIndex);
}
selectTemplate();
const csvKey = parameters.get("csv");
if (csvKey !== null) {
  const { [csvKey]: stored } = await chrome.storage.session.get(csvKey);
  // Reloading the tab finds the key already removed
  if (stored !== undefined) {
    await chrome.storage.session.remove(csvKey);
    loadCsv(stored.fileName, stored.csv);
  }
}
