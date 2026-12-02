// Details page: names, and per role the student number (interns), company and industry (partners),
// or school and program (coordinators). Every field on the page is required.

// Real industries, not school programs. Same list as the server (app-service/partner_auth.py INDUSTRIES).
const PARTNER_INDUSTRIES = ['Information Technology', 'Business Services', 'Banking and Finance', 'Hospitality and Tourism',
    'Food and Beverage', 'Retail', 'Manufacturing', 'Healthcare', 'Education', 'Government',
    'Media and Communications', 'Construction and Real Estate', 'Logistics and Transport', 'Other'];

(function fillIndustries(){
    const select = document.getElementById('regIndustry');
    if(!select) return;
    PARTNER_INDUSTRIES.forEach(name => select.add(new Option(name, name)));
    const saved = getDraft().Industry;
    if(PARTNER_INDUSTRIES.includes(saved)) select.value = saved;
})();

onSignupBack(signupBack);
on('regContinue', 'click', () => {
    const fields = [...document.querySelectorAll('[id^="tab-register"] input[id^="reg"], [id^="tab-register"] select[id^="reg"]')]
        .filter(el => !el.closest('[data-alumni-only].hidden'));   // the graduation year is asked of alumni only
    const empty = fields.filter(el => !el.value.trim());
    fields.forEach(el => el.setAttribute('aria-invalid', empty.includes(el) ? 'true' : 'false'));
    document.getElementById('regStepError').classList.toggle('hidden', !empty.length);
    if(empty.length) return empty[0].focus();
    const year = document.getElementById('regGraduationYear');
    if(year && fields.includes(year)){
        const valid = Number(year.value) >= 1990 && Number(year.value) <= new Date().getFullYear();
        const box = document.getElementById('regStepError');
        year.setAttribute('aria-invalid', valid ? 'false' : 'true');
        if(!valid){ box.textContent = 'Enter the year you graduated, from 1990 to ' + new Date().getFullYear() + '.'; box.classList.remove('hidden'); return year.focus(); }
    }
    saveDraft(Object.fromEntries(fields.map(el => [el.id.slice(3), el.value.trim()])));
    signupNext();
});
