import{al as i}from"./index-2x73QTDv.js";/**
 * @license lucide-react v0.460.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */const f=i("Bot",[["path",{d:"M12 8V4H8",key:"hb8ula"}],["rect",{width:"16",height:"12",x:"4",y:"8",rx:"2",key:"enze0r"}],["path",{d:"M2 14h2",key:"vft8re"}],["path",{d:"M20 14h2",key:"4cs60a"}],["path",{d:"M15 13v2",key:"1xurst"}],["path",{d:"M9 13v2",key:"rq6x2g"}]]);/**
 * @license lucide-react v0.460.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */const p=i("CircleCheck",[["circle",{cx:"12",cy:"12",r:"10",key:"1mglay"}],["path",{d:"m9 12 2 2 4-4",key:"dzmm74"}]]),l="rdax:project-tab";let n=null;const c={projectId:"",tab:"",stageId:"",selectedId:""};function w(e,t){!e||!t||(n={projectId:e,tab:t},typeof window<"u"&&window.dispatchEvent(new CustomEvent(l,{detail:n})))}function y(e){if(n&&n.projectId===e){const t=n.tab;return n=null,t}return""}function I(e,t,a="",r=""){c.projectId=e,c.tab=t,c.stageId=a,c.selectedId=r}function m(e){return c.projectId===e?{tab:c.tab,stageId:c.stageId,selectedId:c.selectedId}:{tab:"",stageId:"",selectedId:""}}const d="copilot-hl",u=2e3;function g(e,t=3500){if(!e||typeof document>"u")return;const a=Date.now(),r=`[data-hl="${e.replace(/["\\]/g,"")}"]`,s=()=>{const o=document.querySelector(r);if(o){o.scrollIntoView({block:"center",behavior:"smooth"}),o.classList.add(d),window.setTimeout(()=>o.classList.remove(d),u);return}Date.now()-a<t&&window.setTimeout(s,150)};window.setTimeout(s,60)}export{f as B,p as C,l as P,w as a,m as c,g as f,I as r,y as t};
