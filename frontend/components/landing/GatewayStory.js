"use client";

// Landing step 1: the telco's silos, the API gateway and its products, in three
// states (opportunity, nextgen, unified). The boxes are plain HTML in a CSS grid whose columns animate between states;
// the wires are an SVG overlay drawn from the boxes' measured positions (they redraw when the scene resizes), each drawn
// in over 900 ms and then flowing. Direction is the telco's: see lib/const/gateway-story.js. Layout and wire geometry
// are checked mechanically by the UI check.
import { useEffect, useRef } from "react";
import { Blocks } from "@/components/ui/Rich";
import { LANDING } from "@/lib/const/content";
import {
  FEED_COLOR, GATEWAY, NEXTGEN_SOURCE_LINKS, PLATFORM, PRODUCTS, PRODUCTS_HEADING, SERVED_VIA, SOURCE_GROUPS, SOURCE_LINKS,
  UNIFIED_SOURCES, WIRE_COLORS,
} from "@/lib/const/gateway-story";
import styles from "./gatewayStory.module.css";

const SVG_NS = "http://www.w3.org/2000/svg";
const productColor = (id) => PRODUCTS.find((p) => p.id === id).color;
// ms to wait for the grid to settle before drawing, per state
const SETTLE = { opportunity: 200, nextgen: 470, unified: 550 };

function rect(el, scene) {
  const r = el.getBoundingClientRect();
  const s = scene.getBoundingClientRect();
  return { left: r.left - s.left, right: r.right - s.left, top: r.top - s.top, bottom: r.bottom - s.top, cx: (r.left + r.right) / 2 - s.left, cy: (r.top + r.bottom) / 2 - s.top };
}

// one wire: from the right edge of `from` to the left edge of `to`; `at` is the box whose height the wire runs at
// (a product's), `curve` bends it (silos into the gateway); `both` puts an arrowhead at each end
function addPath(layer, scene, { from, to, at, curve, both, color, index, token, current, reduced, draw }) {
  const a = rect(from, scene);
  const b = rect(to, scene);
  const anchor = at ? rect(at, scene) : null;
  const x1 = a.right;
  const x2 = b.left;
  const y1 = curve ? a.cy : (anchor ? anchor.cy : a.cy);
  const y2 = anchor ? anchor.cy : (curve ? b.cy : a.cy);
  const bend = Math.max(22, Math.abs(x2 - x1) * 0.42);
  const d = curve ? `M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}` : `M ${x1} ${y1} L ${x2} ${y2}`;
  const path = document.createElementNS(SVG_NS, "path");
  path.setAttribute("d", d);
  path.setAttribute("class", styles.wire);
  path.setAttribute("stroke", WIRE_COLORS[color]);
  path.setAttribute("data-wire", "");
  path.setAttribute("data-from", from.dataset.node);
  path.setAttribute("data-to", to.dataset.node);
  path.setAttribute("data-ends", both ? "both" : "end");
  path.setAttribute("marker-end", `url(#gs-arrow-${color})`);
  if (both) path.setAttribute("marker-start", `url(#gs-arrow-${color})`);
  layer.appendChild(path);
  if (!draw) return;
  const flow = () => { path.style.transition = ""; path.style.strokeDasharray = "8 8"; path.style.strokeDashoffset = "0"; path.classList.add(styles.flowing); };
  if (reduced) { flow(); path.style.animation = "none"; return; }
  const length = path.getTotalLength();
  path.style.strokeDasharray = `${length}`;
  path.style.strokeDashoffset = `${length}`;
  requestAnimationFrame(() => {
    if (token !== current.token) return;
    path.style.transition = "stroke-dashoffset 900ms cubic-bezier(.2,.75,.25,1)";
    path.style.strokeDashoffset = "0";
  });
  window.setTimeout(() => { if (token === current.token && path.isConnected) flow(); }, 930 + index * 18);
}

function drawWires(scene, layer, state, current, { animate }) {
  current.token += 1;
  const token = current.token;
  layer.replaceChildren();
  layer.parentElement.setAttribute("viewBox", `0 0 ${scene.clientWidth} ${scene.clientHeight}`);
  const node = (id) => scene.querySelector(`[data-node="${id}"]`);
  const gateway = node("gateway");
  const platform = node("platform");
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const base = { token, current, reduced, draw: animate || reduced };
  let index = 0;
  const live = (id) => node(`product-${id}`).getBoundingClientRect().height > 0;
  const wire = (o) => addPath(layer, scene, { ...base, index: index++, ...o });
  if (state !== "unified") {
    // today: the gateway queries each silo at request time: a request and an answer on every line
    const links = state === "nextgen" ? [...SOURCE_LINKS, ...NEXTGEN_SOURCE_LINKS] : SOURCE_LINKS;
    links.forEach(([source, product]) => wire({ from: node(source), to: gateway, at: node(`product-${product}`), curve: true, both: true, color: productColor(product) }));
    PRODUCTS.filter((p) => live(p.id)).forEach((p) => wire({ from: gateway, to: node(`product-${p.id}`), at: node(`product-${p.id}`), both: true, color: p.color }));
  } else {
    // unified: change data capture feeds the platform one way; the gateway reads it and answers, both ways
    UNIFIED_SOURCES.forEach((id) => wire({ from: node(id), to: platform, color: FEED_COLOR }));
    PRODUCTS.filter((p) => live(p.id)).forEach((p) => {
      wire({ from: platform, to: gateway, at: node(`product-${p.id}`), both: true, color: p.color });
      wire({ from: gateway, to: node(`product-${p.id}`), at: node(`product-${p.id}`), both: true, color: p.color });
    });
  }
  if (!animate) {
    layer.querySelectorAll("path").forEach((path) => {
      path.style.transition = "none"; path.style.strokeDasharray = "8 8"; path.style.strokeDashoffset = "0"; path.classList.add(styles.flowing);
    });
  }
}

