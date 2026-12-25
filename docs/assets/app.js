(function(){
  // 速读 / 完整
  var skim=document.getElementById('m-skim'), full=document.getElementById('m-full');
  if(skim&&full){
  function setMode(s){document.body.classList.toggle('skim',s);skim.setAttribute('aria-pressed',s);full.setAttribute('aria-pressed',!s);
    try{localStorage.setItem('tyd-mode',s?'skim':'full')}catch(e){}}
  skim.addEventListener('click',function(){setMode(true)});
  full.addEventListener('click',function(){setMode(false)});
  // 新版式默认完整，旧版式默认速读；读者自己选过就照他选的
  try{var saved=localStorage.getItem('tyd-mode');if(saved)setMode(saved!=='full')}catch(e){}
  }

  // 首页：最新一期之后已经过了完整的交易日，就提示还没更新
  var latest=document.body.dataset.latest, box=document.getElementById('stale');
  if(latest&&box){
    var holidays=(document.body.dataset.holidays||'').split(',');
    // 现在的美东时间。晚上 8 点以后，当天才算“该出了”
    var et=new Date(new Date().toLocaleString('en-US',{timeZone:'America/New_York'}));
    var end=new Date(et.getFullYear(),et.getMonth(),et.getDate()); if(et.getHours()<20)end.setDate(end.getDate()-1);
    var p=latest.split('-'), d=new Date(+p[0],p[1]-1,+p[2]), missed=[];
    function iso(x){return x.getFullYear()+'-'+('0'+(x.getMonth()+1)).slice(-2)+'-'+('0'+x.getDate()).slice(-2)}
    for(d.setDate(d.getDate()+1); d<=end; d.setDate(d.getDate()+1)){
      if(d.getDay()>0&&d.getDay()<6&&holidays.indexOf(iso(d))<0)missed.push((d.getMonth()+1)+' 月 '+d.getDate()+' 日');
    }
    if(missed.length){
      box.textContent='最新一期是 '+(+p[1])+' 月 '+(+p[2])+' 日的。'+missed[0]+(missed.length>1?' 起 '+missed.length+' 个交易日':'')+'的简报还没出。';
      box.hidden=false;
    }
  }

  // 名词解释：从页面底部的名词表取定义
  var defs={};
  document.querySelectorAll('.gloss div').forEach(function(d){defs[d.querySelector('dt').textContent]=d.querySelector('dd').textContent});
  var tip=document.getElementById('tip'), cur=null;
  function show(el){
    var k=el.dataset.term; if(!defs[k])return;
    tip.innerHTML='';var b=document.createElement('b');b.textContent=k;tip.appendChild(b);tip.appendChild(document.createTextNode(defs[k]));
    tip.style.display='block';
    var r=el.getBoundingClientRect(), w=tip.offsetWidth, x=r.left+window.scrollX+r.width/2-w/2;
    x=Math.max(10,Math.min(x,document.documentElement.clientWidth-w-10));
    tip.style.left=x+'px'; tip.style.top=(r.bottom+window.scrollY+8)+'px'; cur=el;
  }
  function hide(){tip.style.display='none';cur=null}
  // 能悬停的设备（鼠标）悬停即显示；触屏只认点击。两种方式分开记，免得一次点按先开后关。
  var canHover=window.matchMedia&&window.matchMedia('(hover: hover)').matches, pinned=false;
  document.querySelectorAll('.term').forEach(function(el){
    el.tabIndex=0; el.setAttribute('role','button');
    function toggle(e){e.stopPropagation();if(pinned&&cur===el){pinned=false;hide()}else{show(el);pinned=true}}
    el.addEventListener('click',toggle);
    el.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();toggle(e)}if(e.key==='Escape'){pinned=false;hide()}});
    if(canHover){
      el.addEventListener('mouseenter',function(){if(!pinned)show(el)});
      el.addEventListener('mouseleave',function(){if(!pinned)hide()});
    }
  });
  document.addEventListener('click',function(){pinned=false;hide()});

  // 目录高亮当前这一节
  var links=[].slice.call(document.querySelectorAll('.chips a'));
  if('IntersectionObserver' in window){
    var io=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){
      links.forEach(function(a){var on=a.getAttribute('href')==='#'+e.target.id;a.classList.toggle('on',on);
        if(on&&a.scrollIntoView)a.parentNode.scrollTo({left:a.offsetLeft-60,behavior:'smooth'})})}})},{rootMargin:'-30% 0px -60% 0px'});
    links.forEach(function(a){var s=document.querySelector(a.getAttribute('href'));if(s)io.observe(s)});
  }
})();
