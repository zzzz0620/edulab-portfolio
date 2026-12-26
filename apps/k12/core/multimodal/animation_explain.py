"""
animation_explain.py —— ⑥ 动画讲解（第 6 种多模态，创新点）
把抽象概念（排序算法 / 神经网络 / 机器学习训练 / 图像像素）转化为
“可交互、可逐步播放”的 SVG 讲解动画（自包含 HTML），无需任何外部资源即可演示。

注意：模板使用普通字符串 + 占位符替换，避免 JS 花括号与 f-string 冲突。
"""
from __future__ import annotations
from pathlib import Path
from html import escape

import config
from core.knowledge import k12_ai_knowledge as kb
from core import stage_engine


def _bubble_sort_html(title: str) -> str:
    seq = [7, 2, 9, 1, 5, 3]
    return """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><title>__TITLE__</title>
<style>body{font-family:sans-serif;background:#0f1220;color:#eee;text-align:center}
h2{color:#7ee0ff}.bar{display:inline-block;width:44px;margin:0 6px;background:#3b82f6;border-radius:8px 8px 0 0;position:relative;transition:all .4s}
.bar span{position:absolute;top:-24px;left:0;right:0}.active{background:#f59e0b}.done{background:#22c55e}
#log{white-space:pre-wrap;font-family:monospace;color:#9ca3af;max-width:640px;margin:14px auto;min-height:60px}
button{padding:10px 20px;border:0;border-radius:10px;background:#2563eb;color:#fff;cursor:pointer;margin:4px}
</style></head><body><h2>&#129171; __TITLE__ &#8212;&#8212; 一步一步看</h2>
<div id="stage" style="height:220px;display:flex;align-items:flex-end;justify-content:center;background:#1f2937;border-radius:16px;padding:20px"></div>
<div id="log"></div><div><button onclick="step()">&#9654; 下一步</button><button onclick="reset()">&#8635; 重新开始</button></div>
<script>
const init=[7,2,9,1,5,3];let arr=[], i=0, j=0, pass=0, s=false, finished=false;
function render(){let h=document.getElementById('stage');h.innerHTML='';
 arr.forEach((v,k)=>{let b=document.createElement('div');b.className='bar'+(s&&k===j||(pass>0&&k===j+1)?' active':'')+(k>=arr.length-pass?' done':'');b.style.height=(v*26)+'px';b.innerHTML='<span>'+v+'</span>';h.appendChild(b);});}
function step(){if(finished)return log('🎉 排序完成！');render();
 if(i<arr.length-1-pass){if(j<arr.length-1-pass){if(arr[j]>arr[j+1]){[arr[j],arr[j+1]]=[arr[j+1],arr[j]];log('比较 '+arr[j+1]+' 与 '+arr[j]+' → 交换 ✓');}else log('比较 '+arr[j]+' 与 '+arr[j+1]+' → 不用换');j++;}
 else{j=0;i++;pass++;s=true;log('第 '+pass+' 趟完成，最大数已就位 🎯');render();return;}}
 else{finished=true;log('🎉 全部排好：'+arr.join(' , '));render();return;} render();}
function reset(){arr=[...init];i=0;j=0;pass=0;s=false;finished=false;log('按【下一步】开始冒泡排序：每次比较相邻两个数，大的往后移。');render();}
function log(t){document.getElementById('log').textContent=t;}
reset();
</script></body></html>""".replace("__TITLE__", title)


