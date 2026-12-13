// Class code page.
// Interns and partner companies: first page. The code is checked with the server before anything else is typed,
// and the class it belongs to decides the program, so a mismatch can no longer stop the sign-up at the end.
// Coordinators: second page. They pick the school theme and create the code their interns will use.
const CLASS_CODE_PATTERN = /^[A-Za-z0-9_-]{1,100}$/;

function showClassCodeError(message){
    const box = document.getElementById('regClassCodeError');
    box.textContent = message || '';
    box.classList.toggle('hidden', !message);
    document.getElementById('regClassCode').setAttribute('aria-invalid', message ? 'true' : 'false');
}

onSignupBack(signupBack);
on('regClassCode', 'input', () => showClassCodeError(''));

if(currentRole() === 'coordinator'){
    const THEME_LABELS = {emerald: 'Green selected', rose: 'Red selected', sky: 'Blue selected'};
    const pickTheme = (theme) => {
        document.querySelectorAll('.theme-dot').forEach(dot => {
            const chosen = dot.dataset.theme === theme;
            dot.classList.toggle('active', chosen);
            dot.setAttribute('aria-pressed', String(chosen));
        });
        document.getElementById('themeChosenLabel').textContent = THEME_LABELS[theme];
        applyTheme(theme);
        saveDraft({theme});
    };
    document.querySelectorAll('.theme-dot').forEach(dot => dot.addEventListener('click', () => pickTheme(dot.dataset.theme)));
    pickTheme(THEME_LABELS[getDraft().theme] ? getDraft().theme : 'sky');   // Blue unless they already chose

    on('generateCodeBtn', 'click', () => {
        const prefix = programShort(getDraft().Program || '') || 'OJT';
        const code = prefix + '-' + Math.random().toString(36).slice(2, 8).toUpperCase();
        document.getElementById('regClassCode').value = code;
        saveDraft({ClassCode: code});
        showClassCodeError('');
        showToast('Class code generated: ' + code, 'success');
    });

    on('regContinue', 'click', () => {
        const code = document.getElementById('regClassCode').value.trim();
        if(!CLASS_CODE_PATTERN.test(code)) return showClassCodeError('Generate a code, or type one using only letters, numbers, - and _.');
        saveDraft({ClassCode: code});
        signupNext();
    });
} else {
    on('regContinue', 'click', async () => {
        const button = document.getElementById('regContinue');
        const code = document.getElementById('regClassCode').value.trim();
        if(!code) return showClassCodeError('Enter the class code from your OJT coordinator.');
        if(!CLASS_CODE_PATTERN.test(code)) return showClassCodeError('Class codes use only letters, numbers, - and _.');
        if(button.disabled) return;
        button.disabled = true;
        showClassCodeError('');
        try{
            const batch = await window.ICAuthApi.classCode(code, currentRole());
            // BatchCode is the code the server confirmed; the account page uses it, not whatever is typed later.
            saveDraft({ClassCode: batch.code, BatchCode: batch.code, BatchProgram: batch.program, BatchSchool: batch.school,
                BatchCoordinator: batch.coordinator, theme: batch.theme});
            signupNext();
        }catch(error){
            showClassCodeError(error.status ? error.message : "Couldn't check the code right now. Check your connection and try again.");
        }finally{ button.disabled = false; }
    });
}
