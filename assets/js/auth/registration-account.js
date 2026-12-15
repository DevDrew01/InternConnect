// Last page for every role: email, password and confirmation code. The account is created from this page,
// so the password only ever exists in this page's fields and the request, never in browser storage.

// Emailed confirmation codes come from the app API (app-service/email_codes.py, PLAN.md D12). The server says whether
// it asks for one (IC_EMAIL_MODE) and whether coordinators need a sign-up key. Until it answers, assume both.
let EMAIL_SETTINGS = {required: true, mode: 'smtp', coordinatorKey: currentRole() === 'coordinator'};
let EMAIL_TOKEN = null;   // {email, token} once the code was checked, so a later sign-up error does not need a new code
// What each role must have filled on the earlier pages before an account can be created.
const REQUIRED_DRAFT = {student: ['BatchCode', 'FirstName', 'LastName', 'StudentNumber'],
    partnercompany: ['BatchCode', 'FirstName', 'LastName', 'CompanyName', 'Industry'],
    coordinator: ['FirstName', 'LastName', 'SchoolName', 'Program', 'ClassCode']};

function registrationEmailData(){
    const usePersonal = !!document.getElementById('regUsePersonalEmail')?.checked;
    const schoolEmail = document.getElementById('regEmail').value.trim();
    const personalEmail = document.getElementById('regPersonalEmail')?.value.trim() || '';
    return {Email: usePersonal ? personalEmail : schoolEmail, SchoolEmail: currentRole() === 'partnercompany' ? '' : schoolEmail,
        PersonalEmail: personalEmail, UsePersonalEmail: usePersonal};
}

// Red message right above the main button (easier to notice than a toast)
function showStep3Error(message){
    const box = document.getElementById('regStepError');
    box.textContent = message || '';
    box.classList.toggle('hidden', !message);
}

// Interns: a gentle note when the school email is not the school's address. It never blocks the sign-up.
function updateSchoolEmailNote(){
    const note = document.getElementById('regSchoolEmailNote');
    if(!note) return;
    const email = document.getElementById('regEmail').value.trim().toLowerCase();
    const personal = !!document.getElementById('regUsePersonalEmail')?.checked;
    // Graduates often no longer have their school address, so only interns see the note.
    note.classList.toggle('hidden', !!getDraft().Alumni || personal || !!registrationEmailError(email) || email.endsWith('@' + SCHOOL_EMAIL_DOMAIN));
}

(function initRegistrationEmail(){
    const toggle = document.getElementById('regUsePersonalEmail');
    if(!toggle) return;
    toggle.checked = getDraft().UsePersonalEmail === true;
    const update = () => {
        const school = document.getElementById('regEmail');
        const personal = document.getElementById('regPersonalEmail');
        school.disabled = toggle.checked;
        school.required = !toggle.checked;
        personal.disabled = !toggle.checked;
        personal.required = toggle.checked;
        document.getElementById('personalEmailFields').classList.toggle('hidden', !toggle.checked);
    };
    toggle.addEventListener('change', update);
    update();
})();