def _bubble_sort_kid_html(title: str) -> str:
    """低龄版（L1/L2）：把冒泡排序讲成'数字宝宝排队'的角色化故事，纯看也能懂。"""
    return """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><title>__TITLE__</title>
<style>body{font-family:'Comic Sans MS','幼圆',sans-serif;background:#ffe9d6;color:#5b3a1e;text-align:center}
h2{color:#ff7a3d;font-size:24px}.bar{display:inline-flex;align-items:flex-end;justify-content:center;width:56px;height:170px;margin:0 5px;background:#ffb74d;border-radius:16px;position:relative;transition:all .5s;box-shadow:0 4px 0 #e08c2e}
.bar span{position:absolute;top:-30px;left:0;right:0;font-size:30px;color:#ff7a3d;font-weight:700}
.bar .face{position:absolute;top:10px;font-size:26px}.active{background:#ff7043;box-shadow:0 4px 0 #d84315}.done{background:#66bb6a;box-shadow:0 4px 0 #388e3c}
#stage{display:flex;align-items:flex-end;justify-content:center;background:#fff8f0;border-radius:20px;padding:30px;height:230px;border:3px dashed #ffd0a8}
#log{white-space:pre-wrap;font-family:'幼圆',sans-serif;color:#a0562e;font-size:19px;max-width:620px;margin:14px auto;min-height:66px;line-height:1.6}
button{padding:13px 26px;border:0;border-radius:14px;background:#ff7a3d;color:#fff;font-size:18px;cursor:pointer;margin:6px;font-family:'幼圆'}
.speak{background:#ffa726;font-size:14px}
</style></head><body><h2>&#128075; __TITLE__</h2>
<p style="font-size:17px">&#129303; 泡泡老师讲：<b>6 个数字宝宝要按从小到大排队</b>，大的往右走，走到最右就&#8220;坐好&#8221;啦！</p>
<div id="stage"></div>
<div id="log">按【听泡泡老师讲】一步一步看&#128064;</div>
<div><button onclick="step()">&#9654; 听泡泡老师讲</button><button onclick="reset()">&#8635; 重新开始</button></div>
<script>
const init=[7,2,9,1,5,3];let arr=[], i=0, j=0, pass=0, s=false, finished=false;
const faces=['&#128512;','&#128578;','&#128579;','&#128580;','&#128522;','&#128513;'];
function render(){let h=document.getElementById('stage');h.innerHTML='';
 arr.forEach((v,k)=>{let b=document.createElement('div');b.className='bar'+(s&&k===j||(pass>0&&k===j+1)?' active':'')+(k>=arr.length-pass?' done':'');
  b.style.height=(v*20)+'px';b.innerHTML='<span>'+v+'</span><div class="face">'+faces[k%faces.length]+'</div>';h.appendChild(b);});}
function step(){if(finished){document.getElementById('log').textContent='&#127881; 太棒啦！数字宝宝从小到大排好了：'+arr.join('、')+' &#127881;';return;}render();
 if(i<arr.length-1-pass){if(j<arr.length-1-pass){
   if(arr[j]>arr[j+1]){[arr[j],arr[j+1]]=[arr[j+1],arr[j]];document.getElementById('log').textContent='第'+(pass+1)+'趟：泡泡老师看了看，第'+(j+1)+'个'+(arr[j+1])+'宝宝比第'+(j+2)+'个'+arr[j]+'宝宝大，它们&#8596;换了个位置！大的往右走了一步&#128075;';}
   else{document.getElementById('log').textContent='第'+(pass+1)+'趟：这两个宝宝大小刚刚好，不用换，继续往前走&#128075;';}j++;}
  else{j=0;i++;pass++;s=true;document.getElementById('log').textContent='&#127881; 第'+pass+'趟走完！最大的'+arr[arr.length-pass]+'宝宝走到最右边，坐好啦（变绿）&#128517;';render();return;}}
 else{finished=true;document.getElementById('log').textContent='&#127881; 排好啦！从左到右：'+arr.join('、')+' —— 这就是排序，电脑帮人把东西排整齐的本领！';render();return;} render();}
function reset(){arr=[...init];i=0;j=0;pass=0;s=false;finished=false;document.getElementById('log').textContent='按【听泡泡老师讲】一步一步看&#128064;';render();}
reset();
</script></body></html>""".replace("__TITLE__", title)


