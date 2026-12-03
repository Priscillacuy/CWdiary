'use strict';
window.ReviewChat=(()=>{
  const conversations=new Map();
  const t=value=>AppI18N.t(value);
  function greeting(){return {zh:'你好，我是暖隅。你可以谈谈这次复盘，或分享现在的心情，我会认真倾听。','zh-HK':'你好，我是暖隅。你可以談談這次回顧，或分享現在的心情，我會認真聆聽。','zh-TW':'你好，我是暖隅。你可以談談這次回顧，或分享現在的心情，我會認真傾聽。',en:"Hello, I am Warm Nook. You can discuss this review or share how you are feeling. I am here to listen."}[AppI18N.language];}
  const escape=value=>String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function html(id,provider){
    if(!Number(id))return '';
    return `<section class="review-chat" data-chat-id="${Number(id)}" data-review-model="${provider==='qwen'?'qwen':'deepseek'}" aria-label="${escape(t('和暖隅聊聊'))}"><div class="chat-heading"><div><span class="plan-eyebrow">${escape(t('这一刻，也有人听你说'))}</span><h3>${escape(t('和暖隅聊聊'))}</h3></div><div class="model-picker chat-models" role="group" aria-label="${escape(t('聊天模型'))}"></div></div><p class="chat-caption">${escape(t('想聊聊这次复盘，或说说现在的心情？都可以。'))}</p><div class="chat-messages" role="log" aria-label="${escape(t('对话记录'))}" aria-live="polite" aria-relevant="additions text"></div><p class="chat-feedback" role="status"></p><form class="chat-form"><label>${escape(t('想说的话'))}<textarea name="message" rows="3" maxlength="2000" required placeholder="${escape(t('慢慢说，我在听…'))}"></textarea></label><div class="chat-actions"><span class="chat-provider-note"></span><button type="submit" class="primary">${escape(t('发送'))}</button></div></form></section>`;
  }
  function reset(){conversations.clear();}
  function mount(target,{api,user}){
    target.querySelectorAll('.review-chat').forEach(box=>{
      if(box.chatMounted)return;box.chatMounted=true;
      const uid=user()?.id,id=Number(box.dataset.chatId),key=uid+':'+id;
      if(!uid)return;
      let chat=conversations.get(key);
      if(!chat){chat={messages:[],draft:'',pending:null,busy:false,error:'',loading:true,providers:[],provider:box.dataset.reviewModel};conversations.set(key,chat);}
      chat.box=box;
      const input=box.querySelector('textarea'),form=box.querySelector('form');
      input.value=chat.draft;
      const current=()=>user()?.id===uid&&conversations.get(key)===chat;
      function paint(){
        if(!current()||!chat.box.isConnected)return;
        const view=chat.box,log=view.querySelector('.chat-messages');log.replaceChildren();
        function bubble(role,content){const item=document.createElement('div');item.className='chat-message chat-'+role;const label=document.createElement('span');label.className='chat-speaker';label.textContent=t(role==='user'?'你':'暖隅');const text=document.createElement('p');text.dataset.userContent='';text.textContent=content;item.append(label,text);log.append(item);}
        bubble('assistant',greeting());
        chat.messages.forEach(message=>bubble(message.role,message.content));
        if(chat.pending)bubble('user',chat.pending.message);
        const feedback=view.querySelector('.chat-feedback');feedback.replaceChildren();
        feedback.textContent=chat.error?t(chat.error):chat.busy?t('暖隅正在回复…'):chat.loading?t('正在读取对话…'):!chat.providers.length?t('尚未配置 AI 服务'):'';
        if(chat.error&&!chat.pending){const retry=document.createElement('button');retry.type='button';retry.className='text-button';retry.textContent=t('重新读取对话');retry.onclick=load;feedback.append(retry);}
        const picker=view.querySelector('.chat-models');
        const enabled=chat.busy||chat.loading?[]:chat.providers;
        const buttons=modelPicker(chat.provider,enabled);
        if(picker.innerHTML!==buttons)picker.innerHTML=buttons;
        view.querySelector('.chat-provider-note').textContent=t('发送后，{model} 会结合本次复盘及近期对话回复。').replace('{model}',reviewModelNames[chat.provider]);
        const button=view.querySelector('[type="submit"]');
        button.disabled=chat.busy||chat.loading||!chat.providers.includes(chat.provider);
        view.querySelector('textarea').required=!chat.pending;
        button.textContent=t(chat.busy?'正在回复…':chat.pending?'重试发送':'发送');
        view.setAttribute('aria-busy',String(chat.busy||chat.loading));
        log.scrollTop=log.scrollHeight;
      }
      async function load(){
        chat.loading=true;chat.error='';paint();
        try{const result=await api('/analyses/'+id+'/chat');if(!current())return;chat.messages=result.messages;
          chat.providers=result.providers||[];
          if(!chat.providers.includes(chat.provider)&&chat.providers.length)chat.provider=chat.providers[0];}
        catch(error){if(current())chat.error=error.message;}
        finally{if(current()){chat.loading=false;paint();}}
      }
      box.querySelector('.chat-models').onclick=event=>{
        const option=event.target.closest('button[data-model]');
        if(!option||option.disabled)return;
        chat.provider=option.dataset.model;
        paint();
        box.querySelector(`button[data-model="${chat.provider}"]`).focus();
      };
      input.oninput=()=>{chat.draft=input.value;};
      form.onsubmit=async event=>{
        event.preventDefault();if(chat.busy||chat.loading||!chat.providers.includes(chat.provider))return;
        const text=input.value.trim();
        if(!chat.pending){if(!text)return;chat.pending={message:text,request_id:crypto.randomUUID()};input.value='';chat.draft='';}
        chat.busy=true;chat.error='';paint();
        try{const result=await api('/analyses/'+id+'/chat',{method:'POST',body:{...chat.pending,provider:chat.provider}});if(!current())return;chat.messages=result.messages;chat.pending=null;}
        catch(error){if(current())chat.error=error.message;}
        finally{if(current()){chat.busy=false;paint();}}
      };
      // A retry keeps the original request ID, including after closing/reopening.
      paint();if(!chat.busy)load();
    });
  }
  return {html,mount,reset};
})();
