// Where each role lands after login (key from "pages" above, null = dashboard not built yet)
const dashboards = { coordinator: 'overview', student: 'overview', partnercompany: 'poverview' };
const roleLabels = { student: 'Student', coordinator: 'Coordinator', partnercompany: 'Industry Partner' };

// Sign In Draft (the data typed across register steps 1 to 3)
function getDraft(){ try { return JSON.parse(sessionStorage.getItem('ic_reg')) || {}; } catch(e){ return {}; } }
function saveDraft(patch){ sessionStorage.setItem('ic_reg', JSON.stringify(Object.assign(getDraft(), patch))); }

// Save who is logged in (theme included) then open their dashboard
function startSession(user, message){
    if(['student', 'coordinator'].includes(user.role) && user.databaseAccount){
        const users = getUsers();
        const old = users.find(record => record.role === user.role && record.email.toLowerCase() === user.email.toLowerCase()) || {};
        if(user.role === 'student' && user.status === 'active') user = {...user, status: user.alumniRequest ? 'alumni_pending' : (old.status === 'intern' ? 'intern' : 'active')};   // the server decides alumni status (PLAN.md 7C)
        const cached = Object.assign({}, old, user);
        delete cached.password;
        saveUsers(users.filter(record => !(record.role === user.role && record.email.toLowerCase() === user.email.toLowerCase())).concat(cached));
    }
    localStorage.setItem('ic_session', JSON.stringify({
        email: user.email, role: user.role, name: user.name, program: user.program,
        theme: user.theme, school: user.school || '', classCode: user.classCode || '',
        avatar: user.avatar || '', status: user.status || 'active', hours: Number(user.hours || user.ojtHours || 0),
        ojtHours: Number(user.ojtHours || user.hours || 0), completedAt: user.completedAt || '',
        company: user.company || '', category: user.category || '', studentNumber: user.studentNumber || '', sharedPostings: !!user.sharedPostings, databaseAccount: !!user.databaseAccount
    }));
    applyTheme(user.theme);
    const dest = dashboards[user.role];
    if(dest) goTo(dest, message, 'success', user.role);
    else showToast((message ? message + ' ' : '') + 'The ' + roleLabels[user.role] + ' dashboard is not built yet.', 'info');
}


// Enter submits the login, forgot password and sign up steps (these pages have no <form>)
if(NO_PAGE_DISCARD) document.addEventListener('keydown', (e) => {
    if(e.key !== 'Enter' || e.isComposing || !e.target.matches || !e.target.matches('input:not([type=checkbox]):not([type=radio]), select') || document.querySelector('[data-ask]')) return;
    const b = ['loginSubmitBtn', 'sendResetLinkBtn', 'regContinue', 'sendCodeBtn'].map(id => document.getElementById(id)).find(x => x && !x.disabled);
    if(b){ e.preventDefault(); b.click(); }
});


/* ============ Register (same code for Coordinator, Student and Partner) ============ */

// St. Jude accounts use this address. Interns who type another one see a note, never a block (PLAN.md Phase 12C).
let SCHOOL_EMAIL_DOMAIN = 'phinmaed.com';   // fallback only: assets/school.json sets it (PLAN.md Phase 11)

// Page order per role. Interns and partners start with the class code, so a wrong code fails on the first page.
// Every flow ends with the email and password page, which also submits, so the password is never carried between pages.
const SIGNUP_STEPS = {student: ['class', 'details', 'account'], partnercompany: ['class', 'details', 'account'], coordinator: ['details', 'class', 'account']};
function signupStep(){ return Number((document.querySelector('[id^="tab-register"]') || {id: ''}).id.replace('tab-register', '')) || 0; }
function signupNext(){ goTo('register' + (signupStep() + 1)); }
// The back arrow sits beside the InternConnect name: once in the side panel, once in the small-screen header.
function onSignupBack(handler){ document.querySelectorAll('[data-signup-back]').forEach(button => button.addEventListener('click', handler)); }
function signupBack(){
    const step = signupStep();
    const first = getDraft().Alumni ? 2 : 1;   // alumni have no class code page
    if(step > first) return goTo('register' + (step - 1));
    window.location.href = pageFor('login') + (currentRole() === 'student' ? '#create' : '#create-organization');
}