export default function GatewayStory({ state, texts, onNext }) {
  const sceneRef = useRef(null);
  const layerRef = useRef(null);
  const current = useRef({ token: 0 });

  useEffect(() => {
    const scene = sceneRef.current;
    const layer = layerRef.current;
    const cur = current.current;
    let frame = 0;
    let resize = 0;
    layer.replaceChildren();
    const timer = window.setTimeout(() => {
      frame = requestAnimationFrame(() => requestAnimationFrame(() => drawWires(scene, layer, state, cur, { animate: true })));
    }, SETTLE[state]);
    const observer = new ResizeObserver(() => {
      window.clearTimeout(resize);
      resize = window.setTimeout(() => drawWires(scene, layer, state, cur, { animate: false }), 120);
    });
    observer.observe(scene);
    return () => {
      cur.token += 1; // a wire still drawing stops
      window.clearTimeout(timer);
      window.clearTimeout(resize);
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [state]);

  const panel = state === "unified" ? texts.unified : texts.opportunity;
  const button = (
    <button type="button" id="landing-next" className={styles.cta} onClick={onNext}>{LANDING.buttons[state]}</button>
  );

  return (
    <div ref={sceneRef} className={`${styles.scene} landing-panel`} data-state={state} id="gateway-story" aria-label="Interactive telecom data product walkthrough">
      <svg className={styles.wires} aria-hidden="true" preserveAspectRatio="none">
        <defs>
          {Object.entries(WIRE_COLORS).map(([name, fill]) => (
            <marker key={name} id={`gs-arrow-${name}`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0 0 L10 5 L0 10 z" fill={fill} />
            </marker>
          ))}
        </defs>
        <g ref={layerRef} />
      </svg>

      <div className={styles.sources}>
        {SOURCE_GROUPS.map((group) => (
          <section key={group.id} className={styles.group}>
            <h2 className={styles.groupTitle}>{group.title}</h2>
            {group.nodes.map((n) => (
              <div key={n.id} className={`${styles.node} ${styles[`tone_${n.tone}`]}`} data-node={n.id}>
                <strong>{n.name}</strong>
                <small>{n.tech}</small>
              </div>
            ))}
          </section>
        ))}
      </div>
      <div className={styles.leftGutter} aria-hidden="true" />

      <section className={styles.platform} data-node="platform" aria-label={PLATFORM.title}>
        <h2>{PLATFORM.title}</h2>
        <div className={styles.platformTag}>{PLATFORM.tag}</div>
        {PLATFORM.capabilities.map((c) => <div key={c} className={styles.capability}>{c}</div>)}
      </section>
      <div className={styles.middleGutter} aria-hidden="true" />

      <section className={styles.gateway} data-node="gateway">
        <div className={styles.gatewayCopy}>{GATEWAY.name}<em>{GATEWAY.note}</em></div>
      </section>
      <div className={styles.rightGutter} aria-hidden="true" />

      <section className={styles.products}>
        <h2 className={styles.productsHeading}>{PRODUCTS_HEADING}</h2>
        {PRODUCTS.map((p) => (
          <article key={p.id} className={`${styles.card} ${p.nextgen ? styles.nextgen : ""}`} data-node={`product-${p.id}`} data-color={p.color} style={{ "--tone": WIRE_COLORS[p.color] }}>
            <h3>{p.name} <span>[{p.tag}]</span></h3>
            <p>{p.does}</p>
            <p className={styles.stitch}>Stitches: {p.stitches}</p>
            <p>Industries: {p.industries}</p>
            <p className={styles.served}>{SERVED_VIA}</p>
          </article>
        ))}
        {state === "opportunity" && button}
      </section>

      <aside className={styles.story}>
        <div>
          <h2>{panel.heading}</h2>
          <Blocks blocks={panel.blocks} className={`${styles.storyText} landing-text`} />
        </div>
        {state !== "opportunity" && button}
      </aside>
    </div>
  );
}