def _nn_html(title: str) -> str:
    return """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><title>__TITLE__</title>
<style>body{font-family:sans-serif;background:#0f1220;color:#eee;text-align:center}
h2{color:#a78bfa}.node{fill:#3b82f6;stroke:#a78bfa;transition:all .5s}.lit{fill:#fbbf24}
.edge{stroke:#334155;stroke-width:2;transition:stroke .4s}.litE{stroke:#fbbf24}
button{padding:10px 20px;border:0;border-radius:10px;background:#6d28d9;color:#fff;cursor:pointer;margin:4px}
#status{color:#c4b5fd;min-height:24px}
</style></head><body><h2>&#129504; __TITLE__</h2><div id="status">信息从输入层，一层一层向前传递</div>
<svg id="svg" width="640" height="360" style="background:#1f2937;border-radius:16px"></svg>
<div><button onclick="fire()">&#9654; 看一次前向传播</button></div>
<script>
const L=[[3,2],[2,2],[3,2]];const xs=[120,320,520];let edges=[], nodes=[];
function build(){let svg=document.getElementById('svg');svg.innerHTML='';nodes=[];edges=[];let cy=[];
 for(let li=0;li<3;li++){let arr=[];for(let k=0;k<L[li][0];k++){let y=80+k*(200/(L[li][0]-1));arr.push({x:xs[li],y});
  let n=document.createElementNS('http://www.w3.org/2000/svg','circle');n.setAttribute('cx',xs[li]);n.setAttribute('cy',y);n.setAttribute('r',22);n.setAttribute('class','node');n.id='n'+li+'_'+k;svg.appendChild(n);nodes.push(n);}cy.push(arr);}
 for(let li=0;li<2;li++)for(let a=0;a<L[li][0];a++)for(let b=0;b<L[li+1][0];b++){let e=document.createElementNS('http://www.w3.org/2000/svg','line');
  e.setAttribute('x1',cy[li][a].x);e.setAttribute('y1',cy[li][a].y);e.setAttribute('x2',cy[li+1][b].x);e.setAttribute('y2',cy[li+1][b].y);e.setAttribute('class','edge');e.id='e'+li+'_'+a+'_'+b;svg.insertBefore(e,svg.firstChild);edges.push(e);}}}
function fire(){build();let t=0;[[0,0],[0,1],[1,0],[1,1],[2,0],[2,1],[2,2]].forEach((c)=>{setTimeout(()=>{
  let n=document.getElementById('n'+c[0]+'_'+c[1]);n.setAttribute('class','node lit');
  edges.forEach((e)=>{if(e.id.indexOf('e'+c[0])===0){e.setAttribute('class','edge litE');setTimeout(function(){e.setAttribute('class','edge');},300);}});
  document.getElementById('status').textContent=['输入层收到信号…','隐藏层加权求和、激活…','输出层得出结果！'][c[0]];
 },t);t+=450;});}
build();
</script></body></html>""".replace("__TITLE__", title)


def _loss_html(title: str) -> str:
    return """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><title>__TITLE__</title>
<style>body{font-family:sans-serif;background:#0f1220;color:#eee;text-align:center}
h2{color:#34d399}svg{background:#1f2937;border-radius:16px}
button{padding:10px 20px;border:0;border-radius:10px;background:#059669;color:#fff;cursor:pointer;margin:4px}
#status{color:#6ee7b7;min-height:24px}
</style></head><body><h2>&#128201; __TITLE__ &#8212;&#8212; 训练过程</h2><div id="status">随着训练轮数增加，误差（损失）越来越小</div>
<svg id="svg" width="640" height="300"></svg><div><button onclick="train()">&#9654; 开始训练</button></div>
<script>
const svg=document.getElementById('svg');let pts=[];
function draw(n){svg.innerHTML='';let g='';for(let i=0;i<n;i++){let x=40+i*560/30,y=250-pts[i]*180;
 g+=(i?'L':'M')+x+','+y;let c=document.createElementNS('http://www.w3.org/2000/svg','circle');c.setAttribute('cx',x);c.setAttribute('cy',y);c.setAttribute('r',3);c.setAttribute('fill','#34d399');svg.appendChild(c);}
 let path=document.createElementNS('http://www.w3.org/2000/svg','path');path.setAttribute('d',g);path.setAttribute('stroke','#34d399');path.setAttribute('stroke-width',2);path.setAttribute('fill','none');svg.insertBefore(path,svg.firstChild);
 document.getElementById('status').textContent='训练第 '+n+' 轮，损失 ≈ '+pts[n-1].toFixed(2);}
function train(){pts=[];for(let i=1;i<=30;i++){pts.push(2.0*Math.exp(-i*0.13)+0.06+Math.random()*0.08);}let k=0;
 let iv=setInterval(function(){k++;draw(k);if(k>=30)clearInterval(iv);},150);}
draw(1);
</script></body></html>""".replace("__TITLE__", title)


