function initStudentInternshipOverview(me, mine, myTasks, mySub, renderNotifs){
    const card = (title, body, right) => '<div class="bg-white rounded-xl border border-slate-200 shadow-sm p-5"><div class="flex items-center justify-between gap-2 mb-3"><h2 class="font-semibold text-slate-900 text-sm">' + title + '</h2>' + (right || '') + '</div>' + body + '</div>';
    const field = 'border border-slate-300 rounded-md px-3 py-2 text-[13px] bg-white focus:outline-none focus:ring-2 focus:ring-sky-400';
    const NEXT = {
        'Not placed': 'Record where you applied so your coordinator can endorse you.',
        'Applied': 'Your coordinator will review your application and prepare your endorsement letter.',
        'Endorsed': 'Bring your signed endorsement letter to the company. Waiting for their acceptance letter.',
        'Accepted': 'Accepted! Waiting for your coordinator to confirm your start date and schedule.',
        'Deployed': 'You can clock in and out on the Attendance page.',
        'Hours complete': 'Hours complete. Waiting for your supervisor evaluation.',
        get 'Completed'(){ return 'OJT completed. Your records are kept for ' + window.ICSchool.retentionYears() + ' years after completion.'; },
        'Withdrawn': 'Your OJT was withdrawn. Talk to your coordinator.'
    };

    // ---- Overview: my internship, my files, data deletion (alumni) ----
    const ov = document.getElementById('tab-overview');
    let signedLetters=[],lettersState=me.databaseAccount?'loading':'prototype';
    // Database alumni ask the server to delete their data (PLAN.md row 34); the coordinator approves or holds it.
    let dataRequest={state:'loading'};
    const offersDeletion=()=>me.databaseAccount && me.status==='alumni';
    async function loadDataRequest(){
        dataRequest={state:'loading'};renderStudentOverview();
        try{const answer=await window.ICStudentApi.deletionRequest();dataRequest={state:'ready',request:answer.request,keepUntil:answer.keepUntil};}
        catch(error){dataRequest={state:'error'};}
        renderStudentOverview();
    }
    function databaseDeletionCard(){
        const keepText=dataRequest.keepUntil?'until <strong>'+formatDate(dataRequest.keepUntil)+'</strong>':'for ' + window.ICSchool.retentionYears() + ' years after you graduate';
        const r=dataRequest.request;
        if(dataRequest.state==='loading')return card('My data','<p role="status" class="text-[12.5px] text-slate-400">Loading…</p>');
        if(dataRequest.state==='error')return card('My data','<p class="text-[12.5px] text-slate-500">Your request could not be loaded.</p><button type="button" data-retry-deletion class="text-[12px] text-sky-700 mt-2">Try again</button>');
        return card('My data', !r ? '<p class="text-[12.5px] text-slate-600 mb-3">You can ask to delete your profile, resume and job-matching data. Your OJT record (hours, attendance, approved logs, signed scans) is kept read-only '+keepText+'.</p><button id="stDeleteReq" class="text-[12.5px] font-semibold text-red-600 bg-red-50 hover:bg-red-100 px-3.5 py-2 rounded-md">Request data deletion</button>'
            : r.state === 'pending' ? '<p class="text-[12.5px] text-slate-600">Deletion requested on ' + formatDate(r.requestedAt.slice(0,10)) + '. Waiting for your coordinator.</p>'
            : r.state === 'held' ? '<div class="text-[12.5px] text-amber-800 bg-amber-50 border border-amber-200 rounded-md px-3 py-2"><strong>On hold (' + formatDate((r.heldAt || '').slice(0,10)) + '):</strong> ' + esc(r.holdReason) + '</div>'
            : '<p class="text-[12.5px] text-slate-600">Your profile data was deleted on ' + formatDate((r.processedAt || '').slice(0,10)) + '. Your OJT record is kept '+keepText+'.</p>');
    }
    async function loadLetters(){
        lettersState='loading';renderStudentOverview();
        try{signedLetters=(await window.ICStudentApi.placementDocuments()).documents;lettersState='ready';}
        catch(error){lettersState='error';}
        renderStudentOverview();
    }
    // The same postings and skills Job Matching scores. A database account's postings come from the server (the copy in
    // this browser holds only the samples), and alumni add the skills of the approved OJT lines they show.
    let topMatchScore = null;
    async function topMatchInputs(me){
        if(!me.databaseAccount) return [jobDetails, jmSkills(me)];
        const list = Object.fromEntries((await window.ICStudentApi.postings()).filter(job => job.status !== 'closed').map(job => [job.id, job]));
        let verified = [];
        if(me.status === 'alumni'){
            try{
                const profile = await window.ICStudentApi.matchProfile();
                if(profile?.stage === 2) verified = (profile.verifiedSkills || []).map(skill => String(skill).toLowerCase());
            }catch(error){ console.debug('Approved OJT skills could not be loaded; matching uses self-declared skills only.'); }
        }
        return [list, [...new Set(jmSkills(me).concat(verified))]];
    }
    function renderStudentOverview(){
        const p = mine();
        document.getElementById('myInternship')?.remove();
        const steps = PLACEMENT_STEPS.slice(1);
        const at = steps.indexOf(p.status);
        const progress = '<div class="flex flex-wrap gap-1.5 mb-3">' + steps.map((st, i) => '<span class="text-[11px] font-semibold px-2.5 py-1 rounded-full border '
            + (i < at || p.status === 'Completed' ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : i === at ? 'bg-sky-600 text-white border-sky-600' : 'text-slate-400 border-slate-200') + '">' + st + '</span>').join('') + '</div>';
        let body = progress + '<p class="text-[12.5px] text-slate-600">' + (p.company ? '<strong>' + esc(p.company) + '</strong>' + (p.position ? ' · ' + esc(p.position) : '') + ' · ' : '') + NEXT[p.status] + '</p>';
        if(p.databaseRecord && p.status === 'Hours complete' && !(p.missing || []).length) body = body.replace(NEXT['Hours complete'], 'Hours complete. Waiting for your coordinator to mark your internship completed.');
        if(p.databaseRecord && (p.missing || []).length) body += '<p class="text-[12px] text-slate-500 mt-2">Still needed: ' + esc(p.missing.join(', ')) + '.</p>';
        if(p.status === 'Not placed' && !partnerNames().length) body += '<p class="text-[12px] text-slate-500 mt-3">No partner companies are linked to your batch yet. Your coordinator has to approve one first.</p>';
        else if(p.status === 'Not placed') body += '<div class="grid sm:grid-cols-[1fr_1fr_auto] gap-2 mt-3">'
            + '<select id="stApplyCompany" aria-label="Company" class="' + field + '">' + partnerNames().map(c => '<option>' + esc(c) + '</option>').join('') + '</select>'
            + '<input id="stApplyPosition" aria-label="Position" placeholder="Position (e.g. Web Developer Intern)" class="' + field + '">'
            + '<button id="stApplyBtn" class="text-[12.5px] font-semibold text-white bg-sky-600 hover:bg-sky-700 px-4 py-2 rounded-md">Record application</button></div>'
            + '<p class="text-[11px] text-slate-400 mt-1.5">One active application at a time. Your coordinator can also record it for you.</p>';
        if(p.status === 'Applied' && p.source === 'student') body += '<button id="stCancelApply" class="mt-3 text-[12px] font-semibold text-red-600 hover:text-red-700">Cancel application</button>';
        if(['Deployed', 'Hours complete'].includes(p.status)){
            const sc = scheduleOf(p);
            body += '<div class="mt-3 grid sm:grid-cols-2 gap-2 text-[12.5px]"><div class="rounded-lg border border-slate-200 px-3 py-2"><div class="text-[10.5px] text-slate-500">Hours rendered</div><div class="font-bold text-slate-900">' + (p.hours || 0) + ' / ' + REQUIRED_HOURS + '</div></div>'
                + '<div class="rounded-lg border border-slate-200 px-3 py-2"><div class="text-[10.5px] text-slate-500">Schedule (' + sc.mode + ')</div><div class="font-semibold text-slate-800">' + scheduleText(sc) + '</div><div class="text-[10.5px] text-slate-400">Late after ' + fmtClock(clockMins(sc.timeIn) + sc.grace) + '</div></div></div>';
        }
        const docs = me.databaseAccount?[]:internDocs(p.company, p.name);
        const files = me.databaseAccount ? (lettersState==='loading'?'<p role="status" class="text-[12.5px] text-slate-400">Loading your letters…</p>'
            :lettersState==='error'?'<p class="text-[12.5px] text-slate-500">Your letters could not be loaded.</p><button type="button" data-retry-letters class="text-[12px] text-sky-700 mt-2">Try again</button>'
            :signedLetters.length?'<div class="divide-y divide-slate-100">'+signedLetters.map(file=>'<button type="button" data-st-letter="'+esc(file.kind)+'" data-st-letter-id="'+esc(file.id || '')+'" class="student-letter-row"><span class="student-letter-icon" aria-hidden="true"><i class="fa-regular fa-file-lines"></i></span><span class="student-letter-info"><span class="student-letter-title">'+({endorsement:'Endorsement letter',acceptance:'Acceptance letter',dtr:'Signed DTR',evaluation:'Supervisor evaluation'}[file.kind] || 'Document')+'</span><span class="student-letter-name" title="'+esc(file.name)+'">'+esc(file.name)+'</span></span><span class="student-letter-view">View <i class="fa-solid fa-arrow-up-right-from-square" aria-hidden="true"></i></span></button>').join('')+'</div>'
            :'<p class="text-[12.5px] text-slate-400">Your letters will appear here when uploaded to your folder in the company vault.</p>')
            : !p.company ? '<p class="text-[12.5px] text-slate-400">Your folder is created once you apply to a partner company.</p>'
            : docs.length ? '<div class="divide-y divide-slate-100">' + docs.map(f => '<div data-st-file="' + esc(f.id) + '" role="button" tabindex="0" class="flex items-center justify-between gap-3 py-2 cursor-pointer"><div class="flex items-center gap-2.5"><i class="fa-solid fa-file-pdf text-red-400"></i><div><div class="text-[12.5px] text-slate-800">' + esc(f.name) + '</div><div class="text-[10.5px] text-slate-400">' + esc(f.type) + ' · ' + formatDate(f.uploadedAt) + (f.version > 1 ? ' · v' + f.version : '') + '</div></div></div><span class="text-[10.5px] text-slate-400">view only</span></div>').join('') + '</div>'
            : '<p class="text-[12.5px] text-slate-400">No signed scans yet.</p>';
        let deletion = offersDeletion() ? databaseDeletionCard() : '';
        // Browser-prototype accounts keep their deletion requests in this browser.
        if(!me.databaseAccount && p.status === 'Completed'){
            const r = getDeletionRequests().find(x => x.name === p.name);
            const keep = retainUntil(alumniCompletedAt(p));
            deletion = card('My data', !r ? '<p class="text-[12.5px] text-slate-600 mb-3">You can ask to delete your profile, resume and job-matching data. Your OJT record (hours, attendance, approved logs, signed scans) is kept read-only until <strong>' + keep + '</strong>.</p><button id="stDeleteReq" class="text-[12.5px] font-semibold text-red-600 bg-red-50 hover:bg-red-100 px-3.5 py-2 rounded-md">Request data deletion</button>'
                : r.status === 'pending' ? '<p class="text-[12.5px] text-slate-600">Deletion requested on ' + formatDate(r.requestedAt) + '. Waiting for your coordinator.</p>'
                : r.status === 'held' ? '<div class="text-[12.5px] text-amber-800 bg-amber-50 border border-amber-200 rounded-md px-3 py-2"><strong>On hold (' + formatDate(r.heldAt) + '):</strong> ' + esc(r.holdReason) + '</div>'
                : '<p class="text-[12.5px] text-slate-600">Your profile data was deleted on ' + formatDate(r.processedAt) + '. Your OJT record is kept until ' + keep + '.</p>');
        }
        // A graduate who never interned here has no internship, hours or classwork to show.
        const graduateOnly = me.status === 'alumni' && p.status === 'Not placed';
        if(graduateOnly && deletion) ov.children[0].insertAdjacentHTML('afterend','<div id="myInternship" class="max-w-lg">' + deletion + '</div>');
        if(!graduateOnly) ov.children[0].insertAdjacentHTML('afterend','<div id="myInternship" class="grid lg:grid-cols-[minmax(0,1fr)_380px] gap-4 items-start">' + card('My Internship', body, placementBadge(p.status)) + '<div class="space-y-4">' + card('My files', files, p.company ? '<span class="student-files-company" title="' + esc(p.company) + ' vault">' + esc(p.company) + ' vault</span>' : '') + deletion + '</div></div>');
        const stats = ov.querySelectorAll('.grid.grid-cols-2 > div');
        if(graduateOnly){
            [stats[0], stats[1]].forEach(tile => tile?.classList.add('hidden'));
            const subtitle = ov.children[0].querySelector('p');
            if(subtitle) subtitle.textContent = 'Your job search at a glance.';
        }
        if(me.status === 'alumni') stats[1]?.classList.add('hidden');   // alumni submit no classwork (PLAN.md 7B/7C)
        if(stats[0]){ const pct = Math.min(100, Math.round((p.hours || 0) / REQUIRED_HOURS * 100)); stats[0].querySelector('.text-lg').innerHTML = (p.hours || 0) + ' <span class="text-[12px] font-medium text-slate-400">/ ' + REQUIRED_HOURS + ' hrs</span>'; stats[0].querySelector('.bg-sky-600').style.width = pct + '%'; }
        if(stats[1]) stats[1].querySelector('.text-2xl').textContent = myTasks().filter(t => t.status === 'open' && !['Pending Review', 'Verified'].includes(mySub(t.id).status)).length;
        if(stats[2]){ const open = myJobApps(me).filter(a => JOB_OPEN.includes(jobAppStatus(a, me))); stats[2].querySelector('.text-2xl').textContent = open.length + (['Applied', 'Endorsed', 'Accepted'].includes(p.status) && !open.some(a => a.company === p.company) ? 1 : 0); }
        if(stats[3]){
            // Top similarity from the Sentence-BERT service; "—" when it cannot score (no substitute formula).
            const tile = stats[3].querySelector('.text-2xl'), ai = window.ICCore && window.ICCore.aiMatching;
            tile.textContent = '…';
            if(ai) stats[3].title = ai.SCORE_NOTE;
            // Scored once per page load: the page redraws while the signed letters load, and each redraw must not fetch
            // the postings and ask the AI service again (QA M7).
            topMatchScore = topMatchScore || topMatchInputs(me).then(([list, skills]) => {
                const jobs = Object.fromEntries(Object.entries(list).filter(([, j]) => isInternshipJob(j) !== (me.status === 'alumni')));
                const postings = ai ? ai.buildPostings(jobs) : [];
                if(!ai || !skills.length || !postings.length) throw new Error('Nothing to score.');
                return ai.rankJobs(skills, postings);
            }).then(scores => ai.percentText(Math.max(...scores.values())) || '—', () => '—');
            topMatchScore.then(text => { tile.textContent = text; });
        }
        renderNotifs();
    }
    if(ov){
        renderStudentOverview();
        if(me.databaseAccount)loadLetters();
        if(offersDeletion())loadDataRequest();
        ov.addEventListener('click', async (e) => {
            const p = mine();
            if(e.target.closest('[data-retry-letters]')){loadLetters();return;}
            if(e.target.closest('[data-retry-deletion]')){loadDataRequest();return;}
            const letterButton=e.target.closest('[data-st-letter]');
            if(letterButton){
                if(letterButton.disabled)return;
                letterButton.disabled=true;
                try{const result=letterButton.dataset.stLetterId?await window.ICVaultApi.read(letterButton.dataset.stLetterId):await window.ICStudentApi.placementDocument(letterButton.dataset.stLetter);window.viewStudentDocument(result.document);}
                catch(error){showToast(error.message || 'This letter could not be opened.','warn');}
                finally{letterButton.disabled=false;}
                return;
            }
            const documentRow = e.target.closest('[data-st-file]');
            if(documentRow){try{window.viewStudentDocument(internDocs(p.company,p.name).find(f=>f.id===documentRow.dataset.stFile));}catch(error){showToast(error.message,'warn');}return;}
            if(e.target.closest('#stApplyBtn')){
                const company = document.getElementById('stApplyCompany').value, position = document.getElementById('stApplyPosition').value.trim(), date = todayISO();
                savePlacement(p.name, {status: 'Applied', company, position, source: 'student', email: me.email, history: (p.history || []).concat({status: 'Applied', date, note: company + (position ? ' · ' + position : '') + ' · by student'})});
                showToast('Application to ' + company + ' recorded. Your coordinator will review it.', 'success');
            }
            if(e.target.closest('#stCancelApply')){
                if(!await askConfirm('Cancel your application to ' + p.company + '?')) return;
                savePlacement(p.name, {status: 'Not placed', company: '', position: '', source: '', history: (p.history || []).concat({status: 'Not placed', date: todayISO(), note: 'Application cancelled by student'})});
                showToast('Application cancelled.', 'warn');
            }
            const deleteButton=e.target.closest('#stDeleteReq');
            if(deleteButton && offersDeletion()){
                if(deleteButton.disabled || !await askConfirm('Request deletion of your profile, resume and job-matching data?')) return;
                deleteButton.disabled=true;
                try{await window.ICStudentApi.requestDeletion();showToast('Deletion request sent to your coordinator.', 'success');}
                catch(error){showToast(error.message || 'The request could not be sent.', 'warn');}
                loadDataRequest();
                return;
            }
            if(e.target.closest('#stDeleteReq')){
                if(!await askConfirm('Request deletion of your profile, resume and job-matching data?')) return;
                const all = getDeletionRequests().concat({name: p.name, classCode: me.classCode || SEED_CODE, requestedAt: todayISO(), status: 'pending', completedAt: alumniCompletedAt(p)});
                localStorage.setItem(DELETION_KEY, JSON.stringify(all));
                showToast('Deletion request sent to your coordinator.', 'success');
            }
            if(e.target.closest('#stApplyBtn, #stCancelApply, #stDeleteReq')) renderStudentOverview();
        });
        ov.addEventListener('keydown', e => { if(e.target.matches('[data-st-file]') && (e.key === 'Enter' || e.key === ' ')){ e.preventDefault(); e.target.click(); } });
    }


}
