"use client";

// The explainer: a collapsed-by-default disclosure, a 💡 title row, a body and an optional
// diagram. VIA's Disclosure (not a <details>: the console's checks forbid inline expansion by that element). The
// diagram is a generated SVG (`diagramSrc`); its spec is the alt text, and `Diagram` shows it as labelled
// plain boxes where there is no image.
import { Disclosure, DisclosureHeader, DisclosurePanel } from "@via-ds/components/disclosure";
import { Card } from "@via-ds/components/card";
import styles from "./ui.module.css";

// A diagram spec: `lanes` are rows of boxes read top to bottom (an arrow between rows); `base` is the layer beneath.
// An `src` (an SVG in public/explainers/ or public/intro/) replaces the boxes when it exists.
export function Diagram({ spec, src, className = "" }) {
  if (src) {
    // eslint-disable-next-line @next/next/no-img-element
    return <img src={src} alt={spec?.caption || ""} className={`${styles.diagramImg} diagram ${className}`} />;
  }
  if (!spec) return null;
  return (
    <figure className={`${styles.diagramBox} diagram ${className}`} aria-label={spec.caption}>
      {spec.lanes.map((lane, i) => (
        <div key={i} className={styles.diagramLane}>
          {i > 0 && <span className={styles.diagramArrow} aria-hidden="true">↓</span>}
          <div className={styles.diagramRow}>
            {lane.map((box, j) => <span key={j} className={styles.diagramNode}>{box}</span>)}
          </div>
        </div>
      ))}
      {spec.base && <div className={styles.diagramBase}>{spec.base}</div>}
      <figcaption className={styles.caption}>{spec.caption}</figcaption>
    </figure>
  );
}

export default function Explainer({ id, title, children, diagram, diagramSrc }) {
  return (
    <Card id={id} className={`${styles.explainer} explainer`}>
      <Disclosure>
        <DisclosureHeader>
          <span className={styles.explainerTitle}><span aria-hidden="true">💡</span><span>{title}</span></span>
        </DisclosureHeader>
        <DisclosurePanel>
          <div className={styles.explainerBody}>
            {children}
            {(diagram || diagramSrc) && <Diagram spec={diagram} src={diagramSrc} />}
          </div>
        </DisclosurePanel>
      </Disclosure>
    </Card>
  );
}