def _pixel_html(title: str) -> str:
    import random
    cells = []
    for _ in range(12 * 16):
        r, g, b = random.randint(0, 255), random.randint(0, 255), random.randint(0, 255)
        cells.append(f'<div style="background:rgb({r},{g},{b})"></div>')
    grid = "".join(cells)
    return ("<!DOCTYPE html><html lang=\"zh\"><head><meta charset=\"utf-8\"><title>" + title + "</title>\n"
            "<style>body{font-family:sans-serif;background:#0f1220;color:#eee;text-align:center}\n"
            "h2{color:#38bdf8}.grid{display:grid;grid-template-columns:repeat(16,20px);gap:1px;justify-content:center;background:#1f2937;border-radius:16px;padding:16px;width:fit-content;margin:0 auto}\n"
            ".grid div{width:20px;height:20px;border-radius:2px}\n"
            "button{padding:10px 20px;border:0;border-radius:10px;background:#0284c7;color:#fff;cursor:pointer;margin:4px}\n"
            "</style></head><body><h2>&#128269; " + title + "</h2>"
            "<p>图片在电脑里，就是这样一个一个带颜色数字的小格子（像素）。</p>"
            "<div class=\"grid\">" + grid + "</div>"
            "<div><button onclick=\"location.reload()\">&#9654; 换个角度看像素</button></div></body></html>")


def _generic_html(title: str, summary: str) -> str:
    """通用兜底动画：标题卡片 + 知识要点逐条点亮。任何模块都能生成动画。"""
    points = [s.strip() for s in summary.replace("。", "\n").split("\n") if s.strip()][:4]
    items = "".join(f"<div class='pt'>{i + 1}. {p}</div>" for i, p in enumerate(points))
    return ("<!DOCTYPE html><html lang=\"zh\"><head><meta charset=\"utf-8\"><title>" + title + "</title>\n"
            "<style>body{font-family:sans-serif;background:#0f1220;color:#eee;text-align:center}\n"
            "h2{color:#22d3ee}svg{background:#1f2937;border-radius:16px;margin-top:8px}\n"
            "button{padding:10px 20px;border:0;border-radius:10px;background:#0e7490;color:#fff;cursor:pointer;margin:10px 4px}\n"
            ".pt{opacity:0;transform:translateY(10px);transition:.6s;font-size:16px;margin:8px auto;background:#111827;border-radius:10px;padding:11px;max-width:560px}\n"
            ".pt.on{opacity:1;transform:none}\n"
            "</style></head><body><h2>&#128640; " + title + "</h2>"
            "<svg width=\"360\" height=\"160\"><circle cx=\"180\" cy=\"80\" r=\"14\" fill=\"#0ea5e9\">"
            "<animate attributeName=\"r\" values=\"14;30;14\" dur=\"2s\" repeatCount=\"indefinite\"/></circle>"
            "<text x=\"180\" y=\"86\" text-anchor=\"middle\" fill=\"#fff\" font-size=\"14\">AI</text></svg>"
            "<div>" + items + "</div><button onclick=\"play()\">&#9654; 逐条讲解</button>"
            "<script>function play(){var a=document.querySelectorAll('.pt');"
            "a.forEach(function(e,i){setTimeout(function(){e.classList.add('on');},i*900);});}</script>"
            "</body></html>")


