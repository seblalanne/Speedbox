// Runs page scripts against a minimal DOM and reports every string written to innerHTML.
// stdin: {"scripts": [...], "responses": {url: json}, "driver": "js", "probe": "js", "confirm": bool}
// A response key may be "POST url"; {"__sequence": [...]} answers successive requests in turn.
// stdout: {"written": [...], "probe": value of the probe expression after the driver ran}
'use strict';
const vm = require('vm');

const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const written = [];
const requests = [];
const byId = {};
const storage = Object.assign({}, input.storage || {});
const handlers = {};
const keyHandlers = [];
const confirms = [];
const emitted = [];

function answer(url, method) {
    const key = `${method} ${url}` in input.responses ? `${method} ${url}` : url;
    const found = input.responses[key];
    if (found && found.__sequence) {
        return found.__sequence.length > 1 ? found.__sequence.shift() : found.__sequence[0];
    }
    return found || [];
}

function element(id, tag) {
    let html = '';
    const attributes = {};
    const classes = new Set();
    const node = {
        id: id || '', tag: tag || '', style: {}, value: '', checked: false, children: [],
        classList: {
            add(name) { classes.add(name); }, remove(name) { classes.delete(name); },
            contains(name) { return classes.has(name); },
            toggle(name, force) {
                const on = force === undefined ? !classes.has(name) : force;
                if (on) classes.add(name); else classes.delete(name);
                return on;
            }
        },
        focus() { context.document.activeElement = node; },
        contains(other) { return other === node; },
        querySelectorAll() { return []; },
        get innerHTML() { return html; },
        set innerHTML(value) { html = String(value); written.push(html); },
        set textContent(value) {
            html = String(value).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        },
        get textContent() { return html; },
        appendChild(child) { node.children.push(child); child.parent = node; },
        addEventListener() {},
        setAttribute(name, value) { attributes[name] = String(value); },
        getAttribute(name) { return name in attributes ? attributes[name] : ''; },
        querySelector() { return element(); }, closest() { return node; }, click() {},
        remove() {
            if (node.parent) node.parent.children = node.parent.children.filter((c) => c !== node);
        }
    };
    return node;
}

const context = {
    console, URLSearchParams,
    setTimeout() {}, setInterval() {}, clearInterval() {},
    alert() {}, confirm(question) { confirms.push(question); return input.confirm !== false; },
    location: { search: '', pathname: '/', host: 'speedbox.test:5000' },
    localStorage: {
        getItem(key) { return key in storage ? storage[key] : null; },
        setItem(key, value) { storage[key] = String(value); },
        removeItem(key) { delete storage[key]; }
    },
    // Each chart is kept with what it was given, so that a test can read what is drawn.
    charts: [],
    Chart: function (canvas, config = {}) {
        this.data = config.data;
        this.options = config.options;
        this.update = () => {};
        this.destroy = () => { this.destroyed = true; };
        context.charts.push(this);
    },
    io: () => ({ on(name, fn) { handlers[name] = fn; }, emit(name) { emitted.push(name); } }),
    emitted,
    requests, confirms,
    fetch: (url, options = {}) => {
        requests.push({ url, method: options.method || 'GET',
            headers: options.headers || {}, body: options.body || null });
        return Promise.resolve({
            ok: true, json: () => Promise.resolve(answer(url, options.method || 'GET'))
        });
    },
    document: {
        // With `ids`, an element absent from the markup is null, as in a browser.
        getElementById(id) {
            if (input.ids && !input.ids.includes(id)) return null;
            return byId[id] || (byId[id] = element(id));
        },
        createElement: (tag) => element('', tag),
        activeElement: null,
        addEventListener(name, fn) { keyHandlers.push([name, fn]); },
        querySelector() { return element(); },
        querySelectorAll() { return []; },
        documentElement: {}
    }
};
context.window = context;
context.fire = (name, data) => handlers[name](data);
context.press = (key) => keyHandlers.filter(([name]) => name === 'keydown')
    .forEach(([, fn]) => fn({ key, shiftKey: false, preventDefault() {} }));
vm.createContext(context);

const flush = () => new Promise((resolve) => setImmediate(resolve));

(async () => {
    for (const script of input.scripts) vm.runInContext(script, context);
    await flush();
    vm.runInContext(input.driver, context);
    for (let turn = 0; turn < 5; turn += 1) await flush();
    const probe = input.probe ? vm.runInContext(input.probe, context) : null;
    process.stdout.write(JSON.stringify({ written, probe }));
})();
