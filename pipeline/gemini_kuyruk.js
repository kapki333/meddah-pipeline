// Gemini web (gemini.google.com/app) görsel kuyruğu. Claude in Chrome'un javascript aracıyla sayfaya yapıştırılır.
// Kullanım:
//  1. Bu dosyayı sayfada çalıştır. window.__S içindeki yıl/dönem notunu bölüme göre düzelt.
//  2. "claude ref store" dosya girişine her referans sayfasını ayrı ayrı yükle; her yüklemeden önce window.__refAnahtar='<ad>'.
//  3. window.__plan: `python pipeline/plan_js.py bolumler/<bolum> --eksik` -> cikti/plan.js içeriğini çalıştır.
//     Karakter sayfaları ('sayfa-...') önce üretilir, referans klasörüne taşınır ve dosya girişine yüklenir.
//  4. Yeni sohbet + "Yükleme ve araçlar" -> "Görüntü oluştur" ELLE TIKLANIR (sayfa arkadayken menü açılmıyor).
//     İlk tıklama sessiz ses akışını başlatır; ses çalan sekmenin zamanlayıcıları Chrome tarafından kısılmaz.
//  5. window.__kuyruk2(['S01', ...]) ile ~10'arlı partiler; her parti için yeni sohbet. Sonuç: window.__sonuclar.
//  UYARI (2026-10-17): Stil cümlesine "No modern Turkish flag" + "Do NOT copy the background of any reference sheet" eklenince
//  Gemini her istekte "something went wrong / hard time fulfilling" hatası verdi; bu iki cümleyi kullanma.
//  İndirilenler: python pipeline/indirilenleri_tasi.py bolumler/<bolum>/gorseller
window.__dlSel = 'button[aria-label="Tam boyutlu resmi indir"]';
window.__S = "2D flat vector illustration inspired by Ottoman miniature painting, bold dark brown outlines, limited warm palette (burgundy, navy, gold, turquoise, olive, parchment cream), gold ornamental accents, subtle aged parchment texture, soft shading, no photorealism, no 3D, no text, no watermark, 16:9 widescreen. Full-bleed image filling the whole canvas, NO decorative border or frame. Banners are plain red without symbols. ";
window.__R = "Keep each character exactly as in the attached reference sheet(s) (face, hair, beard, headwear, clothing, colors). ";
window.__full = []; window.__sonuclar = [];
if (!window.__fhook) {
  const of = window.fetch;
  window.fetch = async function (...args) {
    const r = await of.apply(this, args);
    try { const url = (args[0] && args[0].url) || String(args[0]); if (/=s0-d/.test(url)) r.clone().blob().then(b => window.__full.push({ url, b })); } catch (e) {}
    return r;
  };
  window.__fhook = true;
}
window.__saveFull = (name) => {
  const x = window.__full.filter(f => f.b && f.b.type === 'image/jpeg' && f.b.size > 500000).pop();
  if (!x) return 'none';
  const a = document.createElement('a'); a.href = URL.createObjectURL(x.b); a.download = 'Gemini_Generated_Image_' + name + '.jpg';
  document.body.appendChild(a); a.click(); a.remove(); window.__full = [];
  return 'saved ' + x.b.size;
};
window.__uyu = ms => new Promise(r => setTimeout(r, ms));
window.__durBtn = () => [...document.querySelectorAll('button')].find(b => /Yanıtı durdur/i.test(b.getAttribute('aria-label') || ''));
window.__temizle = async () => {
  const ed = document.querySelector('rich-textarea .ql-editor'); ed.focus(); document.execCommand('selectAll'); document.execCommand('delete');
  [...document.querySelectorAll('button')].filter(b => /kaldır|remove/i.test(b.getAttribute('aria-label') || '')).forEach(b => b.click());
  await window.__uyu(500);
};
window.__gen2 = async (prompt) => {
  const u = window.__uyu;
  for (let i = 0; i < 90 && window.__durBtn(); i++) await u(1000);
  if (window.__durBtn()) { window.__durBtn().click(); await u(2000); }
  const start = document.querySelectorAll(window.__dlSel).length;
  const ed = document.querySelector('rich-textarea .ql-editor'); ed.focus(); document.execCommand('insertText', false, prompt); await u(800);
  const send = document.querySelector('button[aria-label*="gönder" i], button.send-button');
  if (send) send.click(); else ed.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, bubbles: true }));
  for (let i = 0; i < 240; i++) { if (document.querySelectorAll(window.__dlSel).length > start) break; await u(1000); }
  const b = [...document.querySelectorAll(window.__dlSel)];
  if (b.length > start) { await u(3000); b[b.length - 1].click(); return 'OK ' + b.length; }
  if (window.__durBtn()) { window.__durBtn().click(); await u(2000); return 'TIMEOUT'; }
  const son = [...document.querySelectorAll('model-response')].pop();
  return 'FAIL ' + (son ? son.innerText.slice(0, 120).replace(/\s+/g, ' ') : '');
};
window.__run2 = async (name, scene) => {
  const u = window.__uyu; window.__full = [];
  const g = await window.__gen2(window.__S + scene);
  if (!g.startsWith('OK')) return name + ' ' + g;
  const has = () => window.__full.some(f => f.b && f.b.type === 'image/jpeg' && f.b.size > 500000);
  for (let i = 0; i < 25; i++) { if (has()) break; await u(1000); }
  if (!has()) { const b = [...document.querySelectorAll(window.__dlSel)]; b[b.length - 1].click(); for (let i = 0; i < 25; i++) { if (has()) break; await u(1000); } }
  return name + ' ' + window.__saveFull(name);
};
window.__yapistir = (dosyalar) => {
  const ed = document.querySelector('rich-textarea .ql-editor'); const dt = new DataTransfer();
  for (const f of dosyalar) dt.items.add(f);
  ed.focus(); ed.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
};
window.__kuyruk2 = async (adlar) => {
  const u = window.__uyu; window.__iptal = false;
  for (const ad of adlar) {
    if (window.__iptal) break;
    const p = window.__plan[ad]; let r = '';
    for (let deneme = 0; deneme < 2; deneme++) {
      await window.__temizle();
      if (p.refler) { window.__yapistir(p.refler.map(k => window.__refDosya[k])); await u(4000); }
      window.__status = ad + ' running';
      try { r = await window.__run2(ad, (p.refler ? window.__R : '') + (p.ham ? '' : 'Scene: ') + p.p); } catch (e) { r = ad + ' ERR ' + e.message; }
      if (/saved/.test(r)) break;
      await u(5000);
    }
    window.__sonuclar.push(r); window.__status = r; await u(3000);
  }
  window.__sonuclar.push('KUYRUK2 BITTI');
};
window.__refDosya = window.__refDosya || {};
let ri = document.getElementById('claudeRefs');
if (!ri) {
  ri = document.createElement('input'); ri.type = 'file'; ri.id = 'claudeRefs'; ri.setAttribute('aria-label', 'claude ref store');
  ri.style.cssText = 'position:fixed;top:40px;left:0;width:120px;height:30px;z-index:99999;opacity:0.01';
  ri.addEventListener('change', () => { window.__refDosya[window.__refAnahtar] = ri.files[0]; ri.value = ''; });
  document.body.appendChild(ri);
}
window.__sesBaslat = () => {
  try {
    if (window.__ac && window.__ac.state === 'running') return;
    const ac = new AudioContext(); const o = ac.createOscillator(); const g = ac.createGain();
    o.frequency.value = 30; g.gain.value = 0.002; o.connect(g).connect(ac.destination); o.start(); window.__ac = ac;
  } catch (e) { window.__acErr = e.message; }
};
document.addEventListener('pointerdown', window.__sesBaslat, { once: true, capture: true });
'kuruldu';
