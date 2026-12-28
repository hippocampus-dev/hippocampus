const SENTENCE_END = /(?:[。！？]+[」』）]*|[.!?]+(?=\s))\s*/g;

export function splitSentences(text: string) {
  const starts = [
    0,
    ...Array.from(
      text.matchAll(SENTENCE_END),
      (match) => match.index + match[0].length,
    ).filter((start) => start < text.length),
  ];
  return starts.map((start, index) => text.slice(start, starts[index + 1]));
}
