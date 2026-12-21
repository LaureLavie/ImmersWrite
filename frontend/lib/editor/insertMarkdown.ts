// frontend/lib/editor/insertMarkdown.ts

export function wrapSelection(
  textarea: HTMLTextAreaElement,
  before: string,
  after: string = before
): string {
  const { selectionStart, selectionEnd, value } = textarea;
  const selected = value.slice(selectionStart, selectionEnd) || "texte";
  const newValue =
    value.slice(0, selectionStart) +
    before + selected + after +
    value.slice(selectionEnd);

  // repositionne le curseur après l'insertion
  requestAnimationFrame(() => {
    textarea.focus();
    textarea.selectionStart = selectionStart + before.length;
    textarea.selectionEnd = selectionStart + before.length + selected.length;
  });

  return newValue;
}

export function insertAtCursor(textarea: HTMLTextAreaElement, text: string): string {
  const { selectionStart, selectionEnd, value } = textarea;
  const newValue = value.slice(0, selectionStart) + text + value.slice(selectionEnd);
  requestAnimationFrame(() => {
    textarea.focus();
    const pos = selectionStart + text.length;
    textarea.selectionStart = textarea.selectionEnd = pos;
  });
  return newValue;
}

// Retire gras, italique, couleur et alignement (les séparateurs *** ou --- sont conservés)
export function stripFormatting(text: string): string {
  const hr: string[] = [];
  const t = text
    .replace(/^[ \t]*([*_-][ \t]*){3,}$/gm, (m) => `\u0000${hr.push(m) - 1}\u0000`)
    .replace(/\n?<div[^>]*>\n{0,2}/gi, "")
    .replace(/\n{0,2}<\/div>\n?/gi, "")
    .replace(/<\/?span[^>]*>/gi, "")
    .replace(/\*\*([\s\S]+?)\*\*/g, "$1")
    .replace(/\*([^*\s](?:[^*]*[^*\s])?)\*/g, "$1");
  return t.replace(/\u0000(\d+)\u0000/g, (_, i) => hr[Number(i)]);
}

// Sans sélection : tout le texte. Avec sélection : inclut les balises qui l'entourent directement.
export function clearFormatting(textarea: HTMLTextAreaElement): string {
  const { selectionStart, selectionEnd, value } = textarea;
  const whole = selectionStart === selectionEnd;
  let start = selectionStart;
  let end = selectionEnd;
  if (whole) {
    start = 0;
    end = value.length;
  } else {
    let m: RegExpMatchArray | null;
    while ((m = value.slice(0, start).match(/(\*{1,3}|<span[^>]*>|\n?<div[^>]*>\n{0,2})$/))) start -= m[0].length;
    while ((m = value.slice(end).match(/^(\*{1,3}|<\/span>|\n{0,2}<\/div>\n?)/))) end += m[0].length;
  }
  const cleaned = stripFormatting(value.slice(start, end));
  requestAnimationFrame(() => {
    textarea.focus();
    textarea.selectionStart = whole ? 0 : start;
    textarea.selectionEnd = whole ? 0 : start + cleaned.length;
  });
  return value.slice(0, start) + cleaned + value.slice(end);
}
