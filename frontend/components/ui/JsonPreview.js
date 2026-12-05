"use client";

// The tinted response-body preview, rendered from the backend's lines/segments (data/studio.py json_lines):
// keys, strings, numbers and literals tinted; operator-extension lines marked and tagged. Copy puts the JSON on
// the clipboard (VIA CopyButton). VIA's CodeBlock has no way to mark extension fields, hence this component.
import { Button } from "@via-ds/components/button";
import { CopyButton } from "@via-ds/components/copyable";
import styles from "./ui.module.css";

export default function JsonPreview({ preview, label }) {
  return (
    <div className={`${styles.code} code`}>
      <div className={styles.codeTop}>
        <span>{label}</span>
        <CopyButton copyText={preview.raw}>
          <Button size="small">Copy</Button>
        </CopyButton>
      </div>
      <pre>
        {preview.lines.map((line, i) => (
          <span key={i} className={`${styles.ln} ${line.kind === "extension" ? styles.extension : ""}`}>
            {"  ".repeat(line.indent)}
            {line.segments.map((seg, j) => (
              <span key={j} className={styles[seg.c]}>{seg.t}</span>
            ))}
            {line.kind === "extension" && line.indent === 1 && line.segments[0]?.c === "key" && (
              <span className={`${styles.extTag} ext-tag`}>operator extension</span>
            )}
          </span>
        ))}
      </pre>
    </div>
  );
}
