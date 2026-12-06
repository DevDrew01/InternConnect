// Which coordinator-approved lines show on the intern's resume, and in what order (PLAN.md Phase 16, step 16H).
// The intern picks lines and order only; the words always come from the approved bullet (app-service/resume_display.py).
(function(){
    let data = null, editing = false, draft = null;

    const row = item => '<div class="flex items-start justify-between gap-3 text-[13px] text-slate-600"><p>' + esc(item.text) + '</p>'
        + '<span class="text-[10.5px] text-slate-400 whitespace-nowrap">' + esc(item.taskTitle) + '</span></div>';

    function view(box){
        const shown = data.bullets.filter(item => !item.hidden), hidden = data.total - shown.length;
        if(!data.total){
            box.innerHTML = '<p class="text-[12.5px] text-slate-400">Your approved accomplishment reports will appear here.</p>';
            return;
        }
        box.innerHTML = '<div class="flex flex-wrap items-center justify-between gap-2"><p class="text-[11.5px] text-slate-500" data-display-count>'
            + esc('Showing ' + shown.length + ' of ' + data.total + ' approved line' + (data.total === 1 ? '' : 's')) + '</p>'
            + '<button type="button" data-display-edit class="text-[11.5px] font-medium text-sky-600 hover:text-sky-700"><i class="fa-solid fa-list-check mr-1"></i>Choose which lines show</button></div>'
            + (shown.length ? shown.map(row).join('') : '<p class="text-[12.5px] text-slate-400">You chose to hide every line. Your resume will have no verified lines.</p>')
            + (hidden ? '<p class="text-[10.5px] text-slate-400">' + esc(hidden + ' hidden line' + (hidden === 1 ? ' is' : 's are') + ' still approved and stored; companies see how many lines you chose to show.') + '</p>' : '')
            + '<p class="text-[10.5px] text-slate-400">Ask your coordinator if a verified entry needs changes.</p>';
    }

    function edit(box){
        const similar = draft.some(item => item.group);
        box.innerHTML = '<p class="text-[11.5px] text-slate-500">Tick the lines to show and move them up or down. You cannot change the words; they are the ones your coordinator approved.'
            + (similar ? ' Lines marked “Similar” describe much the same work; you may keep just one of each.' : '') + '</p>'
            + '<ul class="divide-y divide-slate-100 border border-slate-200 rounded-lg" data-display-list>' + draft.map((item, index) =>
                '<li class="flex items-start gap-2 px-3 py-2 text-[12.5px] text-slate-700">'
                + '<input type="checkbox" class="mt-1" data-display-show="' + index + '" aria-label="Show this line"' + (item.hidden ? '' : ' checked') + '>'
                + '<div class="flex-1 min-w-0"><p class="' + (item.hidden ? 'text-slate-400 line-through' : '') + '">' + esc(item.text) + '</p>'
                + '<p class="text-[10.5px] text-slate-400">' + esc(item.taskTitle)
                + (item.group ? ' <span class="ml-1 font-semibold text-amber-700 bg-amber-50 px-1.5 py-0.5 rounded">' + esc('Similar ' + item.group) + '</span>' : '') + '</p></div>'
                + '<div class="flex flex-col"><button type="button" data-display-move="' + index + '" data-step="-1" class="text-slate-400 hover:text-slate-700 disabled:opacity-30" aria-label="Move up"' + (index ? '' : ' disabled') + '><i class="fa-solid fa-chevron-up text-[11px]"></i></button>'
                + '<button type="button" data-display-move="' + index + '" data-step="1" class="text-slate-400 hover:text-slate-700 disabled:opacity-30" aria-label="Move down"' + (index < draft.length - 1 ? '' : ' disabled') + '><i class="fa-solid fa-chevron-down text-[11px]"></i></button></div></li>').join('') + '</ul>'
            + '<div class="flex flex-wrap items-center justify-end gap-2"><button type="button" data-display-all class="text-[11.5px] font-medium text-slate-500 hover:text-slate-700 mr-auto">Show all</button>'
            + '<button type="button" data-display-cancel class="text-[12px] font-medium text-slate-600 border border-slate-200 px-3 py-1.5 rounded-md hover:bg-slate-50">Cancel</button>'
            + '<button type="button" data-display-save class="text-[12px] font-semibold text-white bg-slate-900 hover:bg-slate-800 px-3 py-1.5 rounded-md">Save choice</button></div>';
    }

    function draw(box){ editing ? edit(box) : view(box); }

    async function load(box){
        try { data = await window.ICStudentApi.resumeDisplay(); }
        catch(error){ box.innerHTML = '<p class="text-[12.5px] text-slate-500">' + esc('Your verified lines could not be loaded. ' + (error.message || '')) + '</p>'; return; }
        editing = false;
        draw(box);
    }

    function wire(box){
        if(box.dataset.displayWired) return;
        box.dataset.displayWired = '1';
        box.addEventListener('click', async event => {
            const target = event.target.closest('button');
            if(!target || !data) return;
            if(target.matches('[data-display-edit]')){ editing = true; draft = data.bullets.map(item => Object.assign({}, item)); return draw(box); }
            if(target.matches('[data-display-cancel]')){ editing = false; return draw(box); }
            if(target.matches('[data-display-all]')){ draft.forEach(item => { item.hidden = false; }); return draw(box); }
            if(target.matches('[data-display-move]')){
                const from = Number(target.dataset.displayMove), to = from + Number(target.dataset.step);
                if(to < 0 || to >= draft.length) return;
                [draft[from], draft[to]] = [draft[to], draft[from]];
                return draw(box);
            }
            if(target.matches('[data-display-save]')){
                if(target.disabled) return;
                target.disabled = true;
                try{
                    data = await window.ICStudentApi.chooseResumeDisplay(draft.map(item => item.id), draft.filter(item => item.hidden).map(item => item.id));
                    editing = false;
                    draw(box);
                    showToast('Saved. Your resume, new PDF codes and new applications use this choice.', 'success');
                }catch(error){
                    target.disabled = false;
                    showToast(error.message || 'Could not save your choice. Try again.', 'warn');
                    if(error.status === 409) load(box);
                }
            }
        });
        box.addEventListener('change', event => {
            const tick = event.target.closest('[data-display-show]');
            if(!tick || !draft) return;
            draft[Number(tick.dataset.displayShow)].hidden = !tick.checked;
            draw(box);
        });
    }

    function render(box){
        if(!box) return;
        wire(box);
        load(box);
    }

    window.ICResumeDisplay = {render};
})();
