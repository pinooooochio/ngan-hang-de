// Chuyển phần chữ của nội dung LaTeX sang HTML để xem nhanh trên web.
// Công thức ($...$, \[...\]) giữ nguyên cho MathJax vẽ. Đây chỉ là xem trước gần đúng;
// bản chính xác là PDF biên dịch bằng XeLaTeX.

const MATH_RE = /((?<!\\)\$\$[\s\S]+?\$\$|(?<!\\)\$[^$]+?\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\))/g;

function escapeHtml(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

/** Đọc nhóm {...} bắt đầu tại s[i] === "{". Trả về [nội dung, vị trí sau "}"] hoặc null. */
function readGroup(s: string, i: number): [string, number] | null {
  while (i < s.length && /\s/.test(s[i])) i++;
  if (s[i] !== "{") return null;
  let depth = 0;
  for (let j = i; j < s.length; j++) {
    const ch = s[j];
    if (ch === "\\") {
      j++;
      continue;
    }
    if (ch === "{") depth++;
    else if (ch === "}" && --depth === 0) return [s.slice(i + 1, j), j + 1];
  }
  return null;
}

/** Thay mọi lệnh \name{a}{b}... bằng kết quả của fn. */
function replaceCommand(s: string, name: string, nargs: number, fn: (args: string[]) => string): string {
  const re = new RegExp(`\\\\${name}(?![A-Za-z])`, "g");
  let out = "";
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(s))) {
    let pos = m.index + m[0].length;
    // bỏ qua tham số tuỳ chọn [..]
    const opt = /^\s*\[[^\]]*\]/.exec(s.slice(pos));
    if (opt) pos += opt[0].length;
    const args: string[] = [];
    let ok = true;
    for (let k = 0; k < nargs; k++) {
      const g = readGroup(s, pos);
      if (!g) {
        ok = false;
        break;
      }
      args.push(g[0]);
      pos = g[1];
    }
    if (!ok) continue;
    out += s.slice(last, m.index) + fn(args);
    last = pos;
    re.lastIndex = pos;
  }
  return out + s.slice(last);
}

