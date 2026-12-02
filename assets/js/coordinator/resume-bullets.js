// Resume bullets of one database report: drafted from the approved report, approved or rejected here, then locked.
(function(){
    const RATINGS = [['accuracy', 'Accuracy'], ['clarity', 'Clarity'], ['professionalism', 'Professionalism']];
    const note = (text) => '<p class="text-[12.5px] text-slate-500">' + esc(text) + '</p>';
    let shown = '';   // the report on screen, so a slow answer never fills another intern's panel

    const chips = (skills) => skills.length ? '<div class="flex flex-wrap gap-1.5 mt-2">' + skills.map(s => '<span class="tag-chip">' + esc(s) + '</span>').join('') + '</div>' : '';
    const source = (bullet) => '<p class="text-[11px] text-slate-400 mt-1.5">From the report: “' + esc(bullet.source) + '”</p>';

    // What the server's check found for a bullet that was approved (resume_seals.py).
    function sealNote(state){
        if(!state) return '';
        if(state === 'intact') return '<p class="text-[11px] text-emerald-700 mt-1"><i class="fa-solid fa-shield-halved mr-1"></i>Seal verified</p>';
        const reason = state === 'unsealed' ? 'No seal was recorded for this approval.' : state === 'missing' ? 'This bullet was changed after it was approved.'
            : state === 'changed' ? 'The stored bullet no longer matches what was approved.' : 'The seal does not match the audit trail.';
        return '<p role="alert" class="text-[11.5px] font-semibold text-red-600 mt-1"><i class="fa-solid fa-triangle-exclamation mr-1"></i>' + reason + ' It is kept off the resume.</p>';
    }

    function decidedCard(bullet){
        const approved = bullet.status === 'Approved';
        const scores = RATINGS.filter(([key]) => bullet[key]).map(([key, label]) => label + ' ' + bullet[key] + '/5');
        if(bullet.unsupported) scores.push('Draft had an unsupported claim');
        return '<div class="bg-white border border-slate-200 rounded-lg p-3">'
            + '<div class="flex items-start justify-between gap-3"><p class="' + (approved ? 'text-slate-700' : 'text-slate-400 line-through') + '">' + esc(bullet.text) + '</p>'
            + '<span class="text-[10.5px] font-semibold px-2 py-0.5 rounded-full border whitespace-nowrap ' + (approved ? 'text-emerald-700 bg-emerald-50 border-emerald-200' : 'text-red-600 bg-red-50 border-red-200') + '">'
            + '<i class="fa-solid fa-lock mr-1"></i>' + esc(bullet.status) + '</span></div>' + source(bullet)
            + (scores.length ? '<p class="text-[11px] text-slate-500 mt-1">' + esc(scores.join(' · ')) + '</p>' : '') + sealNote(bullet.seal) + '</div>';
    }

    function pendingCard(bullet){
        const id = Number(bullet.id);
        const rating = ([key, label]) => '<label class="text-[11px] text-slate-500 flex items-center gap-1">' + label
            + '<select data-rating="' + key + '" class="border border-slate-300 rounded-md px-1.5 py-1 text-[12px] bg-white"><option value="">–</option>'
            + [1, 2, 3, 4, 5].map(n => '<option>' + n + '</option>').join('') + '</select></label>';
        return '<div class="bg-white border border-slate-200 rounded-lg p-3" data-bullet="' + id + '">'
            + '<textarea data-text rows="2" maxlength="500" aria-label="Resume bullet" class="w-full border border-slate-300 rounded-md px-3 py-2 text-[13px] focus:outline-none focus:ring-2 focus:ring-sky-400">' + esc(bullet.text) + '</textarea>'
            + source(bullet) + chips(bullet.skills)
            + '<div class="flex flex-wrap items-center gap-3 mt-2.5">' + RATINGS.map(rating).join('')
            + '<label class="text-[11px] text-slate-500 flex items-center gap-1.5"><input type="checkbox" data-unsupported>Draft claims something the report does not say</label></div>'
            + '<div class="flex gap-2 mt-2.5">'
            + '<button type="button" data-decide="Approved" class="text-[12px] font-semibold text-white bg-emerald-500 hover:bg-emerald-600 px-3 py-1.5 rounded-md transition"><i class="fa-solid fa-check mr-1.5"></i>Approve bullet</button>'
            + '<button type="button" data-decide="Rejected" class="text-[12px] font-semibold text-red-600 bg-red-50 hover:bg-red-100 border border-red-200 px-3 py-1.5 rounded-md transition"><i class="fa-solid fa-xmark mr-1.5"></i>Reject</button>'
            + '</div></div>';
    }

    async function render(box, taskId, sub){
        const key = taskId + '|' + sub.email + '|' + sub.status;
        shown = key;
        box.className = 'space-y-2.5 text-[13px] text-slate-700';
        if(sub.status !== 'Verified'){ box.innerHTML = note('Resume bullets are drafted after you approve this report.'); return; }
        box.innerHTML = note('Drafting resume bullets…');
        const retry = (message) => {
            box.innerHTML = note(message) + '<button type="button" data-retry class="text-[12px] font-semibold text-sky-600 hover:underline">Try again</button>';
            box.querySelector('[data-retry]').addEventListener('click', () => render(box, taskId, sub));
        };
        let result;
        try{ result = await window.ICCoordinatorApi.resumeBullets(taskId); }
        catch(error){ if(shown === key) retry(error.message || 'Could not load the resume bullets.'); return; }
        if(shown !== key) return;
        if(!result.drafted.includes(sub.email)) return retry('The AI service is not available, so bullets are not drafted yet.');
        const bullets = result.bullets.filter(b => b.email === sub.email);
        if(!bullets.length){ box.innerHTML = note('No task statement was found in this report, so no bullet was drafted.'); return; }
        box.innerHTML = bullets.map(b => b.status === 'Pending' ? pendingCard(b) : decidedCard(b)).join('')
            + (bullets.some(b => b.status === 'Pending') ? note('Only approved bullets reach the intern’s resume. A decision cannot be changed.') : '');
        box.querySelectorAll('[data-bullet]').forEach(card => card.querySelectorAll('[data-decide]').forEach(button => button.addEventListener('click', async () => {
            const body = {status: button.dataset.decide, text: card.querySelector('[data-text]').value.trim(),
                unsupported: card.querySelector('[data-unsupported]').checked};
            card.querySelectorAll('[data-rating]').forEach(select => { if(select.value) body[select.dataset.rating] = Number(select.value); });
            if(body.status === 'Approved' && !body.text) return showToast('Write the bullet before approving it.', 'warn');
            const buttons = card.querySelectorAll('[data-decide]');
            buttons.forEach(b => b.disabled = true);
            try{
                await window.ICCoordinatorApi.decideBullet(card.dataset.bullet, body);
                showToast(body.status === 'Approved' ? 'Bullet added to the verified resume.' : 'Bullet rejected.', body.status === 'Approved' ? 'success' : 'warn');
                // Redraw only this card, so edits typed in the other cards are kept.
                const fresh = (await window.ICCoordinatorApi.resumeBullets(taskId)).bullets.find(b => String(b.id) === card.dataset.bullet);
                if(fresh && shown === key) card.outerHTML = decidedCard(fresh);
            }catch(error){
                showToast(error.message || 'Could not save the decision.', 'warn');
                buttons.forEach(b => b.disabled = false);
            }
        })));
    }

    window.ICResumeBullets = {render, leave: () => { shown = ''; }};
})();