// One draft per sign-up: starting another account type begins a new one. Old drafts may hold a password; drop it.
(function startDraft(){
    const role = document.body.dataset.role;
    if(!role || !document.querySelector('[id^="tab-register"]')) return;
    const draft = getDraft();
    // Intern and Alumni share these pages; the choice screen says which with ?as=.
    const as = role === 'student' ? new URLSearchParams(location.search).get('as') : null;
    if((draft.role && draft.role !== role) || (as && !!draft.Alumni !== (as === 'alumni'))) sessionStorage.removeItem('ic_reg');
    else if('Password' in draft){ delete draft.Password; sessionStorage.setItem('ic_reg', JSON.stringify(draft)); }
    saveDraft(as ? {role, Alumni: as === 'alumni'} : {role});
})();

// Alumni mode: show the alumni-only fields, hide the intern-only ones and use the alumni wording.
(function showAlumniMode(){
    if(document.body.dataset.role !== 'student' || !getDraft().Alumni) return;
    document.querySelectorAll('[data-alumni-only]').forEach(el => el.classList.remove('hidden'));
    document.querySelectorAll('[data-intern-only]').forEach(el => el.classList.add('hidden'));
    document.querySelectorAll('[data-alumni-text]').forEach(el => { el.textContent = el.dataset.alumniText; });
})();

// Never kept in the draft. By id, not by type: the show-password button turns a password box into a text box.
const NEVER_SAVED = ['regPassword', 'regPasswordConfirm', 'regCode'];

// Put Back What Was Typed Before (when going back a page). Passwords and the code are handled by their own page.
(function restoreDraft(){
    const draft = getDraft();
    document.querySelectorAll('input[id^="reg"], select[id^="reg"]').forEach(el => {
        const key = el.id.slice(3);
        if(el.type === 'file' || el.type === 'checkbox' || NEVER_SAVED.includes(el.id)) return;
        if(draft[key]) el.value = draft[key];
    });
})();

// Keep each typed field in the draft as soon as it changes, so Back and Continue never lose it.
document.addEventListener('input', (e) => {
    const el = e.target;
    if(!document.body.dataset.role || !el.id || !el.id.startsWith('reg') || el.type === 'checkbox' || NEVER_SAVED.includes(el.id)) return;
    saveDraft({[el.id.slice(3)]: el.value.trim()});
});

// Pages after the class code say which class the person is joining.
(function showJoinedBatch(){
    const line = document.querySelector('[data-signup-batch]');
    const draft = getDraft();
    if(!line || !draft.BatchProgram || currentRole() === 'coordinator') return;
    line.textContent = 'Joining ' + draft.ClassCode + ' · ' + draft.BatchProgram + (draft.BatchCoordinator ? ' · Coordinator: ' + draft.BatchCoordinator : '');
    line.classList.remove('hidden');
})();

function passwordRequirements(password){
    return [
        [password.length >= 8, 'at least 8 characters'],
        [/[A-Z]/.test(password), 'an uppercase letter'],
        [/[a-z]/.test(password), 'a lowercase letter'],
        [/[0-9]/.test(password), 'a number'],
        [/[^A-Za-z0-9]/.test(password), 'a special character']
    ];
}



// Any ordinary ASCII address (company.com.ph, .org, .net, .ph ...). Same rule as the server (student_auth.EMAIL_PATTERN):
// no emoji, accents or hidden characters, which would let look-alike addresses become separate accounts.
function registrationEmailError(email){
    const ok = /^(?!\.)(?!.*\.\.)[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}$/.test(email)
        && !email.split('@')[0].endsWith('.');
    return ok ? '' : 'Use a valid email address with letters, numbers and . _ - + only (no emoji or accents).';
}