// The code fields show once a code was sent to the email now typed. That survives Back and Continue.
function updateCodeFields(){
    const code = document.getElementById('regCode');
    const data = registrationEmailData();
    const sent = !EMAIL_SETTINGS.required || (!registrationEmailError(data.Email) && getDraft().CodeSentTo === data.Email.toLowerCase());
    document.getElementById('sendCodeBtn').textContent = sent ? 'Sign up' : 'Send Code';
    if(!EMAIL_SETTINGS.required){
        document.getElementById('regCodeFields').classList.add('hidden');
        document.getElementById('resendCodeLink').classList.add('hidden');
        code.disabled = true;
        updateSchoolEmailNote();
        return;
    }
    document.getElementById('regCodeFields').classList.toggle('hidden', !sent);
    document.getElementById('resendCodeLink').classList.toggle('hidden', !sent);
    code.disabled = !sent;
    if(!sent){
        code.value = '';
        document.getElementById('codeError').classList.add('hidden');
    }
    updateSchoolEmailNote();
}
['regEmail', 'regPersonalEmail', 'regUsePersonalEmail'].forEach(id => {
    const save = () => { saveDraft(registrationEmailData()); updateCodeFields(); };
    on(id, 'input', save);
    on(id, 'change', save);
});
on('regCode', 'input', function(){ saveDraft({SentCode: this.value.trim()}); });
(function restoreEmailPage(){
    const draft = getDraft();
    if(draft.SchoolEmail !== undefined) document.getElementById('regEmail').value = draft.SchoolEmail;
    updateCodeFields();
    if(!document.getElementById('regCode').disabled && draft.SentCode) document.getElementById('regCode').value = draft.SentCode;
})();
window.addEventListener('pageshow', updateCodeFields);
(async function readEmailSettings(){
    try{ EMAIL_SETTINGS = await window.ICAuthApi.emailCodeMode(); }catch(error){ /* keep asking for a code: the server decides */ }
    document.getElementById('regSignupKeyFields')?.classList.toggle('hidden', !(currentRole() === 'coordinator' && EMAIL_SETTINGS.coordinatorKey));
    updateCodeFields();
})();

onSignupBack(() => { saveDraft(registrationEmailData()); signupBack(); });

async function sendRegistrationCode(){
    const data = registrationEmailData();
    const error = registrationEmailError(data.Email);
    showStep3Error(error);
    if(error) return;
    const button = document.getElementById('sendCodeBtn');
    if(button.disabled) return;
    button.disabled = true;
    try{
        const answer = await window.ICAuthApi.sendEmailCode(data.Email);
        if(answer && answer.required === false){ EMAIL_SETTINGS = {...EMAIL_SETTINGS, required: false}; updateCodeFields(); return; }
        saveDraft({...data, CodeSentTo: data.Email.toLowerCase(), SentCode: ''});
        EMAIL_TOKEN = null;
        updateCodeFields();
        showToast(answer && answer.mode === 'console'
            ? 'Local mode: the 6-digit code for ' + data.Email + ' is shown in the app API window.'
            : 'We emailed a 6-digit code to ' + data.Email + '. It works for ' + ((answer && answer.minutes) || 15) + ' minutes.', 'info');
        document.getElementById('regCode').focus();
    }catch(failure){
        showStep3Error(failure.status ? failure.message : "Couldn't send the code right now. Check your connection and try again.");
    }finally{ button.disabled = false; }
}
on('resendCodeLink', 'click', sendRegistrationCode);
on('sendCodeBtn', 'click', () => {
    const data = registrationEmailData();
    if(!EMAIL_SETTINGS.required || (!registrationEmailError(data.Email) && getDraft().CodeSentTo === data.Email.toLowerCase())) createAccount();
    else sendRegistrationCode();
});

// Everyone accepts the privacy notice; a graduate also agrees to the school records check.
function agreedToPrivacy(draft){
    const ticked = id => !!document.getElementById(id)?.checked;
    return ticked('regPrivacy') && (!draft.Alumni || ticked('regConsent'));
}

function accountPayload(draft, email, password){
    const role = currentRole();
    const base = {email: email.Email, password, name: draft.FirstName + ' ' + draft.LastName, consent: agreedToPrivacy(draft),
        schoolEmail: email.SchoolEmail || '', personalEmail: email.PersonalEmail || ''};
    if(role === 'student' && draft.Alumni) return {...base, studentNumber: draft.StudentNumber, program: draft.Program,
        graduationYear: Number(draft.GraduationYear)};
    if(role === 'student') return {...base, studentNumber: draft.StudentNumber, classCode: draft.BatchCode};
    if(role === 'partnercompany') return {...base, classCode: draft.BatchCode, company: draft.CompanyName, category: draft.Industry};
    return {...base, classCode: draft.ClassCode, program: draft.Program, school: draft.SchoolName, theme: draft.theme || 'sky',
        signupKey: document.getElementById('regSignupKey')?.value.trim() || ''};
}

