// School settings (PLAN.md Phase 11). assets/school.json holds the school's name, email ending, export logos,
// programs with their default required hours, the default attendance distance, and the privacy notice details. Pages
// carry no school name of their own (PLAN.md Phase 17A): school lists are filled from the file, and the sign-in
// session fills the school name. A list is only rebuilt when the file differs.
// The required hours a coordinator set for the program come from the API and win over the file's default.
(function () {
    'use strict';
    const ROOT = '../../';
    let fromServer = false;

    function programHours(settings, program){
        const match = (settings.programs || []).find(p => p.name === program);
        return match ? match.requiredHours : settings.requiredHours;
    }

    function fill(select, values){
        const now = [...select.options].slice(1).map(o => o.value + '|' + o.textContent.trim()).join('\n');
        if(now === values.map(v => v.value + '|' + v.text).join('\n')) return;
        const keep = select.value;
        [...select.options].slice(1).forEach(o => o.remove());
        values.forEach(v => { const o = document.createElement('option'); o.value = v.value; o.textContent = v.text; select.appendChild(o); });
        if(values.some(v => v.value === keep)) select.value = keep;
    }

    function logo(image, path){
        if(image && path && !decodeURI(image.src || '').endsWith(path)) image.src = ROOT + path;
    }

    function apply(s){
        window.ICSchool.settings = s;
        /* global PROGRAM_COURSE, SCHOOL_EMAIL_DOMAIN, GEOFENCE_M, REQUIRED_HOURS, getJSON */
        if(typeof PROGRAM_COURSE === 'object'){
            Object.keys(PROGRAM_COURSE).forEach(name => { delete PROGRAM_COURSE[name]; });
            s.programs.forEach(p => { PROGRAM_COURSE[p.name] = p.code; });
        }
        if(typeof SCHOOL_EMAIL_DOMAIN !== 'undefined') SCHOOL_EMAIL_DOMAIN = s.emailDomain;
        if(typeof GEOFENCE_M !== 'undefined') GEOFENCE_M = s.geofenceMeters;
        if(!fromServer && typeof REQUIRED_HOURS !== 'undefined'){
            const me = (typeof getJSON === 'function' && getJSON('ic_session', null)) || {};
            REQUIRED_HOURS = programHours(s, me.program);
        }
        const byName = s.programs.slice().sort((a, b) => a.name.localeCompare(b.name));
        document.querySelectorAll('select[data-school-programs]').forEach(select => fill(select, select.dataset.schoolPrograms === 'code'
            ? s.programs.map(p => ({value: p.code, text: p.name})) : byName.map(p => ({value: p.name, text: p.name}))));
        document.querySelectorAll('select[data-school-name]').forEach(select => fill(select, [{value: s.shortName, text: s.name}]));
        document.querySelectorAll('input[data-school-email]').forEach(input => { input.placeholder = 'you@' + s.emailDomain; });
        document.querySelectorAll('[data-school-email-domain]').forEach(el => { el.textContent = '@' + s.emailDomain; });
        document.querySelectorAll('[data-school-controller]').forEach(el => { el.textContent = s.controller; });
        document.querySelectorAll('[data-school-privacy-contact]').forEach(el => { if(s.privacyContact) el.textContent = s.privacyContact; });
        document.querySelectorAll('[data-school-retention-years]').forEach(el => { el.textContent = s.retentionYears; });
        logo(window.ICExportLogoLeft, s.logos.left);
        logo(window.ICExportLogoRight, s.logos.right);
        return s;
    }

    window.ICSchool = {
        settings: null,
        // Years OJT records are kept after graduation (assets/school.json); 5 until the file has loaded.
        retentionYears: () => (window.ICSchool.settings && window.ICSchool.settings.retentionYears) || 5,
        programHours: program => window.ICSchool.settings ? programHours(window.ICSchool.settings, program) : REQUIRED_HOURS,
        // The program's required hours from the API (the coordinator's value, or the file's default).
        useHours(hours){
            if(!Number.isInteger(hours) || hours < 1) return;
            fromServer = true;
            if(typeof REQUIRED_HOURS !== 'undefined') REQUIRED_HOURS = hours;
        },
        ready: null
    };
    window.ICSchool.ready = fetch(ROOT + 'assets/school.json', {cache: 'no-cache', credentials: 'same-origin'})
        .then(response => response.ok ? response.json() : null)
        .catch(() => null)
        .then(settings => {
            if(!settings) return null;
            const run = () => apply(settings);
            return document.readyState === 'loading'
                ? new Promise(resolve => document.addEventListener('DOMContentLoaded', () => resolve(run()), {once: true})) : run();
        });
})();