def _ai_check_html(title: str) -> str:
    """专属：认识人工智能 —— AI 判定小测试（点一个物品，判断它会不会'自己判断'）。"""
    return """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><title>__TITLE__</title>
<style>body{font-family:sans-serif;background:#0f1220;color:#eee;text-align:center}
h2{color:#22d3ee}.card{display:inline-block;margin:8px;padding:16px;border-radius:14px;background:#1f2937;cursor:pointer;width:150px;transition:.2s;border:2px solid #374151}
.card:hover{transform:translateY(-3px)}.card.on{background:#16a34a;border-color:#22c55e}.card.no{background:#7f1d1d;border-color:#ef4444}
.emo{font-size:34px}#log{min-height:26px;color:#cbd5e1;margin:12px auto;font-size:15px}
button{padding:10px 20px;border:0;border-radius:10px;background:#0e7490;color:#fff;cursor:pointer}</style>
</head><body><h2>&#129302; __TITLE__ &#8212;&#8212; 谁是 AI？</h2>
<div id="log">点击下面每个东西，判断它会不会&#8216;自己动脑筋判断&#8217;？</div>
<div id="stage"></div><div><button onclick="reset()">&#8635; 重新开始</button></div>
<script>
const items=[{e:'&#128121;',n:'扫地机器人',ai:1,c:'会自己躲开沙发，是会&#8216;判断&#8217;的AI'},{e:'&#128276;',n:'普通闹钟',ai:0,c:'只会定时响，不会自己判断'},{e:'&#128247;',n:'人脸识别门',ai:1,c:'能认出你的脸，是会判断的AI'},{e:'&#128072;',n:'布娃娃',ai:0,c:'不会自己做事，不是AI'},{e:'&#129302;',n:'智能音箱',ai:1,c:'能听懂你的话，是会判断的AI'}];
let done=0;
function render(){let h='';items.forEach((it,i)=>{h+='<div class="card" onclick="pick('+i+',this)"><div class="emo">'+it.e+'</div><div>'+it.n+'</div></div>';});
document.getElementById('stage').innerHTML=h;}
function pick(i,el){if(el.classList.contains('on')||el.classList.contains('no'))return;
const it=items[i];if(it.ai){el.classList.add('on');document.getElementById('log').textContent='&#10004; '+it.n+'：'+it.c+'  → 是 AI！';}
else{el.classList.add('no');document.getElementById('log').textContent='&#10060; '+it.n+'：'+it.c+'  → 不是 AI';}
done++;if(done===items.length)document.getElementById('log').textContent+='  🎉 你都会判断了！';}
function reset(){document.querySelectorAll('.card').forEach(c=>c.classList.remove('on','no'));done=0;document.getElementById('log').textContent='点击下面每个东西，判断它会不会&#8216;自己动脑筋判断&#8217;？';}
render();
</script></body></html>""".replace("__TITLE__", title)


def _features_html(title: str) -> str:
    """专属：数据与特征 —— 猫狗分类散点图，逐步加样本形成分界线。"""
    return """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><title>__TITLE__</title>
<style>body{font-family:sans-serif;background:#0f1220;color:#eee;text-align:center}
h2{color:#38bdf8}svg{background:#1f2937;border-radius:16px}
button{padding:10px 20px;border:0;border-radius:10px;background:#0284c7;color:#fff;cursor:pointer}
#log{color:#cbd5e1;min-height:24px;margin-top:8px;font-size:15px}
</style></head><body><h2>&#128040;&#128036; __TITLE__ &#8212;&#8212; 用特征区分猫和狗</h2>
<svg id="svg" width="560" height="360"></svg>
<div id="log">一个样本有两个&#8216;特征&#8217;：耳朵（尖/圆）和体型（小/大）。点&#8216;加样本&#8217;，机器靠这些特征学会分类。</div>
<div><button onclick="add()">&#10133; 加一个样本</button><button onclick="reset()">&#8635; 重新开始</button></div>
<script>
const svg=document.getElementById('svg');let pts=[];let mx=80,my=270,right=500,bottom=300;
function coord(ear,size){return {x:mx+(right-mx)*ear,y:my-(my-bottom)*size};}
function draw(){svg.innerHTML='';
['尖耳朵','圆耳朵'].forEach((t,i)=>{let tx=svg.createTextNode?null:null;});
const lab=['耳朵尖','耳朵圆'];for(let i=0;i<2;i++){let t=document.createElementNS('http://www.w3.org/2000/svg','text');t.setAttribute('x',mx+(right-mx)*i-20);t.setAttribute('y',330);t.setAttribute('fill','#94a3b8');t.setAttribute('font-size',12);t.textContent=lab[i];svg.appendChild(t);}
['体型小','体型大'].forEach((t,i)=>{let t2=document.createElementNS('http://www.w3.org/2000/svg','text');t2.setAttribute('x',520);t2.setAttribute('y',my-(my-bottom)*i+5);t2.setAttribute('fill','#94a3b8');t2.setAttribute('font-size',12);t2.textContent=t;svg.appendChild(t2);});
pts.forEach(p=>{let c=document.createElementNS('http://www.w3.org/2000/svg','circle');
c.setAttribute('cx',p.x);c.setAttribute('cy',p.y);c.setAttribute('r',8);c.setAttribute('fill',p.cat?'#ef4444':'#3b82f6');
svg.appendChild(c);});}
const samples=[[0,0,'cat'],[1,1,'dog'],[0.2,0.15,'cat'],[0.9,0.85,'dog'],[0.1,0.3,'cat'],[1,0.7,'dog']];
let idx=0;
function add(){if(idx>=samples.length){document.getElementById('log').textContent='样本够了！红色=猫（尖耳/小），蓝色=狗（圆耳/大）。特征不同 → 机器就能分类。';return;}
const s=samples[idx];const c=coord(s[0],s[1]);pts.push({x:c.x,y:c.y,cat:s[2]==='cat'});
idx++;draw();
document.getElementById('log').textContent='第 '+idx+' 个样本：'+(s[2]==='cat'?'&#128049; 猫':'&#128021; 狗')+' → 红点/蓝点。每个样本就是一组&#8216;特征&#8217;。';}
function reset(){pts=[];idx=0;draw();document.getElementById('log').textContent='一个样本有两个&#8216;特征&#8217;：耳朵（尖/圆）和体型（小/大）。点&#8216;加样本&#8217;，机器靠这些特征学会分类。';}
reset();
</script></body></html>""".replace("__TITLE__", title)


