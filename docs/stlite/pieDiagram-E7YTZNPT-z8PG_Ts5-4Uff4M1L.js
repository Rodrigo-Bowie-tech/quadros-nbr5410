import{t as e}from"./chunk-JWPE2WC7-BUIanxE2-Df8M8bBI.js";import{M as t,N as n,T as r,V as i,a7 as a,ai as o,aj as s,am as c,an as l,b6 as u,bB as d,bO as f,bi as p,bx as m,by as h,bz as g,c as _,i as v}from"./mermaid.core-NQxTnLA8-Bf1s7SWO.js";import{i as y}from"./cynefin-OW5HDTMX--IlWkCwH-BOcs2iS3.js";import"./transform-B2AI7qp--BkoFMWHM.js";import{t as b}from"./arc-D8nzc7vl-BnTzlaQV.js";import{n as x}from"./ordinal-DkyryJlW-D_pp7sox.js";function S(e,t){return t<e?-1:t>e?1:t>=e?0:NaN}function C(e){return e}function w(){var e=C,t=S,n=null,r=i(0),a=i(f),o=i(0);function s(i){var s,c=(i=v(i)).length,l,u,d=0,p=Array(c),m=Array(c),h=+r.apply(this,arguments),g=Math.min(f,Math.max(-f,a.apply(this,arguments)-h)),_,y=Math.min(Math.abs(g)/c,o.apply(this,arguments)),b=y*(g<0?-1:1),x;for(s=0;s<c;++s)(x=m[p[s]=s]=+e(i[s],s,i))>0&&(d+=x);for(t==null?n!=null&&p.sort(function(e,t){return n(i[e],i[t])}):p.sort(function(e,n){return t(m[e],m[n])}),s=0,u=d?(g-c*b)/d:0;s<c;++s,h=_)l=p[s],x=m[l],_=h+(x>0?x*u:0)+b,m[l]={data:i[l],index:s,value:x,startAngle:h,endAngle:_,padAngle:y};return m}return s.value=function(t){return arguments.length?(e=typeof t==`function`?t:i(+t),s):e},s.sortValues=function(e){return arguments.length?(t=e,n=null,s):t},s.sort=function(e){return arguments.length?(n=e,t=null,s):n},s.startAngle=function(e){return arguments.length?(r=typeof e==`function`?e:i(+e),s):r},s.endAngle=function(e){return arguments.length?(a=typeof e==`function`?e:i(+e),s):a},s.padAngle=function(e){return arguments.length?(o=typeof e==`function`?e:i(+e),s):o},s}var T=a.pie,E={sections:new Map,showData:!1},D=E.sections,O=E.showData,k=structuredClone(T),A={getConfig:_(()=>structuredClone(k),`getConfig`),clear:_(()=>{D=new Map,O=E.showData,n()},`clear`),setDiagramTitle:d,getDiagramTitle:l,setAccTitle:g,getAccTitle:s,setAccDescription:h,getAccDescription:o,addSection:_(({label:e,value:t})=>{if(t<0)throw Error(`"${e}" has invalid value: ${t}. Negative values are not allowed in pie charts. All slice values must be >= 0.`);D.has(e)||(D.set(e,t),u.debug(`added new section: ${e}, with value: ${t}`))},`addSection`),getSections:_(()=>D,`getSections`),setShowData:_(e=>{O=e},`setShowData`),getShowData:_(()=>O,`getShowData`)},j=_((t,n)=>{e(t,n),n.setShowData(t.showData),t.sections.map(n.addSection)},`populateDb`),M={parse:_(async e=>{let t=await y(`pie`,e);u.debug(t),j(t,A)},`parse`)},N=_(e=>`
  .pieCircle{
    stroke: ${e.pieStrokeColor};
    stroke-width : ${e.pieStrokeWidth};
    opacity : ${e.pieOpacity};
  }
  .pieCircle.highlighted{
    scale: 1.05;
    opacity: 1;
  }
  .pieCircle.highlightedOnHover:hover{
    transition-duration: 250ms;
    scale: 1.05;
    opacity: 1;
  }
  .pieOuterCircle{
    stroke: ${e.pieOuterStrokeColor};
    stroke-width: ${e.pieOuterStrokeWidth};
    fill: none;
  }
  .pieTitleText {
    text-anchor: middle;
    font-size: ${e.pieTitleTextSize};
    fill: ${e.pieTitleTextColor};
    font-family: ${e.fontFamily};
  }
  .slice {
    font-family: ${e.fontFamily};
    fill: ${e.pieSectionTextColor};
    font-size:${e.pieSectionTextSize};
    // fill: white;
  }
  .legend text {
    fill: ${e.pieLegendTextColor};
    font-family: ${e.fontFamily};
    font-size: ${e.pieLegendTextSize};
  }
`,`getStyles`),P=_(e=>{let t=[...e.values()].reduce((e,t)=>e+t,0),n=[...e.entries()].map(([e,t])=>({label:e,value:t})).filter(e=>e.value/t*100>=1);return w().value(e=>e.value).sort(null)(n)},`createPieArcs`),F={parser:M,db:A,renderer:{draw:_((e,n,i,a)=>{u.debug(`rendering pie chart
`+e);let o=a.db,s=c(),l=t(o.getConfig(),s.pie),d=m(n),f=d.append(`g`);f.attr(`transform`,`translate(225,225)`);let{themeVariables:h}=s,[g]=p(h.pieOuterStrokeWidth);g??=2;let _=l.legendPosition,v=l.textPosition,y=l.donutHole>0&&l.donutHole<=.9?l.donutHole:0,S=b().innerRadius(y*185).outerRadius(185),C=b().innerRadius(185*v).outerRadius(185*v),w=f.append(`g`);w.append(`circle`).attr(`cx`,0).attr(`cy`,0).attr(`r`,185+g/2).attr(`class`,`pieOuterCircle`);let T=o.getSections(),E=P(T),D=[h.pie1,h.pie2,h.pie3,h.pie4,h.pie5,h.pie6,h.pie7,h.pie8,h.pie9,h.pie10,h.pie11,h.pie12],O=0;T.forEach(e=>{O+=e});let k=E.filter(e=>(e.data.value/O*100).toFixed(0)!==`0`),A=x(D).domain([...T.keys()]);w.selectAll(`mySlices`).data(k).enter().append(`path`).attr(`d`,S).attr(`fill`,e=>A(e.data.label)).attr(`class`,e=>{let t=`pieCircle`;return l.highlightSlice===`hover`?t+=` highlightedOnHover`:l.highlightSlice===e.data.label&&(t+=` highlighted`),t}),w.selectAll(`mySlices`).data(k).enter().append(`text`).text(e=>(e.data.value/O*100).toFixed(0)+`%`).attr(`transform`,e=>`translate(`+C.centroid(e)+`)`).style(`text-anchor`,`middle`).attr(`class`,`slice`);let j=f.append(`text`).text(o.getDiagramTitle()).attr(`x`,0).attr(`y`,-200).attr(`class`,`pieTitleText`),M=[...T.entries()].map(([e,t])=>({label:e,value:t})),N=f.selectAll(`.legend`).data(M).enter().append(`g`).attr(`class`,`legend`);N.append(`rect`).attr(`width`,18).attr(`height`,18).style(`fill`,e=>A(e.label)).style(`stroke`,e=>A(e.label)),N.append(`text`).attr(`x`,22).attr(`y`,14).text(e=>o.getShowData()?`${e.label} [${e.value}]`:e.label);let F=Math.max(...N.selectAll(`text`).nodes().map(e=>e?.getBoundingClientRect().width??0)),I=450,L=490,R=M.length*22;switch(_){case`center`:N.attr(`transform`,(e,t)=>{let n=22*M.length/2,r=-F/2-22,i=t*22-n;return`translate(`+r+`,`+i+`)`});break;case`top`:I+=R,N.attr(`transform`,(e,t)=>`translate(${-F/2-22}, ${t*22-185})`),w.attr(`transform`,()=>`translate(0, ${R+22})`);break;case`bottom`:I+=R,N.attr(`transform`,(e,t)=>{let n=-F/2-22,r=t*22- -207;return`translate(`+n+`,`+r+`)`});break;case`left`:L+=22+F,N.attr(`transform`,(e,t)=>{let n=22*M.length/2;return`translate(-207,`+(t*22-n)+`)`}),w.attr(`transform`,()=>`translate(${F+18+4}, 0)`);break;default:L+=22+F,N.attr(`transform`,(e,t)=>{let n=22*M.length/2;return`translate(216,`+(t*22-n)+`)`})}let z=j.node()?.getBoundingClientRect().width??0,B=225-z/2,V=225+z/2,H=Math.min(0,B),U=Math.max(L,V)-H;d.attr(`viewBox`,`${H} 0 ${U} ${I}`),r(d,I,U,l.useMaxWidth)},`draw`)},styles:N};export{F as diagram};
//# sourceMappingURL=pieDiagram-E7YTZNPT-z8PG_Ts5-4Uff4M1L.js.map