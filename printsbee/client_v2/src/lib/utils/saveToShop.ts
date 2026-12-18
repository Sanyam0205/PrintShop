/**
 * "Save to shop": a script the owner runs on a product page they already have open. It hands the
 * page's title, picture and print profiles to the Ideas tab in the URL fragment, which never leaves
 * the browser; nothing is saved until they press Add.
 */
const collect = `const found=[];
const walk=n=>{if(!n||typeof n!=='object')return;if(!Array.isArray(n)&&(n.instances||n.designCreator||n.offers))found.push(n);else Object.values(n).forEach(walk)};
document.querySelectorAll('script[type="application/json"],script[type="application/ld+json"]').forEach(e=>{try{walk(JSON.parse(e.textContent))}catch(_){}});
const meta={};
document.querySelectorAll('meta[property],meta[name]').forEach(m=>{const k=m.getAttribute('property')||m.getAttribute('name');if(/^(og|twitter):(title|image)$/.test(k))meta[k]=m.content});
let json=JSON.stringify(found,(k,v)=>typeof v==='string'&&v.length>500?undefined:v);
if(json.length>300000)json='[]';
const to=IDEAS+'#save='+encodeURIComponent(JSON.stringify({url:location.href,page:{meta,title:document.title,json:JSON.parse(json)}}));`;

const script = (ideasPage: string) => collect.replace('IDEAS', () => JSON.stringify(ideasPage));

/** For a browser bookmark. */
export const bookmarklet = (ideasPage: string) =>
	'javascript:' + encodeURIComponent(`(()=>{${script(ideasPage)}if(!window.open(to))location.href=to})()`);

/** For the iPhone Shortcuts action "Run JavaScript on Web Page", followed by "Open URLs". */
export const shortcutScript = (ideasPage: string) => `${script(ideasPage)}\ncompletion(to);`;