def _nlp_html(title: str) -> str:
    """专属：自然语言处理 —— 分词 + 词频统计动画。"""
    return """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><title>__TITLE__</title>
<style>body{font-family:sans-serif;background:#0f1220;color:#eee;text-align:center}
h2{color:#a78bfa}#sent{font-size:20px;min-height:30px;margin:10px}
.w{display:inline-block;padding:6px 10px;margin:3px;background:#1f2937;border-radius:8px;cursor:pointer;transition:.3s}
.w.on{background:#7c3aed;color:#fff}#count{display:flex;gap:14px;justify-content:center;flex-wrap:wrap;margin-top:10px}
.freq{background:#111827;border-radius:10px;padding:8px 12px;min-width:70px}#log{color:#cbd5e1;min-height:22px;margin-top:8px}
button{padding:10px 20px;border:0;border-radius:10px;background:#6d28d9;color:#fff;cursor:pointer}
</style></head><body><h2>&#128172; __TITLE__ &#8212;&#8212; 机器怎么&#8216;读&#8217;一句话</h2>
<div id="log">机器读语言的第一步：把一句话拆成一个个词（分词）。</div>
<div id="sent"></div><div id="count"></div>
<div><button onclick="tokenize()">&#9654; 开始分词</button><button onclick="reset()">&#8635; 重新开始</button></div>
<script>
const words=['我','爱','学','习','人','工','智','能'];
let on=0;
function render(){let h='';words.forEach((w,i)=>{h+='<span class="w" id="w'+i+'">'+w+'</span>';});
document.getElementById('sent').innerHTML=h;}
function tokenize(){if(on>=words.length){document.getElementById('log').textContent='拆好了！机器把一句话变成一个个&#8216;词&#8217;，再数谁出现得多，就能理解大意。';return;}
const el=document.getElementById('w'+on);el.classList.add('on');
const pairs={};words.slice(0,on+1).forEach(w=>{pairs[w]=(pairs[w]||0)+1;});
let c='';for(const k in pairs){c+='<div class="freq"><b>'+k+'</b><br>出现 '+pairs[k]+' 次</div>';}
document.getElementById('count').innerHTML=c;on++;
document.getElementById('log').textContent='拆到第 '+on+' 个字，右边在实时统计&#8216;词频&#8217;。';
setTimeout(tokenize,450);}
function reset(){on=0;render();document.getElementById('count').innerHTML='';document.getElementById('log').textContent='机器读语言的第一步：把一句话拆成一个个词（分词）。';}
render();
</script></body></html>""".replace("__TITLE__", title)


