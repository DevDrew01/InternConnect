/* ============ Postings and applicants of a company that has no account: the coordinator acts for it ============ */
window.ICManagedPartners = (() => {
    const button = 'text-[11.5px] font-semibold px-2.5 py-1 rounded-md transition ';
    let company = null, postings = [], applications = [];
    const modal = () => document.getElementById('managedModal');
    const body = () => document.getElementById('managedBody');
    const posting = (id) => postings.find(item => item.id === id) || null;

    function build(){
        if(modal()) return;
        document.body.insertAdjacentHTML('beforeend', '<div id="managedModal" class="hidden fixed inset-0 bg-black/40 z-40 items-center justify-center p-4"><div class="bg-white rounded-xl w-full max-w-3xl p-6 shadow-xl max-h-[90vh] overflow-y-auto">'
          + '<div class="flex items-center justify-between gap-3 mb-1"><h3 id="managedTitle" class="font-bold text-slate-900"></h3><button type="button" data-managed="close" class="text-slate-400 hover:text-slate-600" aria-label="Close"><i class="fa-solid fa-xmark"></i></button></div>'
          + '<p class="text-[11.5px] text-slate-400 mb-4">This company has no InternConnect account. You post for it and record its answers; keep its signed documents in the vault.</p>'
          + '<div id="managedBody"></div></div></div>');
        modal().addEventListener('click', onClick);
        modal().addEventListener('change', onChange);
    }

    async function load(){
        postings = (await window.ICCoordinatorApi.companyPostings(company.id)).postings;
        const all = (await window.ICCoordinatorApi.applications()).applications;
        cacheDatabaseApplications(all);   // the resume view reads the snapshot saved with each application
        const ids = new Set(postings.map(item => item.id));
        applications = all.filter(item => ids.has(item.job));
    }

    function renderList(){
        const empty = (text) => '<div class="text-[12.5px] text-slate-400 border border-dashed border-slate-200 rounded-md py-6 text-center">' + text + '</div>';
        const rows = postings.map(item => {
            const closed = item.status === 'closed';
            return '<div class="flex flex-wrap items-center justify-between gap-2 border border-slate-200 rounded-md px-3 py-2.5">'
              + '<div class="min-w-0"><div class="text-[12.5px] font-medium text-slate-900">' + esc(item.title) + '</div><div class="text-[10.5px] text-slate-400">' + esc(item.type) + ' · ' + esc(item.course) + ' · ' + esc(item.location) + '</div></div>'
              + '<div class="flex items-center gap-2"><span class="text-[11px] font-semibold px-2 py-0.5 rounded-full border ' + (closed ? 'text-slate-500 bg-slate-50 border-slate-200' : 'text-emerald-700 bg-emerald-50 border-emerald-200') + '">' + (closed ? 'Closed' : 'Open') + '</span>'
              + '<button type="button" data-managed="edit" data-id="' + esc(item.id) + '" class="' + button + 'text-sky-600 bg-sky-50 hover:bg-sky-100">Edit</button>'
              + '<button type="button" data-managed="toggle" data-id="' + esc(item.id) + '" class="' + button + 'text-slate-600 bg-slate-100 hover:bg-slate-200">' + (closed ? 'Reopen' : 'Close posting') + '</button></div></div>';
        }).join('');
        const applicants = applications.map(item => '<tr><td class="py-2.5 pr-3"><div class="font-medium text-slate-900">' + esc(item.name) + '</div><div class="text-[10.5px] text-slate-400">' + esc(item.program) + ' · applied ' + formatDate(item.date) + '</div></td>'
            + '<td class="py-2.5 pr-3 text-slate-600">' + esc(item.title) + '</td>'
            + '<td class="py-2.5 pr-3">' + (item.status === 'Pending'
                ? '<select data-managed-status="' + item.id + '" aria-label="Answer for ' + esc(item.name) + '" class="border border-slate-300 rounded-md px-2 py-1 text-[11.5px] bg-white">' + ['Pending', 'Accepted', 'Not Selected'].map(value => '<option>' + value + '</option>').join('') + '</select>'
                : jobBadge(item.status)) + '</td>'
            + '<td class="py-2.5 text-right"><button type="button" data-managed="resume" data-id="' + item.id + '" class="' + button + 'text-sky-600 bg-sky-50 hover:bg-sky-100 whitespace-nowrap">View resume</button></td></tr>').join('');
        body().innerHTML = '<div class="flex items-center justify-between gap-2 mb-2"><div class="text-[12.5px] font-semibold text-slate-800">Postings</div>'
          + '<button type="button" data-managed="new" class="' + button + 'text-white bg-sky-600 hover:bg-sky-700"><i class="fa-solid fa-plus mr-1"></i>New posting</button></div>'
          + '<div class="space-y-2">' + (rows || empty('No postings yet. Students see an open posting in Job Matching.')) + '</div>'
          + '<div class="text-[12.5px] font-semibold text-slate-800 mt-5 mb-1">Applicants</div><p class="text-[11px] text-slate-400 mb-2">Record the answer the company gave you. Accepted and Not Selected are final.</p>'
          + (applicants ? '<div class="overflow-x-auto"><table class="w-full text-[12.5px]"><tbody class="divide-y divide-slate-100">' + applicants + '</tbody></table></div>' : empty('No applicants yet.'));
    }

    const back = '<button type="button" data-managed="back" class="text-[12.5px] font-medium text-slate-500 hover:text-slate-700 px-3.5 py-2">Back</button>';
    function renderForm(id){
        const me = getJSON('ic_session', {}) || {};
        const current = id ? posting(id) : window.ICPostingForm.blank(PROGRAM_COURSE[me.program]);
        body().innerHTML = '<div class="text-[12.5px] font-semibold text-slate-800 mb-3">' + (id ? 'Edit posting' : 'New posting') + '</div>' + window.ICPostingForm.html(current)
          + '<div class="flex justify-end gap-2.5 mt-2">' + back + '<button type="button" data-managed="save" data-id="' + esc(id || '') + '" class="text-[12.5px] font-semibold text-white bg-sky-600 hover:bg-sky-700 px-4 py-2 rounded-md">' + (id ? 'Save' : 'Post') + '</button></div>';
    }

    // After a change: reload this window, then the directory counts and the bell.
    async function refresh(){
        await load();
        renderList();
        await window.syncCoordinatorState();
        if(typeof renderPartnerGrid === 'function') renderPartnerGrid();
    }

    async function onClick(event){
        const resumeFile = event.target.closest('[data-resume-download]');
        if(resumeFile){
            const saved = submittedResume(resumeFile.dataset.resumeDownload);
            if(saved?.pdfData){ const link = document.createElement('a'); link.href = saved.pdfData; link.download = saved.pdf || 'Resume.pdf'; link.click(); }
            return;
        }
        const target = event.target.closest('[data-managed]');
        if(!target || target.disabled) return;
        const act = target.dataset.managed, id = target.dataset.id;
        if(act === 'close') return closeModal(modal());
        if(act === 'back') return renderList();
        if(act === 'new' || act === 'edit') return renderForm(act === 'edit' ? id : '');
        if(act === 'resume'){
            const item = applications.find(entry => String(entry.id) === id);
            if(!item) return;
            body().innerHTML = resumeHtml('application-' + item.id, item.name, !item.internship) + '<div class="flex justify-end mt-3">' + back + '</div>';
            return;
        }
        let data, saveId = id;
        if(act === 'toggle'){
            const current = posting(id);
            if(current.status !== 'closed' && !await askConfirm('Close "' + current.title + '"? Students will no longer see it.')) return;
            data = {...current, status: current.status === 'closed' ? 'open' : 'closed'};
        } else if(act === 'save'){
            const read = window.ICPostingForm.read(id ? posting(id) : {});
            if(read.error) return showToast(read.error, 'warn');
            data = read.posting;
        } else return;
        target.disabled = true;
        try{
            await window.ICCoordinatorApi.saveCompanyPosting(company.id, data, saveId);
            await refresh();
            showToast(act === 'toggle' ? (data.status === 'closed' ? 'Posting closed.' : 'Posting reopened.') : saveId ? 'Posting saved.' : 'Posted. Students can now see it in Job Matching.', 'success');
        }catch(error){ target.disabled = false; showToast(error.message || 'Could not save the posting.', 'warn'); }
    }

    async function onChange(event){
        const select = event.target.closest('select[data-managed-status]');
        if(!select || select.disabled || select.value === 'Pending') return;
        const item = applications.find(entry => String(entry.id) === select.dataset.managedStatus), answer = select.value;
        if(!item) return;
        select.disabled = true;   // one question at a time for this applicant
        if(!await askConfirm('Record that ' + company.name + ' answered "' + answer + '" for ' + item.name + '? This is final.')){ select.value = 'Pending'; select.disabled = false; return; }
        try{
            await window.ICCoordinatorApi.decideApplication(item.id, answer);
            await refresh();
            showToast('Answer recorded.', 'success');
        }catch(error){
            showToast(error.message || 'Could not record the answer.', 'warn');
            try{ await refresh(); }catch(reloadError){ select.disabled = false; select.value = 'Pending'; }
        }
    }

    async function open(name){
        const info = partnerInfo(name);
        if(!info.managedId){ showToast(name + ' is not a company you manage here.', 'info'); return; }
        company = {id: info.managedId, name};
        build();
        document.getElementById('managedTitle').textContent = 'Postings & applicants: ' + name;
        body().innerHTML = '<div class="text-[12.5px] text-slate-400 py-6 text-center">Loading…</div>';
        openModal(modal());
        try{ await load(); renderList(); }
        catch(error){ body().innerHTML = '<div class="text-[12.5px] text-slate-400 py-6 text-center">Could not load the postings. Close this window and try again.</div>'; showToast(error.message || 'Could not load the postings.', 'warn'); }
    }
    return {open};
})();
