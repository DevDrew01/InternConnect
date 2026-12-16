/* ============ Dashboard Profile (coordinator pages) ============ */

const REQUIRE_LOGIN = true;   // set to false while designing, so pages open without signing in

function renderProfilePictures(){
    const me = getJSON('ic_session', {}) || {};
    document.querySelectorAll('[data-user="avatar"]').forEach(box => {
        const initials = (me.name || '').trim().split(/\s+/).map(word => word[0] || '').slice(0, 2).join('').toUpperCase();
        box.textContent = initials;
        box.style.overflow = 'hidden';
        if(!me.avatar) return;
        const img = document.createElement('img');
        img.alt = 'Profile picture';
        img.style.cssText = 'width:100%;height:100%;object-fit:cover;display:block;flex-shrink:0';
        img.addEventListener('error', () => box.replaceChildren(document.createTextNode(initials)), {once:true});
        img.src = me.avatar;
        box.replaceChildren(img);
    });
}
document.addEventListener('ic:coordinator-ready', renderProfilePictures);
document.addEventListener('ic:student-ready', renderProfilePictures);

// Placement records carry identity; resolve the picture from the owned student cache.
function profilePictureContent(person){
    const matches = getUsers().filter(user => user.role === 'student' &&
        (person.email ? user.email?.toLowerCase() === person.email.toLowerCase() :
            user.name === person.name && user.classCode === (person.classCode || activeClassCode())));
    const avatar = person.avatar || (matches.length === 1 ? matches[0].avatar : '');
    const initials = (person.name || '?').trim().split(/\s+/).map(word => word[0] || '').slice(0,2).join('').toUpperCase();
    return avatar ? '<img alt="Profile picture" data-profile-initials="'+esc(initials)+'" class="w-full h-full object-cover rounded-full" style="width:100%;height:100%;object-fit:cover" src="'+esc(avatar)+'">' : esc(initials);
}
document.addEventListener('error', event => {
    const img = event.target;
    if(img?.matches?.('img[data-profile-initials]')) img.replaceWith(document.createTextNode(img.dataset.profileInitials));
}, true);

/* ---------- "Your profile": click your photo or name to change the picture (all three roles) ---------- */
const PHOTO_APIS = {student: 'ICStudentApi', coordinator: 'ICCoordinatorApi', partnercompany: 'ICPostingApi'};
const PHOTO_LIMIT_BYTES = 5 * 1024 * 1024;

// Centre-crop to a square and shrink, so the saved picture stays small.
function squarePhoto(file){
    return new Promise((resolve, reject) => {
        const img = new Image(), url = URL.createObjectURL(file);
        img.onload = () => {
            const canvas = document.createElement('canvas');
            canvas.width = canvas.height = 256;
            const side = Math.min(img.width, img.height);
            const context = canvas.getContext('2d');
            context.fillStyle = '#ffffff';
            context.fillRect(0, 0, 256, 256);
            context.drawImage(img, (img.width - side) / 2, (img.height - side) / 2, side, side, 0, 0, 256, 256);
            URL.revokeObjectURL(url);
            resolve(canvas.toDataURL('image/jpeg', 0.85));
        };
        img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('unreadable image')); };
        img.src = url;
    });
}

async function saveProfilePhoto(avatar){
    const me = getJSON('ic_session', {}) || {};
    if(me.databaseAccount) await window[PHOTO_APIS[me.role]].savePhoto(avatar);
    const users = getJSON('ic_users', []);
    users.forEach(user => { if(user.role === me.role && user.email?.toLowerCase() === me.email?.toLowerCase()) user.avatar = avatar; });
    localStorage.setItem('ic_users', JSON.stringify(users));
    localStorage.setItem('ic_session', JSON.stringify({...getJSON('ic_session', {}), avatar}));
    renderProfilePictures();
}

const ROLE_LABELS = {student: 'Intern', coordinator: 'OJT Coordinator', partnercompany: 'Partner company'};

