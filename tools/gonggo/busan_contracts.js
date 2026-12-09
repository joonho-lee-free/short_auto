const sleep=ms=>new Promise(r=>setTimeout(r,ms));const seen=new Map();
(async()=>{for(const k of ['홍보','SNS','영상','콘텐츠','컨텐츠','유튜브','숏폼','온라인','마케팅','뉴미디어','릴스','인플루언서','캠페인'])for(let p=1;p<=15;p++){
const h=await (await fetch(`https://www.busan.go.kr/depart/abpcontract?schCtrtkindcd=2&curPage=${p}&schKeywordB=${encodeURIComponent(k)}`,{headers:{'User-Agent':'Mozilla/5.0'}})).text();
const trs=h.split(/<tr[^>]*>/).slice(2).map(r=>r.split(/<\/tr>/)[0]).map(r=>[...r.matchAll(/<td[^>]*>([\s\S]*?)<\/td>/g)].map(x=>x[1].replace(/<[^>]+>/g,'').replace(/\s+/g,' ').trim())).filter(r=>r.length>=8);
let n=0;for(const r of trs){if(!seen.has(r[0])){seen.set(r[0],r);n++}}await sleep(200);if(!n||trs.length<10)break}
const rows=[...seen.values()].sort((a,b)=>b[3].localeCompare(a[3]));rows.forEach(r=>console.log([r[3],r[1],r[2],r[4],r[5],r[7]].join(' | ')));console.error(rows.length)})()
