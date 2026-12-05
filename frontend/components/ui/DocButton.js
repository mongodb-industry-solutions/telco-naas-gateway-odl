"use client";

// Data-model popup: the live MongoDB document behind a region, as stored, with the schema that
// governs it. Read through GET /api/doc (allow-listed collections, find_one only).
import { useState } from "react";
import { Button } from "@via-ds/components/button";
import { Dialog, DialogRoot } from "@via-ds/components/dialog";
import { Content } from "@via-ds/components/structure";
import { Text } from "@via-ds/components/typography";
import styles from "./ui.module.css";

const REPO = "https://github.com/mongodb-industry-solutions/telco-naas-gateway-odl/blob/main";

// `inline`: the label alone, for a citation inside a sentence (the "Ask the ledger" answer)
export default function DocButton({ collection, docKey, label = "Document", inline = false }) {
  const [doc, setDoc] = useState(null);
  const [error, setError] = useState(null);

  async function load(open) {
    if (!open || doc) return;
    try {
      const r = await fetch(`/api/doc?collection=${encodeURIComponent(collection)}&key=${encodeURIComponent(docKey)}`);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      setDoc(await r.json());
    } catch (e) {
      setError(String(e.message || e));
    }
  }

  return (
    <DialogRoot onOpenChange={load}>
      <Button size="small" variant="tertiary" aria-label={`Show the ${collection} document`}>
        {inline ? label : <>{"{ }"} {label}</>}
      </Button>
      <Dialog size="large" aria-label={`${collection} document`}>
        <Content isScrollable className="h-[560px]">
          <Text textStyle="heading3">
            <span className={styles.mono}>{collection}</span> · the live document
          </Text>
          {doc ? (
            <>
              <p className={styles.sub} style={{ overflowWrap: "anywhere" }}>
                Read from MongoDB as stored ({doc.key_field} = <span className={styles.mono}>{doc.key}</span>).{" "}
                {doc.schema && (
                  <>
                    Governed by <a href={`${REPO}/${doc.schema}`} target="_blank" rel="noreferrer">{doc.schema}</a>.
                  </>
                )}
              </p>
              <pre className={`${styles.docPre} doc-json`}>{JSON.stringify(doc.document, null, 2)}</pre>
            </>
          ) : (
            <p className={styles.sub}>{error ? `The document could not be read: ${error}` : "Reading the document…"}</p>
          )}
        </Content>
      </Dialog>
    </DialogRoot>
  );
}
