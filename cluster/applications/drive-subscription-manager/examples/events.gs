function install() {
  for (const trigger of ScriptApp.getProjectTriggers()) {
    if (trigger.getHandlerFunction() === "handleEvents") {
      ScriptApp.deleteTrigger(trigger);
    }
  }
  ScriptApp.newTrigger("handleEvents").forSpreadsheet(SpreadsheetApp.getActiveSpreadsheet()).onChange().create();
}

function handleEvents() {
  // https://developers.google.com/apps-script/guides/services/quotas
  const deadline = Date.now() + 4 * 60 * 1000;
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(30 * 1000)) {
    return;
  }
  try {
    const sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName("events");
    const count = sheet.getLastRow() - 1;
    if (count < 1) {
      return;
    }
    let handled = 0;
    try {
      for (const [, id, type, fileId, event] of sheet.getRange(2, 1, count, 5).getValues()) {
        if (Date.now() > deadline) {
          break;
        }
        handleEvent(id, type, fileId, JSON.parse(event));
        handled++;
      }
    } finally {
      if (handled > 0) {
        sheet.deleteRows(2, handled);
        SpreadsheetApp.flush();
      }
    }
  } finally {
    lock.releaseLock();
  }
}

function handleEvent(id, type, fileId, event) {
  console.log(id, type, fileId, event);
}