def _gen_html(title: str) -> str:
    """专属：生成式AI —— 提示词→大模型→逐字生成的打字机动画。"""
    return """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><title>__TITLE__</title>
<style>body{font-family:sans-serif;background:#0f1220;color:#eee;text-align:center}
h2{color:#f472b6}.box{background:#1f2937;border-radius:14px;padding:14px;margin:8px auto;max-width:620px;text-align:left;font-size:16px;line-height:1.7;min-height:40px}
.lab{color:#f9a8d4;font-weight:700;margin-bottom:6px}
.out{color:#d8b4fe}#cur{display:inline-block;width:10px;background:#f472b6;animation:bl 1s infinite}@keyframes bl{50%{opacity:0}}
button{padding:10px 20px;border:0;border-radius:10px;background:#be185d;color:#fff;cursor:pointer}
#log{color:#cbd5e1;min-height:22px;margin-top:8px}
</style></head><body><h2>&#127912; __TITLE__ &#8212;&#8212; 一句提示词 &#8594; 一篇内容</h2>
<div class="box"><div class="lab">&#128221; 你给的提示词</div><div>请用一句话介绍什么是人工智能</div></div>
<div class="box"><div class="lab">&#129504; 大模型在&#8220;生成&#8221;</div><div class="out" id="out"></div></div>
<div id="log"></div><div><button onclick="gen()">&#9654; 开始生成</button></div>
<script>
const full='人工智能是让机器像人一样学习和思考的科学，它会听懂、看懂，还能自己写文章。';
let i=0,typing=false;
function gen(){if(typing)return;typing=true;const o=document.getElementById('out');o.innerHTML='<span id="cur"></span>';
const iv=setInterval(function(){i++;o.innerHTML=full.slice(0,i)+'<span id="cur"></span>';
document.getElementById('log').textContent='大模型一个词一个词地&#8220;预测&#8221;下一个最合适的字，就生成了一段新内容。';
if(i>=full.length){clearInterval(iv);typing=false;document.getElementById('log').textContent='生成完成！这就是&#8216;生成式AI&#8217;：不是查答案，而是逐字&#8216;创作&#8217;。';}},90);}
</script></body></html>""".replace("__TITLE__", title)


def _ethics_html(title: str) -> str:
    """专属：AI伦理 —— 伦理判断题翻卡。"""
    return """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><title>__TITLE__</title>
<style>body{font-family:sans-serif;background:#0f1220;color:#eee;text-align:center}
h2{color:#fbbf24}.qcard{display:inline-block;margin:8px;width:200px;min-height:120px;padding:14px;border-radius:14px;background:#1f2937;cursor:pointer;vertical-align:top;transition:.2s;border:2px solid #374151;text-align:left;font-size:14px}
.qcard.ok{border-color:#22c55e;background:#14532d}.qcard.no{border-color:#ef4444;background:#7f1d1d}
#log{min-height:24px;color:#cbd5e1;margin-top:10px;font-size:15px}
button{padding:10px 20px;border:0;border-radius:10px;background:#b45309;color:#fff;cursor:pointer}
</style></head><body><h2>&#9878; __TITLE__ &#8212;&#8212; 这样用 AI，对吗？</h2>
<div id="log">点开每张卡，判断这个做法是否&#8216;合规&#8217;。</div>
<div id="stage"></div><div><button onclick="reset()">&#8635; 重新开始</button></div>
<script>
const items=[{q:'拿同学的隐私照片喂给AI',ok:0,r:'泄露隐私，不合规'},{q:'把AI的答案当成自己的作业直接交',ok:0,r:'不诚信，不合规'},{q:'用AI查资料，但自己思考并写明来源',ok:1,r:'诚实引用，合规'},{q:'用AI写一篇作文但说是AI写的',ok:1,r:'如实说明，合规'}];
function render(){let h='';items.forEach((it,i)=>{h+='<div class="qcard" onclick="pick('+i+',this)"><b>&#128273; 做法</b><br>'+it.q+'</div>';});
document.getElementById('stage').innerHTML=h;}
function pick(i,el){if(el.classList.contains('ok')||el.classList.contains('no'))return;
const it=items[i];el.classList.add(it.ok?'ok':'no');document.getElementById('log').textContent=(it.ok?'&#10004; 合规：':'&#10060; 不合规：')+it.r;}
function reset(){document.querySelectorAll('.qcard').forEach(c=>c.classList.remove('ok','no'));document.getElementById('log').textContent='点开每张卡，判断这个做法是否&#8216;合规&#8217;。';}
render();
</script></body></html>""".replace("__TITLE__", title)


