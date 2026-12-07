/* Minimal Streamlit v1 custom component, no CDN or frontend dependencies. */
(() => {
  'use strict';
  const frame = document.getElementById('canvas');
  const waiting = document.getElementById('waiting');
  let editorId = null, config = null;
  const MAX_BYTES = 64 * 1024 * 1024;
  const send = (type, fields={}) => window.parent.postMessage({isStreamlitMessage:true,type,...fields}, '*');
  function sendConfig(){
    if(frame.contentWindow && editorId && config){
      frame.contentWindow.postMessage({type:'oe-canvas-config',editorId,config}, '*');
    }
  }
  frame.addEventListener('load', sendConfig);
  window.addEventListener('message', event => {
    const msg = event.data;
    if (!msg || typeof msg !== 'object') return;
    if(event.source === window.parent && msg.type === 'streamlit:render') {
      const args = msg.args || {};
      if(typeof args.editor_id !== 'string' || typeof args.editor_html !== 'string') return;
      const height = Math.max(400, Math.min(1400, Number(args.height) || 950));
      config = args.config || {};
      frame.style.height = `${height}px`;
      waiting.hidden = true;
      frame.hidden = false;
      if(editorId !== args.editor_id){
        editorId = args.editor_id;
        frame.srcdoc = args.editor_html;
      } else {
        // Upload widgets and limit changes rerun Python; do not remount the live editor.
        sendConfig();
      }
      send('streamlit:setFrameHeight',{height});
      return;
    }
    if(event.source !== frame.contentWindow || msg.editorId !== editorId) return;
    if(msg.type === 'oe-canvas-ready') { sendConfig(); return; }
    if(msg.type !== 'oe-canvas-commit') return;
    const reject = message => frame.contentWindow.postMessage({type:'oe-canvas-local-error',editorId,eventId:msg.eventId,message}, '*');
    if(!config || !config.bridgeEnabled){ reject('The integration bridge is not ready. Retry after the editor synchronizes.'); return; }
    if(typeof msg.eventId !== 'string' || typeof msg.ttl !== 'string' || !['checkpoint','integrate'].includes(msg.operation)) return;
    if(msg.operation === 'integrate' && (!config.requestId || msg.requestId !== config.requestId)){
      sendConfig();
      reject('The staged file list changed. Please retry Integrate staged files with the current list.');
      return;
    }
    if(new TextEncoder().encode(msg.ttl).length > MAX_BYTES){
      frame.contentWindow.postMessage({type:'oe-canvas-local-error',editorId,eventId:msg.eventId,message:'The edited TTL exceeds the 64 MiB transfer limit. Download the merged TTL instead.'}, '*');
      return;
    }
    send('streamlit:setComponentValue',{dataType:'json',value:{editor_id:editorId,event_id:msg.eventId,operation:msg.operation,request_id:msg.requestId||'',ttl:msg.ttl}});
    frame.contentWindow.postMessage({type:'oe-canvas-forwarded',editorId,eventId:msg.eventId}, '*');
  });
  send('streamlit:componentReady',{apiVersion:1});
  send('streamlit:setFrameHeight',{height:950});
})();
