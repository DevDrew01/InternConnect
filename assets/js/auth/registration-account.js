// Last page for every role: email, password and confirmation code. The account is created from this page,
// so the password only ever exists in this page's fields and the request, never in browser storage.

// Temporary confirmation code until real emailed codes exist (PLAN.md D12).
const REGISTRATION_TEST_CODE = '123456';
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
    const sent = !registrationEmailError(data.Email) && getDraft().CodeSentTo === data.Email.toLowerCase();
    document.getElementById('sendCodeBtn').textContent = sent ? 'Sign up' : 'Send Code';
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

onSignupBack(() => { saveDraft(registrationEmailData()); signupBack(); });

function sendRegistrationCode(){
    const data = registrationEmailData();
    const error = registrationEmailError(data.Email);
    showStep3Error(error);
    if(error) return;
    saveDraft({...data, CodeSentTo: data.Email.toLowerCase(), SentCode: ''});
    updateCodeFields();
    showToast('Testing: use confirmation code ' + REGISTRATION_TEST_CODE + ' for ' + data.Email + '.', 'info');
    document.getElementById('regCode').focus();
}
on('resendCodeLink', 'click', sendRegistrationCode);
on('sendCodeBtn', 'click', () => {
    const data = registrationEmailData();
    if(!registrationEmailError(data.Email) && getDraft().CodeSentTo === data.Email.toLowerCase()) createAccount();
    else sendRegistrationCode();
});

function accountPayload(draft, email, password){
    const role = currentRole();
    const base = {email: email.Email, password, name: draft.FirstName + ' ' + draft.LastName,
        schoolEmail: email.SchoolEmail || '', personalEmail: email.PersonalEmail || ''};
    if(role === 'student' && draft.Alumni) return {...base, studentNumber: draft.StudentNumber, program: draft.Program,
        graduationYear: Number(draft.GraduationYear), consent: !!document.getElementById('regConsent')?.checked};
    if(role === 'student') return {...base, studentNumber: draft.StudentNumber, classCode: draft.BatchCode};
    if(role === 'partnercompany') return {...base, classCode: draft.BatchCode, company: draft.CompanyName, category: draft.Industry};
    return {...base, classCode: draft.ClassCode, program: draft.Program, school: draft.SchoolName, theme: draft.theme || 'sky'};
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
    const codeValid = document.getElementById('regCode').value.trim() === REGISTRATION_TEST_CODE;
    document.getElementById('regPasswordMismatch').classList.toggle('hidden', !mismatch);
    const codeError = document.getElementById('codeError');
    codeError.textContent = 'Incorrect confirmation code. For testing, enter ' + REGISTRATION_TEST_CODE + '.';
    codeError.classList.toggle('hidden', codeValid);
    if(!passwordRequirements(password).every(([met]) => met))
        return showStep3Error('Password must be at least 8 characters and include an uppercase letter, lowercase letter, number, and special character.');
    showStep3Error('');
    if(mismatch || !codeValid) return;
    if(draft.Alumni && !document.getElementById('regConsent')?.checked) return showStep3Error('Agree to the data privacy notice to continue.');

    const button = document.getElementById('sendCodeBtn');
    if(button.disabled) return;
    button.disabled = true;
    try{
        const api = {student: window.ICStudentApi, coordinator: window.ICCoordinatorApi, partnercompany: window.ICPostingApi}[role];
        await (draft.Alumni ? api.registerAlumni : api.register)(accountPayload(draft, email, password));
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