// The one-time email token for this address: reuses one already checked, otherwise checks the typed code.
async function confirmedEmailToken(email){
    if(!EMAIL_SETTINGS.required) return '';
    if(EMAIL_TOKEN && EMAIL_TOKEN.email === email.toLowerCase()) return EMAIL_TOKEN.token;
    const answer = await window.ICAuthApi.verifyEmailCode(email, document.getElementById('regCode').value.trim());
    EMAIL_TOKEN = {email: email.toLowerCase(), token: answer.emailToken || ''};
    return EMAIL_TOKEN.token;
}

async function createAccount(){
    const role = currentRole();
    const draft = getDraft();
    const required = draft.Alumni ? ['FirstName', 'LastName', 'StudentNumber', 'Program', 'GraduationYear'] : REQUIRED_DRAFT[role];
    const missing = required.filter(key => !draft[key]);
    if(missing.length) return goTo(draft.Alumni ? 'register2' : 'register1', 'Some earlier answers are missing. Please start from the first page.', 'warn');
    const email = registrationEmailData();
    const emailError = registrationEmailError(email.Email);
    if(emailError) return showStep3Error(emailError);
    const password = document.getElementById('regPassword').value;
    const mismatch = !password || password !== document.getElementById('regPasswordConfirm').value;
    const typedCode = document.getElementById('regCode').value.trim();
    const codeValid = !EMAIL_SETTINGS.required || (EMAIL_TOKEN && EMAIL_TOKEN.email === email.Email.toLowerCase()) || /^\d{6}$/.test(typedCode);
    document.getElementById('regPasswordMismatch').classList.toggle('hidden', !mismatch);
    const codeError = document.getElementById('codeError');
    codeError.textContent = 'Enter the 6-digit code sent to your email.';
    codeError.classList.toggle('hidden', !!codeValid);
    if(!passwordRequirements(password).every(([met]) => met))
        return showStep3Error('Password must be at least 8 characters and include an uppercase letter, lowercase letter, number, and special character.');
    showStep3Error('');
    if(mismatch || !codeValid) return;
    if(!agreedToPrivacy(draft)) return showStep3Error('Agree to the data privacy notice to continue.');
    if(role === 'coordinator' && EMAIL_SETTINGS.coordinatorKey && !document.getElementById('regSignupKey')?.value.trim())
        return showStep3Error('Enter the coordinator sign-up key.');

    const button = document.getElementById('sendCodeBtn');
    if(button.disabled) return;
    button.disabled = true;
    try{
        const api = {student: window.ICStudentApi, coordinator: window.ICCoordinatorApi, partnercompany: window.ICPostingApi}[role];
        let emailToken;
        try{ emailToken = await confirmedEmailToken(email.Email); }
        catch(failure){
            codeError.textContent = failure.status ? failure.message : "Couldn't check the code right now. Try again.";
            codeError.classList.remove('hidden');
            return;
        }
        await (draft.Alumni ? api.registerAlumni : api.register)({...accountPayload(draft, email, password), emailToken});
        sessionStorage.removeItem('ic_reg');
        localStorage.setItem('ic_login_role', role);
        const done = {student: draft.Alumni ? 'Account created. Your coordinator must check your school records before you can sign in.'
            : 'Account created. Your OJT coordinator must approve your class membership before you can sign in.',
            coordinator: 'Account and class created. You can now sign in.',
            partnercompany: 'Account created. The OJT coordinator must approve it before you can sign in.'}[role];
        goTo('login', done, 'success');
    }catch(error){
        showStep3Error(error.status ? error.message : "Couldn't create the account right now. Check your connection and try again.");
    }finally{ button.disabled = false; }
}
