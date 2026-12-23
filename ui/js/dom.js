// A very small renderer. Describe the page with h(), and patch() changes only
// what differs, so focus, typing and scroll position survive every update.
// Text always becomes a text node. There is no way to pass markup through here.

const SVG = new Set(['svg', 'path', 'g', 'circle', 'rect']);

const clean = (kids) => kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false && k !== true && k !== '');

export function h(tag, props, ...kids) {
  return { tag, props: props || {}, key: props?.key, kids: clean(kids) };
}

function handle(e) {
  if (e.type === 'click' && e.currentTarget.getAttribute('aria-disabled') === 'true') return e.preventDefault();
  e.currentTarget.ccuOn?.[e.type]?.(e);
}

function setProps(el, next, prev) {
  for (const name of new Set([...Object.keys(prev), ...Object.keys(next)])) {
    const a = prev[name], b = next[name];
    if (name === 'key' || name === 'mount') continue;
    if (name === 'on') {
      for (const type of Object.keys(b || {})) if (!el.ccuOn || !(type in el.ccuOn)) el.addEventListener(type, handle);
      el.ccuOn = { ...Object.fromEntries(Object.keys(el.ccuOn || {}).map((t) => [t, undefined])), ...b };
      continue;
    }
    if (a === b) continue;
    if (/^on|^style$|^srcdoc$|html$/i.test(name)) throw new Error(`refused attribute ${name}`);
    if (name === 'href' && !String(b ?? '#').startsWith('#')) throw new Error('refused link');
    if (name === 'value') el.value = b ?? '';
    // Sizes and places in px, and nothing but numbers. The page's rules allow no style attribute.
    else if (name === 'box') for (const k of Object.keys({ ...a, ...b })) el.style.setProperty(k, Number.isFinite(b?.[k]) ? `${b[k]}px` : '');
    // A button that turns off while it has the focus stays focusable, or the keyboard would lose its place.
    else if (name === 'disabled' && el.tagName === 'BUTTON') { const held = Boolean(b) && el === document.activeElement; el.toggleAttribute('disabled', Boolean(b) && !held); if (held) el.setAttribute('aria-disabled', 'true'); else el.removeAttribute('aria-disabled'); }
    else if (b === null || b === undefined || b === false) el.removeAttribute(name);
    else el.setAttribute(name, b === true ? '' : String(b));
  }
}

function create(v) {
  if (typeof v !== 'object') return document.createTextNode(String(v));
  const el = SVG.has(v.tag) ? document.createElementNS('http://www.w3.org/2000/svg', v.tag) : document.createElement(v.tag);
  const { value, ...rest } = v.props;
  if (v.tag === 'button') el.type = 'button'; // or any button inside a form would send it
  setProps(el, rest, {});
  patch(el, v.kids);
  if (value !== undefined) el.value = value; // a select needs its options first
  return el;
}

const same = (a, b) => (typeof a !== 'object' || typeof b !== 'object' ? typeof a !== 'object' && typeof b !== 'object' : a.tag === b.tag && a.key === b.key);

/** Closing a dialog gives the focus back to the button that opened it. It stays a moment longer, so it can slide away. */
const leaving = new Set();
function leave(el) {
  if (el.tagName !== 'DIALOG') return el.remove();
  el.close(); el.inert = true; leaving.add(el);
  el.querySelectorAll('[id]').forEach((x) => x.removeAttribute('id')); // the next one may have the same
  setTimeout(() => { leaving.delete(el); el.remove(); }, 260);
}

export function patch(parent, list) {
  const kids = clean(list);
  const old = parent.ccuKids || [];
  const free = [...old], next = [], mounted = [];
  for (const v of kids) {
    const at = free.findIndex((o) => same(o.v, v));
    const was = at < 0 ? null : free.splice(at, 1)[0];
    next.push({ v, was, el: was?.el });
  }
  free.forEach((o) => leave(o.el));
  const after = (el) => { while (el && leaving.has(el)) el = el.nextSibling; return el; };
  let spot = after(parent.firstChild);
  for (const n of next) {
    if (n.was) {
      if (typeof n.v !== 'object') { if (n.el.data !== String(n.v)) n.el.data = String(n.v); }
      else { patch(n.el, n.v.kids); setProps(n.el, n.v.props, n.was.v.props); }
    } else { n.el = create(n.v); if (n.v.props?.mount) mounted.push(n); }
    if (n.el === spot) spot = after(spot.nextSibling); else parent.insertBefore(n.el, spot);
  }
  parent.ccuKids = next.map(({ v, el }) => ({ v, el }));
  mounted.forEach((n) => queueMicrotask(() => n.el.isConnected && n.v.props.mount(n.el)));
}
