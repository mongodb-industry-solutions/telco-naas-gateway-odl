// One static slide of the landing: the heading, the slide's picture (a vector, from
// public/landing/), the copy beside it and, on the second slide, its three pills. The frame around it (the progress rail,
// Skip, Previous, Continue) is Landing's. Everything here is markup: the picture is the only image.
import { Rich } from "@/components/ui/Rich";
import styles from "./slides.module.css";

export default function Slide({ slide }) {
  return (
    <>
      <h1 className={styles.heading}><Rich parts={slide.heading} /></h1>
      <main className={styles.body}>
        {/* the vector's blank ground above its drawing is cropped (slide.crop, in its 960 x 540 units), so the top of the
            drawing is the top of the picture and the copy beside it levels with it */}
        <div className={`${styles.picture} landing-picture`} style={{ aspectRatio: `960 / ${540 - (slide.crop || 0)}` }}>
          {/* eslint-disable-next-line @next/next/no-img-element -- an SVG: the vector is shown as drawn, not optimised */}
          <img src={slide.image} alt={slide.alt} className={`${styles.image} landing-image`}
            style={slide.crop ? { marginTop: `-${(slide.crop / 960) * 100}%` } : undefined} />
        </div>
        <div className={`${styles.copy} ${slide.lower ? styles.copyLower : ""} landing-copy`}>
          {slide.copy.map((block, i) =>
            block.h ? <h2 key={i}>{block.h}</h2>
              : block.ul ? <ul key={i}>{block.ul.map((item, j) => <li key={j}><Rich parts={item} /></li>)}</ul>
              : <p key={i}><Rich parts={block.p} /></p>)}
          {slide.pills && (
            <div className={`${styles.pills} landing-pills`}>
              {slide.pills.map((label) => <span key={label} className={styles.pill}>{label}</span>)}
            </div>
          )}
        </div>
      </main>
    </>
  );
}