function textToHtml(s: string): string {
  let t = escapeHtml(s);
  t = replaceCommand(t, "includegraphics", 1, () => '<span class="tex-figure">[hình ảnh: xem PDF]</span>');
  t = replaceCommand(t, "textbf", 1, ([a]) => `<b>${a}</b>`);
  t = replaceCommand(t, "textit", 1, ([a]) => `<i>${a}</i>`);
  t = replaceCommand(t, "emph", 1, ([a]) => `<i>${a}</i>`);
  // chỗ trống điền từ (đề Tiếng Anh): \underline{\hspace{2cm}} thành một đoạn gạch dưới
  const width = (a: string) => (/^\s*\d*\.?\d+\s*(cm|mm|em|ex|pt|in)\s*$/.test(a) ? a.replace(/\s+/g, "") : "2cm");
  t = t.replace(/\\underline\{\s*\\hspace\*?\{([^{}]*)\}\s*\}/g, (_, a) => `<span class="tex-blank" style="width:${width(a)}"></span>`);
  // chỗ trống đánh số trong đoạn văn: \cho{13} thành "(13) ____", \cho{} chỉ còn chỗ trống
  t = replaceCommand(t, "cho", 1, ([a]) => `${a.trim() ? `<b>(${a.trim()})</b>&nbsp;` : ""}<span class="tex-blank" style="width:1.6cm"></span>`);
  t = replaceCommand(t, "hspace\\*?", 1, ([a]) => `<span class="tex-space" style="width:${width(a)}"></span>`);
  t = t.replace(/\\(dotfill|hrulefill)(?![A-Za-z])/g, '<span class="tex-blank" style="width:3cm"></span>');
  t = replaceCommand(t, "underline", 1, ([a]) => `<u>${a}</u>`);
  t = replaceCommand(t, "immini", 2, ([a, b]) => `<div class="tex-immini"><div>${a}</div><div>${b}</div></div>`);
  t = t.replace(/\\begin\{enumerate\}(\[[^\]]*\])?/g, "<ol>").replace(/\\end\{enumerate\}/g, "</ol>");
  t = t.replace(/\\begin\{itemize\}(\[[^\]]*\])?/g, "<ul>").replace(/\\end\{itemize\}/g, "</ul>");
  t = t.replace(/\\item(?![A-Za-z])\s*/g, "<li>");
  t = replaceCommand(t, "loigiai", 1, ([a]) => `<div class="tex-loigiai"><b><i>Lời giải.</i></b> ${a}</div>`);
  t = t.replace(/\\begin\{loigiai\}/g, '<div class="tex-loigiai"><b><i>Lời giải.</i></b> ').replace(/\\end\{loigiai\}/g, "</div>");
  t = replaceCommand(t, "section\\*?", 1, ([a]) => `<h4 class="tex-h">${a}</h4>`);
  t = replaceCommand(t, "subsection\\*?", 1, ([a]) => `<h5 class="tex-h">${a}</h5>`);
  t = replaceCommand(t, "subsubsection\\*?", 1, ([a]) => `<h5 class="tex-h">${a}</h5>`);
  t = t.replace(/\\begin\{center\}/g, '<div class="tex-center">').replace(/\\end\{center\}/g, "</div>");
  t = t.replace(/\\\\/g, "<br>");
  t = t.replace(/\n\s*\n/g, "<br><br>");
  t = t.replace(/~/g, "&nbsp;").replace(/---/g, "—").replace(/--/g, "–");
  // dấu ba chấm ngoài công thức (chỗ trống "\ldots\ldots\ldots{}" trong đề Tiếng Anh)
  t = t.replace(/\\(ldots|dots|textellipsis)(?![A-Za-z])(\{\})?/g, "…");
  t = t.replace(/\\(hline|toprule|midrule|bottomrule)(?![A-Za-z])\s*/g, "");
  t = t.replace(/\\(&amp;|%|#|_)/g, "$1");
  t = t.replace(/\\(quad|qquad|hfill)(?![A-Za-z])\s*/g, "&emsp;");
  t = t.replace(/\\(True|Pin|noindent|medskip|smallskip|bigskip|par)(?![A-Za-z])\s*/g, "");
  return t;
}

const TAB_BEGIN_RE = /\\begin\{(tabular\*?|tabularx|longtable)\}/g;

/** Tách cột theo dấu & (không tính \&), không cắt bên trong {...} hay $...$. */
function splitTop(s: string, sep: "&" | "\\\\"): string[] {
  const out: string[] = [];
  let depth = 0;
  let math = false;
  let start = 0;
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (sep === "\\\\" && ch === "\\" && s[i + 1] === "\\" && depth === 0 && !math) {
      out.push(s.slice(start, i));
      i++;
      // bỏ khoảng cách tuỳ chọn sau \\, ví dụ \\[2pt]
      const m = /^\[[^\]]*\]/.exec(s.slice(i + 1));
      if (m) i += m[0].length;
      start = i + 1;
      continue;
    }
    if (ch === "\\") {
      i++;
      continue;
    }
    if (ch === "{") depth++;
    else if (ch === "}") depth--;
    else if (ch === "$") math = !math;
    else if (sep === "&" && ch === "&" && depth === 0 && !math) {
      out.push(s.slice(start, i));
      start = i + 1;
    }
  }
  out.push(s.slice(start));
  return out;
}

/** Căn lề từng cột theo khai báo {lcr|p{..}}. */
function colAligns(spec: string): string[] {
  const out: string[] = [];
  const re = /([lcrXL])|[pmb]\s*\{[^{}]*\}|>\s*\{[^{}]*\}|<\s*\{[^{}]*\}|@\s*\{[^{}]*\}|\*\s*\{(\d+)\}\s*\{([^{}]*)\}/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(spec))) {
    if (m[2]) for (let k = 0; k < Number(m[2]); k++) out.push(...colAligns(m[3]));
    else if (m[1]) out.push(m[1] === "c" ? "center" : m[1] === "r" ? "right" : "left");
    else if (/^[pmb]/.test(m[0])) out.push("left");
  }
  return out;
}