def _code_html(title: str) -> str:
    """专属：编程入门 —— 代码逐行执行 + 变量变化追踪。"""
    return """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><title>__TITLE__</title>
<style>body{font-family:sans-serif;background:#0f1220;color:#eee;text-align:center}
h2{color:#34d399}pre{text-align:left;background:#1f2937;border-radius:12px;padding:14px;font-size:15px;line-height:1.9;max-width:560px;margin:10px auto}
.line{color:#e2e8f0}.line.cur{background:#14532d;color:#fff;border-radius:6px}
#vars{background:#111827;border-radius:12px;padding:12px;max-width:520px;margin:10px auto;min-height:50px;font-family:monospace;text-align:left}
#log{color:#6ee7b7;min-height:22px;margin-top:8px}
button{padding:10px 20px;border:0;border-radius:10px;background:#059669;color:#fff;cursor:pointer}
</style></head><body><h2>&#128187; __TITLE__ &#8212;&#8212; 一行一行看程序</h2>
<pre id="code"></pre><div id="vars"></div><div id="log"></div>
<div><button onclick="run()">&#9654; 执行下一步</button><button onclick="reset()">&#8635; 重新开始</button></div>
<script>
const lines=['x = 3','y = x + 2','print(&#8216;答案是&#8217;, y)'];
let step=0,env={};
function drawCode(){document.getElementById('code').innerHTML=lines.map((l,i)=>'<div class="line'+(i===step?' cur':'')+'">'+l+'</div>').join('');}
function run(){if(step>=lines.length){document.getElementById('log').textContent='&#10003; 程序执行完啦！一行一行读代码，机器才知道每一步做什么。';return;}
const l=lines[step];
if(step===0)env.x=3;
else if(step===1)env.y=env.x+2;
let vs='';for(const k in env){vs+='<div>'+(k+' = '+env[k])+'</div>';}
document.getElementById('vars').innerHTML=vs||'<div style="color:#64748b">（还没有变量）</div>';
document.getElementById('log').textContent='执行第 '+(step+1)+' 行：'+l.replace(/<[^>]+>/g,'');
step++;drawCode();}
function reset(){step=0;env={};drawCode();document.getElementById('vars').innerHTML='<div style="color:#64748b">（还没有变量）</div>';document.getElementById('log').textContent='点&#8216;执行下一步&#8217;，看看每个变量怎么变。';}
reset();
</script></body></html>""".replace("__TITLE__", title)


_ANIMATIONS = {
    "sorting_algorithm": _bubble_sort_html,
    "neural_network": _nn_html,
    "how_machine_learns": _loss_html,
    "computer_vision": _pixel_html,
    "what_is_ai": _ai_check_html,
    "data_and_features": _features_html,
    "nlp": _nlp_html,
    "generative_ai": _gen_html,
    "ai_ethics": _ethics_html,
    "programming": _code_html,
}


def generate_animation(module_id: str, stage: str, out_dir=None) -> dict:
    m = kb.get_module(module_id)
    prof = stage_engine.stage_profile(stage)
    out_dir = Path(out_dir or config.OUTPUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    filename = f"动画_{m['title']}_{prof['name']}.html"
    path = out_dir / filename
    # 低龄版旗舰：L1/L2 的排序算法用"数字宝宝排队"角色化讲故事动画（学段差异做到内容层）
    if module_id == "sorting_algorithm" and stage in ("L1", "L2"):
        fn = _bubble_sort_kid_html
    else:
        fn = _ANIMATIONS.get(module_id, _generic_html)
    if fn is _generic_html:
        html = fn(m["title"], m.get("summary", ""))
    else:
        html = fn(m["title"])
    # 注入“用小朋友/该学段的话讲它在讲什么”的旁白条
    content = kb.get_stage_content(module_id, stage)
    sub = content["讲解"] if content else m.get("summary", "")
    bar = ("<div style=\"max-width:640px;margin:12px auto 4px;background:rgba(255,255,255,.08);"
           "border-radius:12px;padding:11px 15px;color:#dbeafe;font-size:15px;line-height:1.7;text-align:left\">"
           "&#128172; 这里在讲：{}</div>").format(escape(sub))
    if "<body>" in html:
        html = html.replace("<body>", "<body>" + bar, 1)
    path.write_text(html, encoding="utf-8")
    return {"type": "animation", "path": str(path), "filename": filename,
            "title": m["title"], "stage_name": prof["name"]}


def animation_supported(module_id: str) -> bool:
    return True  # 所有模块都有（专属或通用兜底）
