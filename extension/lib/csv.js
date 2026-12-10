export function parseCsv(content) {
  // https://www.rfc-editor.org/rfc/rfc4180
  const text = content.replace(/^﻿/, "");
  const table = [];
  let cells = [];
  let field = "";
  let quoted = false;
  for (let index = 0; index < text.length; index++) {
    const character = text[index];
    if (quoted) {
      if (character !== '"') {
        field += character;
      } else if (text[index + 1] === '"') {
        field += '"';
        index++;
      } else {
        quoted = false;
      }
    } else if (character === '"') {
      quoted = true;
    } else if (character === ",") {
      cells.push(field);
      field = "";
    } else if (character === "\r" || character === "\n") {
      if (character === "\r" && text[index + 1] === "\n") {
        index++;
      }
      cells.push(field);
      table.push(cells);
      cells = [];
      field = "";
    } else {
      field += character;
    }
  }
  if (field.length > 0 || cells.length > 0) {
    cells.push(field);
    table.push(cells);
  }

  const header = table[0] ?? [];
  const records = table
    .slice(1)
    .map((row) =>
      Object.fromEntries(header.map((name, index) => [name, row[index] ?? ""])),
    );
  return { header, records };
}

export function formatResultCsv(header, resultColumns, records, results) {
  const table = [
    [...header, ...resultColumns, "error"],
    ...records.map((record, index) => [
      ...header.map((name) => record[name]),
      ...resultColumns.map((name) => results[index].values[name] ?? ""),
      results[index].error,
    ]),
  ];
  // https://www.rfc-editor.org/rfc/rfc4180
  return table
    .map((cells) =>
      cells
        .map((cell) =>
          /[",\r\n]/.test(cell) ? `"${cell.replaceAll('"', '""')}"` : cell,
        )
        .join(","),
    )
    .join("\r\n");
}
