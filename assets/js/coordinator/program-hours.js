// "Required hours" on the Classes page (PLAN.md Phase 11). The coordinator sets the internship hours for their own
// program; the value applies at once to every intern of the program and never changes hours already credited.
// Shown only for database accounts, because the server keeps the value.
(function () {
    'use strict';
    const $ = id => document.getElementById(id);

    function show(info){
        const box = $('programHoursBox');
        box.classList.remove('hidden');
        box.classList.add('flex');
        $('programHoursProgram').textContent = info.program;
        const input = $('programHoursInput');
        input.min = info.min;
        input.max = info.max;
        input.value = info.requiredHours;
        input.dataset.saved = info.requiredHours;
        $('programHoursNote').textContent = info.updatedBy
            ? 'Set by ' + info.updatedBy + ' on ' + info.updatedAt + '. The school default is ' + info.defaultHours + '.'
            : 'The school default. Change it if your program requires a different number of hours.';
        $('programHoursSave').disabled = true;
    }

    async function save(){
        const input = $('programHoursInput');
        const hours = Number(input.value);
        if(!Number.isInteger(hours) || hours < Number(input.min) || hours > Number(input.max)){
            showToast('Enter whole hours from ' + input.min + ' to ' + input.max + '.', 'warn');
            input.focus();
            return;
        }
        const ok = await askConfirm('Change the required hours for ' + $('programHoursProgram').textContent + ' from ' + input.dataset.saved + ' to ' + hours
            + '?\n\nIt applies at once to every intern of the program, including interns part-way through. Hours already credited are not changed. The interns are notified.',
            {title: 'Change required hours', ok: 'Change hours'});
        if(!ok) return;
        try {
            show(await window.ICCoordinatorApi.setProgramHours(hours));
            window.ICSchool?.useHours(hours);
            showToast('Required hours set to ' + hours + '.', 'success');
        } catch(error){
            showToast(error.message || 'The required hours could not be saved.', 'warn');
        }
    }

    document.addEventListener('DOMContentLoaded', async () => {
        if(!$('programHoursBox') || !(getJSON('ic_session', {}) || {}).databaseAccount || !window.ICCoordinatorApi?.programHours) return;
        $('programHoursInput').addEventListener('input', event => {
            $('programHoursSave').disabled = String(event.target.value) === event.target.dataset.saved;
        });
        $('programHoursSave').addEventListener('click', save);
        try { show(await window.ICCoordinatorApi.programHours()); }
        catch(error){ if(error.status !== 401 && error.status !== 403) showToast('Required hours could not be loaded.', 'warn'); }
    });
})();
