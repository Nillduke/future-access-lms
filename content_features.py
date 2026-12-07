"""Server-side image storage and sanitized course editor content."""
import io, os, re, secrets
from pathlib import Path
from PIL import Image, UnidentifiedImageError
import bleach
from bleach.css_sanitizer import CSSSanitizer
from flask import abort, current_app, jsonify, request, send_file, render_template, redirect, url_for, flash
from markupsafe import Markup

ROOT=Path(__file__).resolve().parent / 'content_uploads'
TAGS=['p','br','strong','b','em','i','u','s','ul','ol','li','h1','h2','h3','h4','blockquote','pre','code','a','img','table','thead','tbody','tr','th','td','span','div','hr','sub','sup']
CSS=CSSSanitizer(allowed_css_properties=['color','background-color','text-align','font-weight','font-style','text-decoration','width','height','border','border-color','border-width','border-style','vertical-align'])
def attr(tag,name,value):
    if name=='style': return True
    if tag=='a' and name=='href': return value.startswith(('https://','http://','mailto:','/')) and not value.startswith('//')
    if tag=='img' and name=='src': return bool(re.fullmatch(r'/media/content/[a-f0-9]{48}\.jpg',value))
    return name in ('alt','title','colspan','rowspan','width','height')
def clean_html(value):
    return bleach.clean(value or '',tags=TAGS,attributes=attr,protocols=['https','http','mailto'],strip=True,css_sanitizer=CSS)
def init_content_tables(db,mysql):
    pk='INT' if mysql else 'INTEGER'
    db.execute(f'CREATE TABLE IF NOT EXISTS course_media (course_id {pk} PRIMARY KEY, filename VARCHAR(52) NOT NULL, FOREIGN KEY(course_id) REFERENCES courses(id))')
    db.execute(f"CREATE TABLE IF NOT EXISTS editor_settings (id {pk} PRIMARY KEY, api_key VARCHAR(100) NOT NULL, premium_plugins VARCHAR(1000) NOT NULL)")
    db.commit()
def save_image(upload):
    if not upload or not upload.filename: raise ValueError('Please select an image.')
    raw=upload.stream.read(4*1024*1024+1)
    if not raw or len(raw)>4*1024*1024: raise ValueError('Choose an image of 4 MB or less.')
    try:
        with Image.open(io.BytesIO(raw)) as source:
            if source.format not in ('JPEG','PNG','WEBP') or source.width*source.height>16000000: raise ValueError('Choose a valid JPG, PNG or WebP image.')
            source.thumbnail((1800,1800)); img=source.convert('RGB'); out=io.BytesIO(); img.save(out,'JPEG',quality=88,optimize=True)
    except (UnidentifiedImageError,OSError,Image.DecompressionBombError): raise ValueError('Choose a valid JPG, PNG or WebP image.')
    ROOT.mkdir(mode=0o700,exist_ok=True);name=secrets.token_hex(24)+'.jpg'
    with (ROOT/name).open('xb') as f: f.write(out.getvalue())
    return name

PREMIUM_PLUGINS = ('advcode','advtable','powerpaste','editimage','checklist','tableofcontents','casechange','advtemplate','tinymcespellchecker','a11ychecker','formatpainter','permanentpen')

def register_content(app, db, login_required, teacher_required, admin_required):
    @app.template_filter('richtext')
    def richtext(value): return Markup(clean_html(value))
    @app.context_processor
    def editor_config():
        row=db().execute('SELECT api_key,premium_plugins FROM editor_settings WHERE id=1').fetchone()
        key=row['api_key'] if row else os.environ.get('TINYMCE_API_KEY','')
        premium=row['premium_plugins'] if row else os.environ.get('TINYMCE_PREMIUM_PLUGINS','')
        if not re.fullmatch('[A-Za-z0-9_-]{1,100}',key): key=''
        premium=' '.join(word for word in premium.split() if word in PREMIUM_PLUGINS)
        return dict(tinymce_api_key=key,tinymce_premium_plugins=premium)
    @app.route('/admin/editor-settings',methods=['GET','POST'])
    @admin_required
    def editor_settings():
        if request.method=='POST':
            key=request.form.get('api_key','').strip()
            plugins=[p for p in request.form.getlist('plugins') if p in PREMIUM_PLUGINS]
            if key and not re.fullmatch('[A-Za-z0-9_-]{1,100}',key): flash('Enter a valid Tiny Cloud API key.','error')
            elif not key and plugins: flash('Enter a Tiny Cloud API key before enabling premium plugins.','error')
            else:
                db().execute('DELETE FROM editor_settings WHERE id=1')
                if key: db().execute('INSERT INTO editor_settings(id,api_key,premium_plugins) VALUES(1,?,?)',(key,' '.join(plugins)))
                db().commit();flash('Editor settings saved.','success')
            return redirect(url_for('editor_settings'))
        row=db().execute('SELECT api_key,premium_plugins FROM editor_settings WHERE id=1').fetchone()
        return render_template('editor_settings.html',settings=row,plugins=PREMIUM_PLUGINS)
    @app.post('/admin/content-image')
    @teacher_required
    def upload_content_image():
        try: filename=save_image(request.files.get('file'))
        except ValueError as error: return jsonify(error=str(error)),400
        return jsonify(location='/media/content/'+filename)
    @app.get('/media/content/<filename>')
    @login_required
    def content_image(filename):
        if not re.fullmatch('[a-f0-9]{48}\\.jpg',filename): abort(404)
        path=ROOT/filename
        if not path.is_file(): abort(404)
        response=send_file(path,mimetype='image/jpeg');response.headers['X-Content-Type-Options']='nosniff';response.headers['Cache-Control']='private, max-age=3600';return response