function openProfileDialog(){
    const me = getJSON('ic_session', null);
    if(!me || !PHOTO_APIS[me.role]) return;
    document.getElementById('profileDialog')?.remove();
    const dialog = document.createElement('dialog');
    dialog.id = 'profileDialog';
    dialog.className = 'profile-dialog';
    dialog.setAttribute('aria-labelledby', 'profileDialogTitle');
    const role = me.role === 'student' && me.status === 'alumni' ? 'Alumni' : (ROLE_LABELS[me.role] || '');
    dialog.innerHTML = '<div class="profile-dialog__band">'
        + '<h2 id="profileDialogTitle" class="profile-dialog__title">Your profile</h2>'
        + '<button type="button" data-photo-close class="profile-dialog__x" aria-label="Close"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>'
        + '</div>'
        + '<div class="profile-dialog__body">'
        + '<button type="button" data-photo-pick class="profile-dialog__photo" aria-label="Choose a new photo">'
        + '<span data-user="avatar" class="profile-dialog__avatar"></span>'
        + '<span class="profile-dialog__hover" aria-hidden="true"><i class="fa-solid fa-camera"></i><span>Change</span></span>'
        + '<span class="profile-dialog__badge" aria-hidden="true"><i class="fa-solid fa-camera"></i></span>'
        + '</button>'
        + '<div class="profile-dialog__name">' + esc(me.name || '') + '</div>'
        + '<div class="profile-dialog__email">' + esc(me.email || '') + '</div>'
        + (role ? '<span class="profile-dialog__role">' + esc(role) + '</span>' : '')
        + '<p data-photo-message role="status" class="profile-dialog__message"></p>'
        + '<div data-photo-idle class="profile-dialog__actions">'
        + '<button type="button" data-photo-change class="profile-dialog__primary"><i class="fa-solid fa-arrow-up-from-bracket" aria-hidden="true"></i> Upload new photo</button>'
        + '<button type="button" data-photo-remove class="profile-dialog__danger"><i class="fa-regular fa-trash-can" aria-hidden="true"></i> Remove</button>'
        + '</div>'
        + '<div data-photo-confirm class="profile-dialog__actions" hidden>'
        + '<button type="button" data-photo-save class="profile-dialog__primary"><i class="fa-solid fa-check" aria-hidden="true"></i> Save photo</button>'
        + '<button type="button" data-photo-cancel class="profile-dialog__secondary">Cancel</button>'
        + '</div>'
        + '<input type="file" accept="image/png,image/jpeg,image/webp" hidden data-photo-input>'
        + '</div>';
    document.body.appendChild(dialog);
    const find = name => dialog.querySelector('[data-photo-' + name + ']');
    const input = find('input'), message = find('message'), remove = find('remove');
    const idle = find('idle'), confirm = find('confirm'), avatarBox = dialog.querySelector('[data-user="avatar"]');
    const buttons = [...dialog.querySelectorAll('button:not([data-photo-close])')];
    const HINT = 'Click the photo or drop one here. PNG, JPG or WebP, up to 5 MB.';
    let pending = '';
    const say = (text, kind) => {
        message.textContent = text;
        message.dataset.kind = kind || '';
    };
    const refresh = () => remove.hidden = !getJSON('ic_session', {})?.avatar;
    const showPending = avatar => {
        pending = avatar;
        const img = document.createElement('img');
        img.alt = 'New profile picture';
        img.src = avatar;
        avatarBox.replaceChildren(img);
        idle.hidden = true;
        confirm.hidden = false;
        say('This is how your new photo will look.');
        find('save').focus();
    };
    const backToIdle = () => {
        pending = '';
        idle.hidden = false;
        confirm.hidden = true;
        renderProfilePictures();
        refresh();
    };
    const save = async (avatar, done) => {
        buttons.forEach(button => button.disabled = true);
        dialog.classList.add('is-busy');
        say('Saving...');
        try{ await saveProfilePhoto(avatar); backToIdle(); say(done, 'ok'); }
        catch(error){ say(error.message || 'Could not save your photo. Please try again.', 'error'); }
        finally{ buttons.forEach(button => button.disabled = false); dialog.classList.remove('is-busy'); }
    };
    const choose = async file => {
        if(!file) return;
        if(!/^image\/(png|jpeg|webp)$/.test(file.type) || file.size > PHOTO_LIMIT_BYTES) return say('Choose a PNG, JPG or WebP photo under 5 MB.', 'error');
        try{ showPending(await squarePhoto(file)); }
        catch(error){ say('Could not read this photo. Please choose another one.', 'error'); }
    };
    find('pick').addEventListener('click', () => input.click());
    find('change').addEventListener('click', () => input.click());
    find('save').addEventListener('click', () => save(pending, 'Photo saved.'));
    find('cancel').addEventListener('click', () => { backToIdle(); say(HINT); });
    remove.addEventListener('click', () => save('', 'Photo removed.'));
    find('close').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', event => { if(event.target === dialog) dialog.close(); });   // a click on the dimmed backdrop
    dialog.addEventListener('close', () => { dialog.remove(); renderProfilePictures(); });
    input.addEventListener('change', () => { const file = input.files[0]; input.value = ''; choose(file); });
    dialog.addEventListener('dragover', event => { event.preventDefault(); dialog.classList.add('is-dragging'); });
    dialog.addEventListener('dragleave', event => { if(!dialog.contains(event.relatedTarget)) dialog.classList.remove('is-dragging'); });
    dialog.addEventListener('drop', event => { event.preventDefault(); dialog.classList.remove('is-dragging'); choose(event.dataTransfer?.files?.[0]); });
    renderProfilePictures();
    refresh();
    say(HINT);
    dialog.showModal();
    find('change').focus();
}

