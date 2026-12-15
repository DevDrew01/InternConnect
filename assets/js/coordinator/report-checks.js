// Checks on a submitted report, for its coordinator only, shown before the report is approved (PLAN.md Phase 16, step 16D).
// The notices never block, approve or accuse: the coordinator decides (app-service/report_checks.py).
(function(){
    let shown = '';   // the report on screen, so a slow answer never fills another intern's panel

    const line = (icon, text) => '<li class="flex gap-2"><i class="fa-solid ' + icon + ' mt-0.5 text-amber-600"></i><span>' + esc(text) + '</span></li>';

    function reasonsText(drafts){
        const labels = (window.ICResumeBullets && window.ICResumeBullets.reasons) || {};
        return drafts.reasons.map(r => (labels[r.reason] || r.reason) + (r.count > 1 ? ' (' + r.count + ' sentences)' : '')).join(' ');
    }

    function draw(box, result){
        const icons = {copy: 'fa-copy', attendance: 'fa-calendar-xmark', drafts: 'fa-file-circle-question'};
        const items = result.notices.map(n => line(icons[n.kind] || 'fa-circle-info', n.text + (n.kind === 'drafts' && result.drafts.reasons.length ? ' Why: ' + reasonsText(result.drafts) : '')));
        const limit = 'Similar means about ' + result.settings.copyLimitPercent + '% or more of the wording matches'
            + (result.settings.copyLimitCalibrated ? '.' : ' (a starting value, not yet set from real reports).');
        const unchecked = [];
        if(result.tooShortToCompare) unchecked.push('The report is too short to compare with other reports.');
        if(!result.drafts) unchecked.push('The AI service did not answer, so the resume drafting was not previewed.');
        box.innerHTML = '<div class="' + (items.length ? 'bg-amber-50 border-amber-200' : 'bg-slate-50 border-slate-200') + ' border rounded-lg p-3 text-[12.5px] text-slate-700" data-report-checks>'
            + '<p class="font-semibold mb-1">' + (items.length ? 'Before you approve, please look at this' : 'No notices for this report') + '</p>'
            + (items.length ? '<ul class="space-y-1.5">' + items.join('') + '</ul>' : '')
            + unchecked.map(text => '<p class="text-[11.5px] text-slate-500 mt-1">' + esc(text) + '</p>').join('')
            + '<p class="text-[11px] text-slate-400 mt-1.5">Only you see these notes. They do not block anything; they are reasons to read the report closely, not proof of cheating. ' + esc(limit) + '</p>'
            + '</div>';
    }

    async function render(box, taskId, sub){
        if(!box) return;
        box.innerHTML = '';
        const key = taskId + '|' + sub.email + '|' + sub.version;
        shown = key;
        if(!sub.databaseReport || sub.status !== 'Pending Review') return;
        box.innerHTML = '<p class="text-[12px] text-slate-400"><i class="fa-solid fa-spinner fa-spin mr-1"></i>Checking the report…</p>';
        let result;
        try{ result = await window.ICCoordinatorApi.reportChecks(taskId, sub.email); }
        catch(error){
            if(shown === key) box.innerHTML = '<p class="text-[12px] text-slate-500">The report checks could not be loaded. ' + esc(error.message || '') + '</p>';
            return;
        }
        if(shown === key) draw(box, result);
    }

    window.ICReportChecks = {render};
})();
