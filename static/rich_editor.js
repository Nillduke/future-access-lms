(() => {
  const fields = [...document.querySelectorAll('textarea[name="description"], textarea[name="feedback"]')];
  if (!fields.length) return;
  const config = document.currentScript.dataset;
  if (!config.apiKey) {
    const notice = document.createElement('p'); notice.className='small muted'; notice.textContent='Rich editing is not configured. Ask the administrator to add a Tiny Cloud API key.'; fields[0].insertAdjacentElement('beforebegin',notice); return;
  }
  const script = document.createElement('script');
  script.src = `https://cdn.tiny.cloud/1/${encodeURIComponent(config.apiKey)}/tinymce/8/tinymce.min.js`;
  script.referrerPolicy = 'origin'; script.crossOrigin = 'anonymous';
  script.onload = () => {
    const premium = (config.premium || '').split(/\s+/).filter(Boolean);
    const defaultPlugins = ['advlist','autolink','lists','link','image','charmap','preview','anchor','searchreplace','visualblocks','fullscreen','insertdatetime','table','help','wordcount'];
    if (!premium.includes('advcode')) defaultPlugins.push('code');
    for (const field of fields) {
      const required = field.required; field.required = false;
      tinymce.init({target:field, height:300, menubar:true, plugins:[...defaultPlugins,...premium].join(' '),
        toolbar:'undo redo | blocks fontfamily fontsize | bold italic underline strikethrough | alignleft aligncenter alignright alignjustify | bullist numlist outdent indent | link image table | forecolor backcolor | removeformat | ' + (premium.includes('advcode')?'advcode':'code') + ' fullscreen preview',
        automatic_uploads:true,
        images_upload_handler: async blobInfo => {
          const form=new FormData();form.append('file',blobInfo.blob(),blobInfo.filename());form.append('csrf',document.querySelector('input[name="csrf"]').value);
          const result=await fetch('/admin/content-image',{method:'POST',body:form,credentials:'same-origin'});const json=await result.json();
          if (!result.ok || !json.location) throw new Error(json.error || 'Image upload failed');return json.location;
        },
        setup: editor => { editor.on('init',()=>{editor.getElement().dataset.richRequired = required ? '1':'0'}); }
      }).catch(() => { field.required=required; });
    }
    for (const form of new Set(fields.map(f=>f.form).filter(Boolean))) {
      let submitting=false;
      form.addEventListener('submit',async event=>{
        if(submitting)return;
        const editors=fields.filter(f=>f.form===form).map(f=>tinymce.get(f.id)).filter(Boolean);
        if(!editors.length)return;
        event.preventDefault();
        for(const editor of editors){
          if(editor.getElement().dataset.richRequired==='1' && !editor.getContent({format:'text'}).trim() && !editor.getContent().includes('<img')){alert('Please complete the required description.');editor.focus();return;}
        }
        try {
          for(const editor of editors){const results=await editor.uploadImages();if(results.some(result=>result.status===false))throw new Error('Image upload failed');editor.save();}
          submitting=true;form.requestSubmit(event.submitter || undefined);
        } catch (_) { alert('Could not upload an image. Please check the image and try again.'); }
      });
    }
  };
  document.head.appendChild(script);
})();