// The sidebar and header profile blocks open the dialog, by mouse or keyboard.
function initProfileTriggers(){
    if(!document.getElementById('sidebar')) return;
    document.querySelectorAll('[data-user="avatar"]').forEach(box => {
        const trigger = box.parentElement;
        trigger.dataset.profileTrigger = '';
        trigger.setAttribute('role', 'button');
        trigger.setAttribute('tabindex', '0');
        trigger.setAttribute('title', 'Your profile');
    });
}
document.addEventListener('DOMContentLoaded', initProfileTriggers);
if(document.readyState !== 'loading') initProfileTriggers();
document.addEventListener('click', event => { if(event.target.closest?.('[data-profile-trigger]')) openProfileDialog(); });
document.addEventListener('keydown', event => {
    if((event.key === 'Enter' || event.key === ' ') && event.target.matches?.('[data-profile-trigger]')){ event.preventDefault(); openProfileDialog(); }
});

// "BS Computer Science" -> "BSCS"
function programShort(program){
    const words = (program || '').split(/\s+/).filter(Boolean);
    return words[0] === 'BS' ? 'BS' + words.slice(1).map(w => w[0]).join('').toUpperCase() : (program || '');
}

function initDashboardShell(){
if(sidebar){
    const me = getJSON('ic_session', null);
    if(!me || me.role !== (isStudentPortal ? 'student' : (document.body.dataset.role || 'coordinator'))){
        if(REQUIRE_LOGIN) goTo('login', 'Please sign in first.', 'warn');
        return;
    } else if(me.role === 'coordinator' || me.role === 'partnercompany'){
        const parts = (me.name || '').trim().split(/\s+/);
        const initials = ((parts[0] || '')[0] || '') + (parts.length > 1 ? parts[parts.length - 1][0] : '');
        const values = {
            name: me.name,
            role: me.role === 'partnercompany' ? 'Supervisor · ' + (me.company || 'Industry Partner') : me.program ? programShort(me.program) + ' OJT Coordinator' : '',
            school: me.role === 'partnercompany' ? me.company : me.school,
            classcode: activeClassCode() || me.classCode
        };
        Object.keys(values).forEach(key => {
            document.querySelectorAll('[data-user="' + key + '"]').forEach(el => el.textContent = values[key] || '');
        });
        document.querySelectorAll('[data-user="avatar"]').forEach(el => {
            if(me.avatar){
                el.innerHTML = '';
                const img = document.createElement('img');
                img.src = me.avatar;
                img.alt = '';
                img.className = 'w-full h-full object-cover';
                el.appendChild(img);
            } else if(initials){
                el.textContent = initials.toUpperCase();
            }
        });
    }
    if(me.role === 'student'){
        ['name','program','school'].forEach(key=>{
            document.querySelectorAll('[data-user="'+key+'"]').forEach(el=>el.textContent=me[key] || '');
        });
        const initials=(me.name || '').trim().split(/\s+/).map(part=>part[0] || '').slice(0,2).join('').toUpperCase();
        document.querySelectorAll('[data-user="avatar"]').forEach(el=>{
            el.textContent=initials;
            if(me.avatar){const img=document.createElement('img');img.src=me.avatar;img.alt='';img.className='w-full h-full object-cover';el.replaceChildren(img);}
        });
    }
    const collapsed=localStorage.getItem('sidebarCollapsed') === 'true';
    sidebar.classList.toggle('collapsed',collapsed);
    mainFooter?.classList.toggle('collapsed',collapsed);
    // Show neutral placeholders while page-specific account/data initialization runs.
    const main = document.querySelector('main');
    if(main && !main.querySelector('.portal-loading-placeholder')){
        const placeholder = document.createElement('div');
        placeholder.className = 'portal-loading-placeholder';
        placeholder.setAttribute('role', 'status');
        placeholder.setAttribute('aria-label', 'Loading page');
        placeholder.innerHTML = '<div class="portal-loading-title"></div><div class="portal-loading-subtitle"></div><div class="portal-loading-cards"><span></span><span></span><span></span></div><div class="portal-loading-panel"><span></span><span></span><span></span><span></span></div>';
        placeholder.querySelectorAll('div, span').forEach(el => el.setAttribute('aria-hidden', 'true'));
        main.prepend(placeholder);
    }
    renderProfilePictures();
    document.documentElement.classList.add('shell-ready');
}}