/** \begin{tabular}{spec} ... \end{tabular} thành bảng HTML; nội dung ô đổi bằng latexToHtml (công thức vẫn để MathJax vẽ). */
function tabularToHtml(body: string, spec: string, figures: string[], tables: string[]): string {
  const aligns = colAligns(spec);
  const rows = splitTop(body, "\\\\")
    .map((r) => r.replace(/\\(hline|toprule|midrule|bottomrule)(?![A-Za-z])|\\cline\s*\{[^{}]*\}/g, "").trim())
    .filter((r) => r !== "");
  const html = rows
    .map((r) => {
      let col = 0;
      const cells = splitTop(r, "&").map((c) => {
        let span = 1;
        let al = aligns[col] || "left";
        let inner = c.trim();
        const mc = /^\\multicolumn\s*\{(\d+)\}\s*\{([^{}]*)\}\s*/.exec(inner);
        if (mc) {
          const g = readGroup(inner, mc[0].length);
          if (g) {
            span = Number(mc[1]);
            al = colAligns(mc[2])[0] || al;
            inner = g[0];
          }
        }
        col += span;
        return `<td${span > 1 ? ` colspan="${span}"` : ""} style="text-align:${al}">${latexToHtml(inner, figures).replace(/\u0000TAB(\d+)\u0000/g, (m, i) => tables[Number(i)] ?? m)}</td>`;
      });
      return `<tr>${cells.join("")}</tr>`;
    })
    .join("");
  return `<table class="tex-tabular"><tbody>${html}</tbody></table>`;
}

/** Thay các bảng bằng chỗ giữ \u0000TAB{i}\u0000 (HTML để trong `tables`). Bảng lồng nhau xử lý từ trong ra. */
function extractTables(src: string, tables: string[], figures: string[]): string {
  let out = src;
  for (let guard = 0; guard < 50; guard++) {
    // tìm bảng trong cùng: \begin cuối cùng trước \end đầu tiên
    TAB_BEGIN_RE.lastIndex = 0;
    const ends = /\\end\{(tabular\*?|tabularx|longtable)\}/.exec(out);
    if (!ends) break;
    let begin: RegExpExecArray | null = null;
    let m: RegExpExecArray | null;
    while ((m = TAB_BEGIN_RE.exec(out)) && m.index < ends.index) begin = m;
    if (!begin) break;
    let pos = begin.index + begin[0].length;
    if (begin[1] !== "tabular") {
      // tabular* / tabularx có thêm tham số độ rộng
      const w = readGroup(out, pos);
      if (w) pos = w[1];
    }
    const opt = /^\s*\[[^\]]*\]/.exec(out.slice(pos));
    if (opt) pos += opt[0].length;
    const spec = readGroup(out, pos);
    const specText = spec ? spec[0] : "";
    const bodyStart = spec ? spec[1] : pos;
    tables.push(tabularToHtml(out.slice(bodyStart, ends.index), specText, figures, tables));
    out = out.slice(0, begin.index) + `\u0000TAB${tables.length - 1}\u0000` + out.slice(ends.index + ends[0].length);
  }
  return out;
}

const TIKZ_RE = /\\begin\{tikzpicture\}[\s\S]*?\\end\{tikzpicture\}/g;

/** Chuyển nội dung LaTeX sang HTML. Mỗi hình TikZ thành một chỗ trống `<span data-fig="i">`
 *  (i là vị trí trong `figures`) để Tex thay bằng ảnh SVG do máy chủ vẽ. */
export function latexToHtml(src: string, figures: string[] = []): string {
  // Tách hình trước, vì trong hình cũng có $...$
  const marked = src.replace(TIKZ_RE, (code) => {
    figures.push(code);
    return `\u0000FIG${figures.length - 1}\u0000`;
  });
  const tables: string[] = [];
  const noTables = extractTables(marked, tables, figures);
  // Cất công thức vào chỗ giữ trước khi đổi phần chữ, để \textbf{Trường hợp $x>0$.}, \textit, \underline...
  // có công thức bên trong vẫn đọc được trọn nhóm {...}
  const maths: string[] = [];
  const noMath = noTables.replace(MATH_RE, (m) => {
    maths.push(m);
    return `\u0000MATH${maths.length - 1}\u0000`;
  });
  return textToHtml(noMath)
    .replace(/\u0000MATH(\d+)\u0000/g, (_, i) => escapeHtml(maths[Number(i)]))
    .replace(/\u0000TAB(\d+)\u0000/g, (m, i) => tables[Number(i)] ?? m)
    .replace(/\u0000FIG(\d+)\u0000/g, '<span class="tex-figure" data-fig="$1">[đang vẽ hình…]</span>');
}
