// Content parts (lib/const/content.js): strings, `{ text, bold }` and `{ text, href }`. A link is an external source
// and opens in a new tab (content file, rules); a paragraph is a list of parts, a list item the same.
import styles from "./ui.module.css";

export function Rich({ parts }) {
  return (parts || []).map((part, i) =>
    typeof part === "string" ? (
      <span key={i}>{part}</span>
    ) : part.href ? (
      <a key={i} href={part.href} target="_blank" rel="noopener noreferrer" className={styles.extLink}>{part.text}</a>
    ) : (
      <strong key={i}>{part.text}</strong>
    ));
}

// A page's body, in the order the content gives it: paragraphs (`center: true` centres one), bullet lists, `cols` (side
// by side, each a list of lines, centred) and `rule` (a heavy dividing line).
const parts = (line) => (typeof line === "string" ? [line] : line);

export function Blocks({ blocks, className = "" }) {
  return (
    <div className={`${styles.prose} ${className}`}>
      {blocks.map((block, i) =>
        block.rule ? (
          <hr key={i} className={styles.proseRule} />
        ) : block.cols ? (
          <div key={i} className={styles.proseCols}>
            {block.cols.map((lines, j) => (
              <div key={j}>{lines.map((line, k) => <p key={k}><Rich parts={parts(line)} /></p>)}</div>
            ))}
          </div>
        ) : block.ul ? (
          <ul key={i}>{block.ul.map((item, j) => <li key={j}><Rich parts={item} /></li>)}</ul>
        ) : (
          <p key={i} className={block.center ? styles.proseCenter : undefined}><Rich parts={block.p} /></p>
        ))}
    </div>
  );
}
