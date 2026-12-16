/* ============ Job Matching: scores come from the saved Resume Builder skills, applications live in ic_job_apps ============ */
const JOB_SEED={
    'qa-brightpath':{course:'BSCS',title:'Junior QA & Documentation Intern',company:'Brightpath Software',score:'94% match',type:'Internship · Hybrid',location:'Dasmariñas, Cavite · 2.5 km away',salary:'₱3,500 / month OJT allowance',description:'Assist the QA team in testing software releases and maintaining internal documentation for ongoing projects.',requirements:['Currently enrolled in BS Computer Science or related program','Basic understanding of SQL and relational databases','Willing to work in a hybrid setup (2 days onsite per week)','Good written communication skills for documentation'],skills:[['SQL',true],['Documentation',true],['Agile',false]],deadline:'Application deadline: Oct 10, 2026'},
    'fe-verano':{course:'BSCS',title:'Front-End Developer',company:'Verano Digital Studio',score:'81% match',type:'Full-time · Remote',location:'Remote · 5.8 km from campus',salary:'₱18,000 – ₱22,000 / month',description:'Build and maintain client-facing web interfaces, working closely with designers to implement responsive layouts.',requirements:['Graduate of BS Computer Science or related program','Proficient in HTML, CSS, and JavaScript','Familiarity with design tools (Figma or similar) is a plus','Can work independently in a remote setup'],skills:[['Canva',true],['Figma',false],['HTML/CSS',true]],deadline:'Application deadline: Oct 15, 2026'},
    'fd-cavitegrand':{course:'BSHM',title:'Front Desk & Guest Relations Associate',company:'Cavite Grand Hotel',score:'73% match',type:'Part-time · Onsite',location:'Dasmariñas, Cavite · 3.1 km away',salary:'₱430 / day + meal allowance',description:'Handle guest check-in/check-out, respond to guest concerns, and support front office operations during shift hours.',requirements:['Currently enrolled in BS Hospitality Management','Pleasing personality and strong communication skills','Willing to work on a part-time shifting schedule, including weekends','Basic computer literacy (MS Office, booking systems)'],skills:[['Customer Service',true],['Events Coordination',false]],deadline:'Application deadline: Oct 5, 2026'}
};
// Partners post jobs (ic_postings); the samples above are starting postings their company can edit or close
const POSTINGS_KEY = 'ic_postings';
let sharedPostingCache = null;
function setSharedPostings(postings){
    sharedPostingCache = Object.fromEntries(postings.map(post => [post.id, post]));
    Object.keys(jobDetails).forEach(id => delete jobDetails[id]);
    Object.entries(sharedPostingCache).filter(([, post]) => post.status !== 'closed').forEach(([id, post]) => {jobDetails[id] = post;});
}
function isSharedPosting(id){ return sharedPostingCache !== null && !!sharedPostingCache[id]; }
function allPostings(){
    if(sharedPostingCache !== null) return sharedPostingCache;
    const out = {};
    Object.keys(JOB_SEED).forEach(id => { out[id] = Object.assign({id, status: 'open', postedAt: '2026-09-15'}, JOB_SEED[id]); });
    Object.entries(getJSON(POSTINGS_KEY, {})).forEach(([id, p]) => { out[id] = Object.assign({}, out[id] || {}, p, {id}); });
    return out;
}
const jobDetails = Object.fromEntries(Object.entries(allPostings()).filter(([, j]) => j.status !== 'closed' && partnerCompanies().includes(j.company)));
const JOB_APPS_KEY = 'ic_job_apps';
let applicationResumeSnapshots = {};
function cacheDatabaseApplications(applications){
    const all = getJSON(JOB_APPS_KEY, {});
    Object.keys(all).forEach(key => { all[key] = all[key].filter(app => !app.databaseApplication); });
    applicationResumeSnapshots = {};
    applications.forEach(app => {
        const key = app.email.toLowerCase();
        all[key] = (all[key] || []).filter(old => old.job !== app.job).concat(app);
        applicationResumeSnapshots['application-' + app.id] = app.resume;
    });
    localStorage.setItem(JOB_APPS_KEY, JSON.stringify(all));
}
function submittedResume(key){ return applicationResumeSnapshots[key] || getJSON('ic_resume', {})[key]; }
// Resume shown to whoever reviews an application: self-declared (Resume Builder); jobs also get the system-generated Verified entries
function resumeHtml(key, name, withVerified){
    const r = submittedResume(key) || {}, f = r.fields || {};
    const sec = (t, body) => body ? '<div class="py-2.5"><div class="text-[10.5px] font-semibold uppercase tracking-wide text-slate-400 mb-1">' + t + '</div>' + body + '</div>' : '';
    const text = (v) => v ? '<p class="text-[12.5px] text-slate-700 whitespace-pre-line">' + esc(v) + '</p>' : '';
    const chips = (l) => (l || []).length ? '<div class="flex flex-wrap gap-1.5">' + l.map(x => '<span class="tag-chip">' + esc(x) + '</span>').join('') + '</div>' : '';
    let html = '<div class="text-[11px] font-semibold text-slate-600 bg-slate-100 inline-block px-2 py-0.5 rounded-full mb-1">Self-declared</div>'
      + '<div class="font-semibold text-slate-900">' + esc(f['ed-name'] || name) + '</div><div class="text-[12px] text-slate-500">' + esc([f['ed-email'], f['ed-phone']].filter(Boolean).join(' · ')) + '</div>'
      + (r.savedAt ? '' : '<p class="text-[12px] text-amber-600 mt-2">This student has not saved a resume yet.</p>')
      + '<div class="divide-y divide-slate-100">' + sec('Objective', text(f['ed-objective'])) + sec('Soft skills', chips(r.soft)) + sec('Technical skills', chips(r.hard))
      + sec('Education', text(f['ed-education'])) + sec('Work experience', text(f['ed-workexp']))
      + sec('Thesis / project', r.thesisOn ? text([f['ed-thesisTitle'], f['ed-thesisRole']].filter(Boolean).join(' · ')) : '')
      + sec('Certifications', r.certsOn ? text((r.certs || []).map(c => c.filter(Boolean).join(' · ')).join('\n')) : '')
      + sec('Volunteer work', text(f['ed-volunteer'])) + sec('Awards', text(f['ed-awards']))
      + (r.custom || []).map(c => sec(esc(c.title || 'Other'), text(c.text))).join('') + '</div>'
      // The intern's own PDF is a third kind of content: never part of the self-declared or verified blocks (PLAN.md Phase 16, step 16E).
      + (r.pdfData ? '<div class="mt-3 border-t border-slate-200 pt-3"><div class="text-[11px] font-semibold text-amber-700 bg-amber-50 inline-block px-2 py-0.5 rounded-full mb-1.5"><i class="fa-solid fa-file-pdf mr-1"></i>Uploaded file (not verified)</div>'
          + '<div><button type="button" data-resume-download="' + esc(key) + '" class="text-[12.5px] font-medium text-sky-600 hover:underline">Download ' + esc(r.pdf) + '</button></div>'
          + '<p class="text-[11px] text-slate-400 mt-1">The intern attached this file. Nothing in it was checked by the coordinator.</p></div>' : '');
    if(withVerified){
        // A database application carries the bullets approved when it was sent; one withdrawn since then says so (PLAN.md Phase 16, step 16F).
        const gone = r.withdrawn || {};
        const ver = key.startsWith('application-') ? (r.verified || []).map(line => [gone[line] ? 'Withdrawn on ' + formatDate(gone[line]) : '', line, !!gone[line]])
            : allTaskIds().flatMap(id => taskSubmissions(id).filter(x => x.name === name).flatMap(resumeLines).map(line => [taskInfo(id).title, line]));
        html += '<div class="mt-3 border-t border-slate-200 pt-3"><div class="text-[11px] font-semibold text-emerald-700 bg-emerald-50 inline-block px-2 py-0.5 rounded-full mb-2"><i class="fa-solid fa-circle-check mr-1"></i>Verified by the coordinator</div>'
          // The intern may show only some approved lines (PLAN.md Phase 16, step 16H); the company is told how many.
          + (key.startsWith('application-') && r.verifiedTotal > (r.verified || []).length ? '<p class="text-[11px] text-slate-500 mb-1">' + esc('The intern chose to show ' + (r.verified || []).length + ' of ' + r.verifiedTotal + ' approved lines. The words are as the coordinator approved them.') + '</p>' : '')
          + (ver.length ? ver.map(([t, b, withdrawn]) => '<div class="flex justify-between gap-3 text-[12.5px] py-1 ' + (withdrawn ? 'text-slate-400' : 'text-slate-700') + '"><p class="' + (withdrawn ? 'line-through' : '') + '">' + esc(b) + '</p><span class="text-[10.5px] whitespace-nowrap ' + (withdrawn ? 'font-semibold text-red-600' : 'text-slate-400') + '">' + esc(t) + '</span></div>').join('') : '<p class="text-[12px] text-slate-400">No verified OJT entries.</p>') + '</div>';
    }
    return html;
}
const PROGRAM_COURSE = {'BS Computer Science': 'BSCS', 'BS Hospitality Management': 'BSHM', 'BS Business Administration': 'BSBA'};
const JM_DEFAULT_SKILLS = ['Communication', 'Python', 'SQL', 'Canva'];
const jmKey = (me) => ((me || {}).email || (me || {}).name || '').toLowerCase();
const isInternshipJob = (job) => /^Internship/.test(job.type);
const JOB_OPEN = ['Pending', 'Applied', 'Endorsed', 'Accepted'];
// "Relevant coursework" from the resume: one course per line, or separated by commas or semicolons.
function courseList(text){
    const seen = new Set();
    return String(text || '').split(/[\n,;]+/).map(x => x.replace(/\s+/g, ' ').trim()).filter(x => x && x.length <= 100 && !seen.has(x.toLowerCase()) && seen.add(x.toLowerCase())).slice(0, 30);
}
window.courseList = courseList;
// What matching compares with a posting: self-declared skills and coursework (Stage 1), plus at Stage 2 the skills
// named in the approved OJT lines the application carries.
function jmSkills(me){
    const r = me.applicationResume || getJSON('ic_resume', {})[jmKey(me)];
    const registered = getUsers().some(u => u.role === 'student' && u.email?.toLowerCase() === jmKey(me));
    // A job application (Stage 2) also carries the skills of the approved OJT lines it was sent with.
    const verified = me.applicationResume && Array.isArray(me.applicationResume.verifiedSkills) ? me.applicationResume.verifiedSkills : [];
    const courses = r?.savedAt ? courseList(r.fields && r.fields['ed-coursework']) : [];
    return [...new Set((r?.savedAt ? (r.soft || []).concat(r.hard || []) : registered ? [] : JM_DEFAULT_SKILLS).concat(courses, verified).map(x => String(x).toLowerCase()))];
}
// 40% course fit + 60% share of the job's skills found in the student's resume
function jobMatch(job, me){
    const have = jmSkills(me), skills = job.skills.map(([n]) => [n, have.includes(n.toLowerCase())]);
    const courseOk = job.course === (PROGRAM_COURSE[(me || {}).program] || 'BSCS');
    return {score: Math.round((courseOk ? 40 : 0) + 60 * skills.filter(x => x[1]).length / (skills.length || 1)), skills, courseOk};
}
function myJobApps(me){ return getJSON(JOB_APPS_KEY, {})[jmKey(me)] || []; }
function jobStatusSelect(key, job, cur){
    const app = (getJSON(JOB_APPS_KEY, {})[key] || []).find(a => a.job === job);
    const readOnly = app?.databaseApplication && ((getJSON('ic_session', {}) || {}).role !== 'partnercompany' || cur !== 'Pending');
    return '<select' + (readOnly ? ' disabled' : '') + ' aria-label="Application status" data-jobstatus="' + esc(key) + '" data-job="' + esc(job) + '" class="border border-slate-300 rounded-md px-2 py-1 text-[11.5px] bg-white focus:outline-none focus:ring-2 focus:ring-sky-400">'
      + ['Pending', 'Accepted', 'Not Selected'].map(s => '<option' + (s === cur ? ' selected' : '') + '>' + s + '</option>').join('') + '</select>';
}
function jobBadge(st){
    return '<span class="text-[11px] font-semibold border px-2 py-0.5 rounded-full whitespace-nowrap ' + ({Accepted: 'text-emerald-700 bg-emerald-50 border-emerald-200', 'Not Selected': 'text-rose-700 bg-rose-50 border-rose-200'}[st] || 'text-amber-700 bg-amber-50 border-amber-200') + '">' + st + '</span>';
}
// Job applications (alumni): the partner sets the status, or the coordinator on its behalf when the partner does not use the portal
function setJobAppStatus(key, jobId, status, by){
    const all = getJSON(JOB_APPS_KEY, {}), a = (all[key] || []).find(x => x.job === jobId && !x.internship);
    if(!a) return;
    Object.assign(a, {status, statusAt: todayISO(), statusBy: by});
    localStorage.setItem(JOB_APPS_KEY, JSON.stringify(all));
    logAudit('Set the application of ' + (a.name || key) + ' for ' + a.title + ' to ' + status, 'Success');
}
function jobAppStatus(a, me){
    if(a.databaseApplication){
        const placement=typeof databasePlacementRecords!=='undefined' && databasePlacementRecords.find(p=>p.applicationId===a.id);
        return placement?placement.status:a.status;
    }
    if(!a.internship) return a.status && a.status !== 'Submitted' ? a.status : 'Pending';
    const p = placementList().find(x => x.name === me.name || (me.email && x.email === me.email));
    return p && p.company === a.company && p.status !== 'Not placed' ? p.status : 'Cancelled';
}
const jmApplied = (id, me) => myJobApps(me).some(a => a.job === id && !['Cancelled', 'Withdrawn'].includes(jobAppStatus(a, me)));
